
# Файл 2: 03_Development_Specs.md

# Детальные ТЗ для разработки модулей CrateLocal

**Версия документа:** 1.0
**Дата:** 29 декабря 2026 г.
**Статус:** Утверждено
**Целевая аудитория:** Backend/Frontend разработчики

---

## Модуль 1: Аутентификация (Auth Middleware)

### 1.1. Назначение
Проверка валидности токена на всех защищенных эндпоинтах.

### 1.2. Технические требования

```python
# config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    auth_token: str
    database_url: str
    mpd_host: str = "mpd"
    mpd_port: int = 6600

    class Config:
        env_file = ".env"

settings = Settings()
```

```python
# api/auth.py
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from config import settings

class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in ["/health", "/static", "/favicon.ico"]:
            return await call_next(request)

        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            if token == settings.auth_token:
                return await call_next(request)

        cookie_token = request.cookies.get("auth_token")
        if cookie_token == settings.auth_token:
            return await call_next(request)

        raise HTTPException(status_code=401, detail="Unauthorized")
```

### 1.3. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| AUTH-01 | Запрос без токена | 401 Unauthorized |
| AUTH-02 | Запрос с валидным Bearer-токеном | 200 OK |
| AUTH-03 | Запрос с валидным Cookie-токеном | 200 OK |
| AUTH-04 | Запрос с невалидным токеном | 401 Unauthorized |

---

## Модуль 2: База данных (Database Pool)

### 2.1. Назначение
Управление пулом соединений с PostgreSQL через asyncpg.

### 2.2. Технические требования

```python
# database.py
import asyncpg
from config import settings

pool: asyncpg.Pool = None

async def init_db():
    global pool
    pool = await asyncpg.create_pool(
        settings.database_url,
        min_size=5,
        max_size=20,
        command_timeout=60
    )

async def close_db():
    global pool
    if pool:
        await pool.close()

async def get_connection(role: str = "app"):
    conn = await pool.acquire()
    await conn.execute(f"SET ROLE {role}")
    return conn

async def release_connection(conn):
    await conn.execute("RESET ROLE")
    await pool.release(conn)
```

```python
async def get_files():
    conn = await get_connection("app")
    try:
        rows = await conn.fetch("""
            SELECT id, absolute_path, relative_path
            FROM files
            WHERE is_deleted = FALSE
            LIMIT 100
        """)
        return rows
    finally:
        await release_connection(conn)
```

### 2.3. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| DB-01 | Инициализация пула при старте | Пул создан, min_size=5 |
| DB-02 | Получение соединения | Соединение активно |
| DB-03 | Освобождение соединения | Соединение возвращено в пул |
| DB-04 | Превышение max_size | Ожидание свободного соединения |

---

## Модуль 3: Сканер (Scanner)

### 3.1. Назначение
Рекурсивное сканирование директории /media, вычисление хешей, синхронизация с БД.

### 3.2. Технические требования

```python
# modules/scanner/worker.py
import asyncio
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from .hasher import compute_fast_hash
from .sync import sync_file_to_db

class ScannerWorker:
    def __init__(self, media_dir: str, extensions: list[str]):
        self.media_dir = Path(media_dir)
        self.extensions = set(extensions)
        self.lock_file = Path("/tmp/scan.lock")
        self.executor = ProcessPoolExecutor(max_workers=2)

    async def scan(self):
        if self.lock_file.exists():
            raise ScannerBusyError("Scan already in progress")

        self.lock_file.touch()
        try:
            files = await self._walk_directory()
            tasks = [self._process_file(f) for f in files]
            await asyncio.gather(*tasks)
        finally:
            self.lock_file.unlink()

    async def _walk_directory(self) -> list[Path]:
        files = []
        loop = asyncio.get_event_loop()

        def _walk():
            for root, _, filenames in os.walk(self.media_dir):
                for filename in filenames:
                    if Path(filename).suffix.lower() in self.extensions:
                        files.append(Path(root) / filename)
            return files

        return await loop.run_in_executor(self.executor, _walk)

    async def _process_file(self, file_path: Path):
        loop = asyncio.get_event_loop()
        fast_hash = await loop.run_in_executor(
            self.executor,
            compute_fast_hash,
            str(file_path)
        )
        await sync_file_to_db(file_path, fast_hash)
```

