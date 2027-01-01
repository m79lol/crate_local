"""CrateLocal backend — minimal smoke-test app.

Purpose: verify the docker-compose structure works end-to-end
(FastAPI container boots, Postgres is reachable, MPD port is open,
volumes are mounted, Jinja2 templates + static files are served).

Endpoints:
  GET /            -> minimal web UI (status dashboard)
  GET /api/health  -> JSON health/status of all stack components
"""
import os
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config import get_settings

BASE_DIR = Path(__file__).resolve().parent
settings = get_settings()


async def check_database() -> dict:
    """Connect to Postgres via asyncpg and report version / track count."""
    started = time.perf_counter()
    try:
        conn = await asyncpg.connect(settings.database_url, timeout=5)
        try:
            version = await conn.fetchval("SELECT version()")
            try:
                tracks = await conn.fetchval("SELECT count(*) FROM tracks")
            except asyncpg.exceptions.UndefinedTableError:
                tracks = None  # schema not applied yet — still a healthy DB
        finally:
            await conn.close()
        return {
            "ok": True,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "version": version.split(",")[0],
            "tracks": tracks,
        }
    except Exception as exc:  # noqa: BLE001 — smoke test reports any failure
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def check_mpd() -> dict:
    """TCP-connect to MPD; if a greeting line is present, it's fully alive."""
    started = time.perf_counter()
    try:
        with socket.create_connection((settings.mpd_host, settings.mpd_port), timeout=3) as sock:
            try:
                greeting = sock.recv(256).decode(errors="replace").strip()
            except OSError:
                greeting = ""
        return {
            "ok": True,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "greeting": greeting or "(port open, no greeting read)",
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def check_volumes() -> dict:
    """Verify bind mounts from docker-compose.yml are visible."""
    def probe(path: str, writable: bool = False) -> dict:
        p = Path(path)
        exists = p.is_dir()
        write_ok = None
        if exists and writable:
            probe_file = p / ".write_test"
            try:
                probe_file.touch()
                probe_file.unlink()
                write_ok = True
            except OSError:
                write_ok = False
        return {"path": path, "mounted": exists, "writable": write_ok}

    return {
        "media": probe(settings.media_dir),
        "playlists": probe(settings.playlists_dir, writable=True),
        "plugins": probe(settings.plugins_dir),
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.playlists_dir, exist_ok=True)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/api/health")
async def health() -> dict:
    db = await check_database()
    mpd = check_mpd()
    volumes = check_volumes()
    return {
        "service": settings.app_name,
        "python": os.sys.version.split()[0],
        "overall": "ok" if db["ok"] else "degraded",
        "database": db,
        "mpd": mpd,
        "volumes": volumes,
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    db = await check_database()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "db": db,
            "mpd": check_mpd(),
            "volumes": check_volumes(),
            "python": os.sys.version.split()[0],
        },
    )
