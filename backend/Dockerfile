# CrateLocal Backend — dev image
# Base: Python 3.11 slim (see docs/04_Architecture.md, section 2.1)
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System deps: build tools for wheels if needed, curl for healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies first to leverage Docker layer caching.
# NOTE: source code is NOT copied into the image — it is bind-mounted
# by docker-compose (development stage), so no rebuild is needed on edits.
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Non-root user for development container
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /playlists \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Dev mode: uvicorn with auto-reload (code hot-reloaded via mounted volume)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