```python
# modules/scanner/hasher.py
import hashlib
from pathlib import Path

def compute_fast_hash(file_path: str) -> str:
    path = Path(file_path)
    file_size = path.stat().st_size
    hasher = hashlib.sha256()

    hasher.update(str(file_size).encode())

    with open(file_path, 'rb') as f:
        hasher.update(f.read(65536))
        if file_size > 65536:
            f.seek(-65536, 2)
            hasher.update(f.read(65536))

    return hasher.hexdigest()
```

```python
# modules/scanner/sync.py
from pathlib import Path
from database import get_connection, release_connection

async def sync_file_to_db(file_path: Path, fast_hash: str):
    conn = await get_connection("scanner")
    try:
        absolute_path = str(file_path)
        relative_path = str(file_path.relative_to("/media"))
        file_size = file_path.stat().st_size
        mtime = file_path.stat().st_mtime

        existing = await conn.fetchrow("""
            SELECT id, fast_hash, absolute_path
            FROM files
            WHERE absolute_path = $1
        """, absolute_path)

        if not existing:
            await conn.execute("""
                INSERT INTO files (absolute_path, relative_path, fast_hash, file_size, mtime)
                VALUES ($1, $2, $3, $4, to_timestamp($5))
            """, absolute_path, relative_path, fast_hash, file_size, mtime)
        elif existing['fast_hash'] != fast_hash:
            await conn.execute("""
                UPDATE files
                SET fast_hash = $1, file_size = $2, mtime = to_timestamp($3), updated_at = NOW()
                WHERE id = $4
            """, fast_hash, file_size, mtime, existing['id'])
    finally:
        await release_connection(conn)
```

### 3.3. API-контракты
- POST /api/scanner/start → 202 Accepted
- GET /api/scanner/status → 200 OK (is_running, files_processed, files_total)

### 3.4. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| SCAN-01 | Сканирование новой директории | Файлы добавлены в БД |
| SCAN-02 | Повторное сканирование без изменений | Файлы не дублируются |
| SCAN-03 | Изменение файла (fast_hash изменился) | Запись обновлена |
| SCAN-04 | Удаление файла с диска | is_deleted = TRUE |
| SCAN-05 | Параллельный запуск сканирования | Ошибка ScannerBusyError |

---

## Модуль 4: Движок плагинов (Plugin Engine)

### 4.1. Назначение
Загрузка, валидация и изолированное выполнение Python-плагинов для генерации плейлистов.

### 4.2. Технические требования

```python
# modules/plugins/executor.py
import asyncio
import json
from pathlib import Path

class PluginExecutor:
    def __init__(self, plugins_dir: str, timeout: int = 30):
        self.plugins_dir = Path(plugins_dir)
        self.timeout = timeout

    async def execute(self, plugin_name: str, params: dict) -> list[int]:
        plugin_path = self.plugins_dir / f"{plugin_name}.py"
        if not plugin_path.exists():
            raise PluginNotFoundError(f"Plugin {plugin_name} not found")

        process = await asyncio.create_subprocess_exec(
            'python', str(plugin_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={
                'PLUGIN_DB_URL': 'postgresql://plugin:plugin_password@db/cratelocal',
                'PYTHONUNBUFFERED': '1'
            }
        )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(input=json.dumps(params).encode()),
                timeout=self.timeout
            )
            if process.returncode != 0:
                raise PluginExecutionError(f"Plugin failed: {stderr.decode()}")

            result = json.loads(stdout.decode())
            return result.get('file_ids', [])
        except asyncio.TimeoutError:
            process.kill()
            raise PluginTimeoutError(f"Plugin timed out after {self.timeout}s")
```

```python
# plugins/example_playlist.py
import os
import json
import psycopg2

DESCRIPTION = "Генерирует плейлист из файлов, которые еще не были воспроизведены"
PARAMS_SCHEMA = {
    "limit": {"type": "integer", "default": 100, "description": "Максимальное количество треков"}
}

def main():
    params = json.loads(input())
    limit = params.get("limit", 100)

    db_url = os.environ['PLUGIN_DB_URL']
    conn = psycopg2.connect(db_url)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT f.id
        FROM files f
        LEFT JOIN tags t ON f.id = t.file_id AND t.key = 'played'
        WHERE f.is_deleted = FALSE AND t.id IS NULL
        LIMIT %s
    """, (limit,))

    file_ids = [row[0] for row in cursor.fetchall()]
    print(json.dumps({"file_ids": file_ids}))

    cursor.close()
    conn.close()

if __name__ == "__main__":
    main()
```

