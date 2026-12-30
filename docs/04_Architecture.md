# Файл 1: 02_Architecture.md

# Архитектура проекта CrateLocal

**Версия документа:** 1.0
**Дата:** 29 декабря 2026 г.
**Статус:** Утверждено
**Автор:** Технический Архитектор

---

## 1. Общие сведения о проекте

### 1.1. Назначение системы
CrateLocal — модульная система управления метаданными файлов и генерации плейлистов для домашнего сервера. Система обеспечивает:
- Сканирование музыкальной коллекции и хранение метаданных в PostgreSQL.
- Генерацию выборок (плейлистов) через изолированные Python-плагины.
- Воспроизведение через интегрированный движок MPD с управлением через веб-интерфейс.
- Синхронизацию состояния плеера в реальном времени через SSE (Server-Sent Events).

### 1.2. Ключевые принципы архитектуры

| Принцип | Реализация |
|---------|-----------|
| **Модульность** | Четкое разделение на независимые модули (Scanner, Plugin Engine, MPD Bridge, API). |
| **Недеструктивность** | Оригинальные файлы не модифицируются. Теги хранятся только в БД. |
| **Безопасность** | Строгая ролевая модель БД, изоляция плагинов, HTTPS через Caddy, аутентификация по GUID. |
| **Автономность** | Единый docker-compose стек, автоматическая генерация SSL-сертификатов. |
| **Производительность** | Асинхронный стек (FastAPI + asyncpg), multiprocessing для сканера, lazy-загрузка плагинов. |

---

## 2. Технологический стек

### 2.1. Backend

| Компонент | Технология | Версия | Ссылка |
|-----------|-----------|--------|--------|
| Язык | Python | 3.11+ | https://www.python.org/ |
| Web-фреймворк | FastAPI | 0.100+ | https://fastapi.tiangolo.com/ |
| ASGI-сервер | Uvicorn | 0.23+ | https://www.uvicorn.org/ |
| Драйвер PostgreSQL | asyncpg | 0.28+ | https://magicstack.github.io/asyncpg/ |
| MPD-клиент | python-mpd2 | 3.1+ | https://python-mpd2.readthedocs.io/ |
| Валидация данных | Pydantic | 2.0+ | https://pydantic.dev/ |
| Логирование | structlog | 23.0+ | https://www.structlog.org/ |
| SSE-поддержка | sse-starlette | 1.6+ | https://github.com/sysid/sse-starlette |

### 2.2. Frontend

| Компонент | Технология | Версия | Ссылка |
|-----------|-----------|--------|--------|
| Интерактивность | HTMX | 1.9+ | https://htmx.org/ |
| Реактивность | Alpine.js | 3.13+ | https://alpinejs.dev/ |
| SSE-расширение | htmx-ext-sse | 1.9+ | https://htmx.org/extensions/sse/ |
| Шаблоны | Jinja2 | 3.1+ | https://jinja.palletsprojects.com/ |
| CSS-фреймворк | Tailwind CSS | 3.4+ | https://tailwindcss.com/ |

### 2.3. Инфраструктура

| Компонент | Технология | Версия | Ссылка |
|-----------|-----------|--------|--------|
| База данных | PostgreSQL | 15-alpine | https://www.postgresql.org/ |
| Аудио-движок | MPD | 0.23+ | https://www.musicpd.org/ |
| Reverse Proxy | Caddy | 2.7+ | https://caddyserver.com/ |
| Контейнеризация | Docker | 24.0+ | https://www.docker.com/ |
| Оркестрация | Docker Compose | 2.20+ | https://docs.docker.com/compose/ |

---

## 3. Архитектурная схема

### 3.1. Диаграмма компонентов

