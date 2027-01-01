# CrateLocal — quick start (docker structure check)

Minimal web UI to verify the docker-compose stack is wired correctly.

## Run the stack
```bash
cp .env.example .env          # fill in DB_ADMIN_PASSWORD, DB_APP_PASSWORD, AUTH_TOKEN...
docker compose up --build -d
```

## Check it
Open **http://127.0.0.1:8000/** — the smoke-test dashboard shows:
- Backend (FastAPI) is serving templates + static files
- PostgreSQL reachable (`SELECT version()`, tracks table status)
- MPD reachable on `mpd:6600` (TCP + greeting line)
- Bind mounts visible: `/media` (ro), `/playlists` (rw write-test), `/plugins`

JSON-only variant: **http://127.0.0.1:8000/api/health**

## Teardown
```bash
docker compose down        # add -v to also drop the db_data volume
```