### 4.3. API-контракты
- GET /api/plugins → 200 OK (список доступных плагинов)
- POST /api/plugins/{plugin_name}/generate → 201 Created (playlist_id, name, file_count, m3u8_path)

### 4.4. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| PLUG-01 | Загрузка списка плагинов | Возвращается список .py файлов |
| PLUG-02 | Выполнение валидного плагина | Создается .m3u8 файл |
| PLUG-03 | Плагин с бесконечным циклом | TimeoutError через 30 сек |
| PLUG-04 | Плагин с ошибкой в коде | PluginExecutionError |
| PLUG-05 | Плагин пытается изменить БД | Ошибка прав доступа (role: plugin) |

---

## Модуль 5: MPD Bridge

### 5.1. Назначение
Проксирование команд управления воспроизведением между API и MPD, мониторинг состояния через SSE.

### 5.2. Технические требования

```python
# modules/mpd/client.py
from mpd import MPDClient
from config import settings

class MPDBridge:
    def __init__(self):
        self.client = MPDClient()
        self.client.connect(settings.mpd_host, settings.mpd_port)

    def status(self) -> dict:
        return self.client.status()

    def currentsong(self) -> dict:
        return self.client.currentsong()

    def play(self):
        self.client.play()

    def pause(self, pause: bool = True):
        self.client.pause(int(pause))

    def next(self):
        self.client.next()

    def previous(self):
        self.client.previous()

    def seek(self, position: float):
        self.client.seekcur(position)

    def repeat(self, mode: str):
        if mode == '2':
            self.client.single(1)
            self.client.repeat(1)
        else:
            self.client.single(0)
            self.client.repeat(int(mode))

    def load_playlist(self, playlist_name: str):
        self.client.clear()
        self.client.load(playlist_name)
        self.client.play()
```

```python
# modules/mpd/monitor.py
import asyncio
import json
from fastapi import Request
from sse_starlette.sse import EventSourceResponse
from .client import MPDBridge

async def sse_endpoint(request: Request):
    async def event_generator():
        bridge = MPDBridge()
        while True:
            if await request.is_disconnected():
                break

            state = {
                "status": bridge.status(),
                "currentsong": bridge.currentsong()
            }

            yield {
                "event": "mpd_state",
                "data": json.dumps(state)
            }
            await asyncio.sleep(1)

    return EventSourceResponse(event_generator())
```

### 5.3. API-контракты
- GET /api/mpd/status → 200 OK
- GET /api/mpd/currentsong → 200 OK
- POST /api/mpd/play, /pause, /next, /previous, /seek, /repeat
- GET /api/mpd/stream → text/event-stream

### 5.4. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| MPD-01 | Получение статуса | Возвращается текущее состояние |
| MPD-02 | Команда play | Воспроизведение начинается |
| MPD-03 | Команда pause | Воспроизведение приостанавливается |
| MPD-04 | SSE-подключение | Клиент получает обновления каждую секунду |
| MPD-05 | Загрузка плейлиста | MPD очищает очередь и загружает новый плейлист |

---

## Модуль 6: Веб-интерфейс (HTMX + Alpine.js)

### 6.1. Назначение
Предоставление пользователю интерфейса для управления файлами, плейлистами и воспроизведением без этапа сборки (no-build).

### 6.2. Технические требования