```text
┌─────────────────────────────────────────────────────────────────┐
│                         DOCKER HOST                              │
│                                                                  │
│  ┌──────────┐      ┌──────────────────────────────────────┐    │
│  │  Caddy   │─────▶│          FastAPI Backend             │    │
│  │ (HTTPS)  │      │  ┌─────────┐  ┌──────────────────┐  │    │
│  │          │      │  │  Auth   │  │   API Routes     │  │    │
│  └──────────┘      │  │Middleware│  │  /api/mpd/*      │  │    │
│       │            │  └─────────┘  │  /api/files/*    │  │    │
│       │            │               │  /api/plugins/*  │  │    │
│       │            │               └──────────────────┘  │    │
│       │            │                                      │    │
│       │            │  ┌─────────────────────────────────┐ │    │
│       │            │  │      Background Workers         │ │    │
│       │            │  │  ┌──────────┐  ┌────────────┐  │ │    │
│       │            │  │  │ Scanner  │  │ MPD Bridge │  │ │    │
│       │            │  │  │(Process- │  │  (SSE      │  │ │    │
│       │            │  │  │  Pool)   │  │  Monitor)  │  │ │    │
│       │            │  │  └──────────┘  └────────────┘  │ │    │
│       │            │  └─────────────────────────────────┘ │    │
│       │            │                                      │    │
│       │            │  ┌─────────────────────────────────┐ │    │
│       │            │  │    Plugin Engine (Subprocess)   │ │    │
│       │            │  │  - Изолированное выполнение     │ │    │
│       │            │  │  - Таймауты и лимиты памяти     │ │    │
│       │            │  └─────────────────────────────────┘ │    │
│       │            └──────────────────────────────────────┘    │
│       │                         │                               │
│       │                         ▼                               │
│       │            ┌────────────────────────┐                  │
│       │            │   PostgreSQL 15        │                  │
│       │            │  ┌──────────────────┐  │                  │
│       │            │  │ Роли:            │  │                  │
│       │            │  │ - scanner        │  │                  │
│       │            │  │ - app            │  │                  │
│       │            │  │ - plugin (RO)    │  │                  │
│       │            │  │ - admin          │  │                  │
│       │            │  └──────────────────┘  │                  │
│       │            └────────────────────────┘                  │
│       │                         ▲                               │
│       │                         │                               │
│       │            ┌────────────┴────────────┐                 │
│       │            │         MPD             │                 │
│       │            │  - music_directory      │                 │
│       │            │  - playlist_directory   │                 │
│       │            └─────────────────────────┘                 │
│       │                                                         │
└───────┼─────────────────────────────────────────────────────────┘
        │ HTTPS (auto-generated SSL)
        ▼
┌──────────────────┐
│   Браузер        │
│ (HTMX + Alpine)  │
└──────────────────┘
```

### 3.2. Поток данных

```text
Сценарий 1: Сканирование файлов
User → API → Scanner Worker → ProcessPool → Filesystem → asyncpg → PostgreSQL

Сценарий 2: Генерация плейлиста
User → API → Plugin Engine → subprocess → Plugin (.py) → asyncpg (role: plugin) → PostgreSQL (SELECT) → Backend → /playlists/*.m3u8 → MPD Client → MPD (load playlist)

Сценарий 3: Управление воспроизведением
User → API → MPD Bridge → python-mpd2 → MPD → SSE Monitor → FastAPI SSE Endpoint → Browser (EventSource) → UI Update
```

---

## 4. Структура проекта

