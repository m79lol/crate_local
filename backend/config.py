"""Application settings (docs/04_Architecture.md, section 2.1).

All values can be overridden by environment variables — docker-compose.yml
passes DATABASE_URL, AUTH_TOKEN, MPD_HOST, MPD_PORT, MEDIA_DIR, etc.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "CrateLocal"
    debug: bool = False

    # Postgres
    database_url: str = "postgresql://app@localhost/cratelocal"

    # Auth (GUID token, see docs/04_Architecture.md security section)
    auth_token: str = ""

    # MPD
    mpd_host: str = "localhost"
    mpd_port: int = 6600

    # Mounted volumes
    media_dir: str = "/media"
    playlists_dir: str = "/playlists"
    plugins_dir: str = "/plugins"

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