```html
<!-- templates/player.html -->
{% extends "base.html" %}

{% block content %}
<div x-data="playerState()" x-init="init()">
    <div class="bg-white rounded-lg shadow p-6 mb-4">
        <h2 class="text-2xl font-bold" x-text="currentSong.Title || 'No track'"></h2>
        <p class="text-gray-600" x-text="currentSong.Artist"></p>

        <div class="mt-4">
            <input type="range"
                   :min="0"
                   :max="status.duration || 0"
                   :value="status.elapsed || 0"
                   @change="seek($event.target.value)"
                   class="w-full">
            <div class="text-sm text-gray-500">
                <span x-text="formatTime(status.elapsed)"></span> /
                <span x-text="formatTime(status.duration)"></span>
            </div>
        </div>

        <div class="flex gap-2 mt-4">
            <button @click="previous()" class="px-4 py-2 bg-blue-500 text-white rounded">⏮</button>
            <button @click="togglePlay()" class="px-4 py-2 bg-green-500 text-white rounded">
                <span x-text="status.state === 'play' ? '⏸' : '▶'"></span>
            </button>
            <button @click="next()" class="px-4 py-2 bg-blue-500 text-white rounded">⏭</button>
        </div>

        <div class="flex gap-2 mt-4">
            <button @click="like('yes')" class="px-4 py-2 bg-green-500 text-white rounded">👍 Like</button>
            <button @click="like('no')" class="px-4 py-2 bg-red-500 text-white rounded">👎 Dislike</button>
        </div>
    </div>
</div>

<script>
function playerState() {
    return {
        status: {},
        currentSong: {},
        init() {
            const eventSource = new EventSource('/api/mpd/stream');
            eventSource.addEventListener('mpd_state', (e) => {
                const data = JSON.parse(e.data);
                this.status = data.status;
                this.currentSong = data.currentsong;
            });
        },
        togglePlay() {
            fetch(this.status.state === 'play' ? '/api/mpd/pause' : '/api/mpd/play', {method: 'POST'});
        },
        next() { fetch('/api/mpd/next', {method: 'POST'}); },
        previous() { fetch('/api/mpd/previous', {method: 'POST'}); },
        seek(position) {
            fetch('/api/mpd/seek', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({position: parseFloat(position)})
            });
        },
        like(value) {
            fetch('/api/files/tags', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    absolute_path: this.currentSong.file,
                    key: 'like',
                    value: value
                })
            });
        },
        formatTime(seconds) {
            if (!seconds) return '0:00';
            const mins = Math.floor(seconds / 60);
            const secs = Math.floor(seconds % 60);
            return `${mins}:${secs.toString().padStart(2, '0')}`;
        }
    }
}
</script>
{% endblock %}
```

### 6.3. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| UI-01 | Открытие страницы плеера | Отображается текущий трек |
| UI-02 | Нажатие Play/Pause | Воспроизведение запускается/останавливается |
| UI-03 | Обновление прогресс-бара через SSE | Прогресс обновляется в реальном времени |
| UI-04 | Нажатие Like | Тег like=yes добавляется в БД |

---

## Модуль 7: API для управления файлами и тегами

### 7.1. API-контракты
- GET /api/files?page=1&limit=100&search=artist → 200 OK (files, total, page, limit)
- POST /api/files/tags → 200 OK
```json
{
    "absolute_path": "/media/artist/album/track.mp3",
    "key": "like",
    "value": "yes"
}
```
- DELETE /api/files/tags → 200 OK
```json
{
    "absolute_path": "/media/artist/album/track.mp3",
    "key": "like"
}
```

### 7.2. Тест-кейсы
| ID | Описание | Ожидаемый результат |
|----|----------|---------------------|
| FILE-01 | Получение списка файлов | Возвращается пагинированный список |
| FILE-02 | Добавление нового тега | Тег создан в БД |
| FILE-03 | Обновление существующего тега | Значение обновлено |
| FILE-04 | Удаление тега | Тег удален из БД |

---

## Приложение A: Переменные окружения (.env)

```env
# Аутентификация
AUTH_TOKEN=your-secure-uuid-v4-token-here

# PostgreSQL
DB_ADMIN_PASSWORD=secure_admin_password
DB_SCANNER_PASSWORD=secure_scanner_password
DB_APP_PASSWORD=secure_app_password
DB_PLUGIN_PASSWORD=secure_plugin_password

# MPD
MPD_HOST=mpd
MPD_PORT=6600

# Scanner
SCAN_EXTENSIONS=.mp3,.flac,.wav,.ogg,.m4a

# Plugins
PLUGIN_TIMEOUT_SECONDS=30
```

---

## Приложение B: Чек-лист приемки MVP

- [ ] docker-compose up -d разворачивает все сервисы.
- [ ] HTTPS работает с самоподписанным сертификатом (Caddy).
- [ ] Аутентификация по GUID работает (401 без токена, 200 с токеном).
- [ ] Сканирование 1000 файлов завершается успешно, таблицы files и tags заполнены.
- [ ] Плагин example_playlist.py генерирует .m3u8 файл.
- [ ] MPD загружает сгенерированный плейлист и начинает воспроизведение.
- [ ] Веб-интерфейс отображает текущий трек и прогресс-бар.
- [ ] Кнопки Play/Pause/Next/Previous работают.
- [ ] Кнопка Like добавляет тег в БД.
- [ ] SSE обновляет состояние плеера в реальном времени.

---
Конец документа