```text
cratelocal/
├── docker-compose.yml
├── .env
├── Caddyfile
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                    # Точка входа FastAPI
│   ├── config.py                  # Конфигурация из .env
│   ├── database.py                # Пул соединений asyncpg
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── auth.py                # Middleware аутентификации
│   │   ├── files.py               # /api/files/*
│   │   ├── mpd.py                 # /api/mpd/*
│   │   ├── plugins.py             # /api/plugins/*
│   │   └── scanner.py             # /api/scanner/*
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── logging.py             # Настройка structlog
│   │   └── exceptions.py          # Кастомные исключения
│   │
│   ├── modules/
│   │   ├── scanner/
│   │   │   ├── __init__.py
│   │   │   ├── worker.py          # Логика сканирования
│   │   │   ├── hasher.py          # Вычисление хешей
│   │   │   └── sync.py            # Синхронизация с БД
│   │   │
│   │   ├── plugins/
│   │   │   ├── __init__.py
│   │   │   ├── loader.py          # Загрузка .py файлов
│   │   │   └── executor.py        # Изолированное выполнение
│   │   │
│   │   └── mpd/
│   │       ├── __init__.py
│   │       ├── client.py          # Обертка над python-mpd2
│   │       └── monitor.py         # SSE-мониторинг состояния
│   │
│   ├── templates/                 # Jinja2 шаблоны (HTMX)
│   │   ├── base.html
│   │   ├── player.html
│   │   └── admin.html
│   │
│   └── static/                    # Статические файлы
│       ├── css/
│       │   └── styles.css
│       └── js/
│           └── app.js             # Alpine.js компоненты
│
├── db/
│   ├── init/
│   │   ├── 01-roles.sql           # Создание ролей
│   │   ├── 02-schema.sql          # Создание таблиц
│   │   └── 03-indexes.sql         # Индексы
│   └── backups/                   # Директория для бэкапов
│
├── plugins/                       # Пользовательские плагины
│   └── example_playlist.py        # Пример плагина
│
├── playlists/                     # Сгенерированные .m3u8
│
└── media/                         # Музыкальная коллекция (mount)
```

---

## 5. Инфраструктура Docker

### 5.1. docker-compose.yml

```yaml
version: '3.8'

services:
  db:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: admin
      POSTGRES_PASSWORD: ${DB_ADMIN_PASSWORD}
      POSTGRES_DB: cratelocal
    volumes:
      - db_data:/var/lib/postgresql/data
      - ./db/init:/docker-entrypoint-initdb.d
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U admin"]
      interval: 10s
      timeout: 5s
      retries: 5

  backend:
    build: ./backend
    environment:
      - DATABASE_URL=postgresql://app:${DB_APP_PASSWORD}@db/cratelocal
      - AUTH_TOKEN=${AUTH_TOKEN}
      - MPD_HOST=mpd
      - MPD_PORT=6600
    volumes:
      - ./media:/media:ro
      - ./playlists:/playlists:rw
      - ./plugins:/plugins:ro
    depends_on:
      db:
        condition: service_healthy

  mpd:
    image: mpd
    volumes:
      - ./media:/media:ro
      - ./playlists:/playlists:rw
      - ./mpd.conf:/etc/mpd.conf:ro
    depends_on:
      - backend

  proxy:
    image: caddy:2-alpine
    ports:
      - "443:443"
      - "80:80"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      - backend

volumes:
  db_data:
  caddy_data:
  caddy_config:
```

### 5.2. Caddyfile (автоматический HTTPS)

```caddyfile
{
    auto_https disable_redirects
}

:443 {
    tls internal
    reverse_proxy backend:8000

    header {
        Strict-Transport-Security "max-age=31536000;"
        X-Content-Type-Options "nosniff"
        X-Frame-Options "DENY"
    }
}
```

---

## 6. Модель данных PostgreSQL

### 6.1. Ролевая модель

```sql
-- Роли пользователей
CREATE ROLE scanner LOGIN PASSWORD 'scanner_password';
CREATE ROLE app LOGIN PASSWORD 'app_password';
CREATE ROLE plugin LOGIN PASSWORD 'plugin_password';
CREATE ROLE admin LOGIN PASSWORD 'admin_password';

-- Права для scanner
GRANT SELECT, INSERT, UPDATE, DELETE ON files, tags TO scanner;

-- Права для app
GRANT SELECT, INSERT, UPDATE, DELETE ON tags, playlists TO app;
GRANT SELECT ON files TO app;

-- Права для plugin (только чтение)
GRANT SELECT ON files, tags, playlists TO plugin;

-- Права для admin
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO admin;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO admin;
```

### 6.2. Схема таблиц

```sql
CREATE TABLE files (
    id              BIGSERIAL PRIMARY KEY,
    absolute_path   TEXT NOT NULL UNIQUE,
    relative_path   TEXT NOT NULL,
    fast_hash       VARCHAR(64) NOT NULL,
    full_hash       VARCHAR(64),
    file_size       BIGINT NOT NULL,
    mtime           TIMESTAMP NOT NULL,
    is_deleted      BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_files_fast_hash ON files(fast_hash);
CREATE INDEX idx_files_relative_path ON files(relative_path);
CREATE INDEX idx_files_is_deleted ON files(is_deleted) WHERE is_deleted = TRUE;

CREATE TABLE tags (
    id          BIGSERIAL PRIMARY KEY,
    file_id     BIGINT NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    key         VARCHAR(128) NOT NULL,
    value       TEXT NOT NULL,
    created_at  TIMESTAMP DEFAULT NOW(),
    UNIQUE (file_id, key)
);

CREATE INDEX idx_tags_file_key ON tags(file_id, key);
CREATE INDEX idx_tags_key_value ON tags(key, value);

CREATE TABLE playlists (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(256) NOT NULL,
    plugin_name     VARCHAR(128) NOT NULL,
    params          JSONB,
    generated_at    TIMESTAMP DEFAULT NOW(),
    m3u8_path       TEXT NOT NULL,
    file_count      INTEGER NOT NULL
);

CREATE INDEX idx_playlists_plugin_name ON playlists(plugin_name);
CREATE INDEX idx_playlists_generated_at ON playlists(generated_at DESC);
```

---

## 7. Безопасность

### 7.1. Аутентификация
- Механизм: Bearer Token (GUID из .env).
- Передача: Заголовок Authorization: Bearer <GUID> или Cookie auth_token=<GUID>.
- Валидация: Middleware в FastAPI проверяет токен на каждом запросе.
- Генерация: uuid.uuid4() (криптостойкий UUIDv4).

### 7.2. Изоляция плагинов

```python
import subprocess
import asyncio
import json

async def execute_plugin(plugin_path: str, params: dict, timeout: int = 30):
    process = await asyncio.create_subprocess_exec(
        'python', plugin_path,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={'PLUGIN_DB_URL': 'postgresql://plugin:password@db/cratelocal'}
    )

    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(input=json.dumps(params).encode()),
            timeout=timeout
        )
        return json.loads(stdout.decode())
    except asyncio.TimeoutError:
        process.kill()
        raise PluginTimeoutError(f"Plugin timed out after {timeout}s")
```

### 7.3. HTTPS
- Сертификат: Самоподписанный (генерируется Caddy автоматически через tls internal).
- Протокол: TLS 1.3.
- HSTS: Включен (31536000 секунд).

---

## 8. Производительность и масштабирование

### 8.1. Оптимизации
- asyncpg: Пул соединений (min=5, max=20), prepared statements.
- Scanner: ProcessPoolExecutor(max_workers=2), batch INSERT через executemany.
- MPD Bridge: SSE вместо polling (снижение нагрузки на сервер).
- БД: Индексы на часто запрашиваемых полях.

### 8.2. Лимиты коллекции
- Текущий лимит: 100 000+ файлов.
- Ограничения: RAM для пула соединений asyncpg, диск для БД.
- Масштабирование: Горизонтальное (добавление реплик PostgreSQL при необходимости).

---

## 9. Мониторинг и логирование

### 9.1. Логирование
- Библиотека: https://www.structlog.org/
- Формат: JSON (для парсинга).
- Уровни: DEBUG, INFO, WARNING, ERROR, CRITICAL.
- Контекст: request_id, user_id, plugin_name.

---

## 10. Развертывание и сопровождение

### 10.1. Первоначальное развертывание

```bash
# 1. Клонировать репозиторий
git clone https://github.com/your-repo/cratelocal.git
cd cratelocal

# 2. Создать .env файл
cp .env.example .env
# Отредактировать .env (сгенерировать AUTH_TOKEN, пароли БД)

# 3. Запустить стек
docker-compose up -d

# 4. Проверить логи
docker-compose logs -f backend
```

### 10.2. Бэкапы PostgreSQL

```bash
# Автоматический бэкап (cron)
0 2 * * * docker-compose exec -T db pg_dump -U admin cratelocal | gzip > /backups/cratelocal_$(date +\%Y\%m\%d).sql.gz
```

---
Конец документа

