# gip-mcp-gateway — MCP-шлюз агентов (шаг 4.3 / 6.12f)

Единственный контролируемый канал агента к данным ГИП-Ассистента:

    [Контейнер агента] → MCP/HTTP → [gip-mcp-gateway] → HTTP → [backend API] → [БД]

Периметр (ARCHITECTURE.md §7.6, RULES.md §12.5):

- шлюз — отдельный контейнер, к PostgreSQL **не** подключается; в образе нет
  SQLAlchemy/asyncpg/psycopg2;
- бизнес-логики нет: проекция, права и мутации — на стороне backend;
- ровно **три** Tool, фиксированный набор (четвёртый — только через ревью);
- внешнего egress нет: сеть `agent_net` объявлена `internal: true`;
- сторонних MCP-серверов нет.

## Состав

```
gip-mcp-gateway/
  Dockerfile
  pyproject.toml                 # fastapi, uvicorn, httpx, pydantic-settings, mcp==1.30.0
  gip_mcp_gateway/
    settings.py                  # env-настройки (корневой .env не парсится)
    backend_client.py            # httpx.AsyncClient + Authorization: Bearer <service token>
    tools.py                     # три Tool как чистые async-функции (без импорта mcp)
    profiles.py                  # профиль agent_rfi, реестр Tool, ACTION_NOTIFY
    logging_json.py              # одна JSON-строка лога на вызов, маскирование секретов
    mcp_server.py                # FastMCP + регистрация трёх Tool
    app.py                       # FastAPI: /healthz, токен агента, mount MCP на /mcp
```

## Tool (ровно три)

| Tool | Что делает | Backend-эндпоинт | Scope |
|---|---|---|---|
| `read_rfi_remarks(project_id, include_log=False)` | просроченные RFI (и — по флагу — последние записи журнала) | `GET /api/agent-gateway/rfis/overdue`, `GET /api/agent-gateway/agent-log` | `rfi:read`, `agentlog:read` |
| `create_rfi(project_id, title, ...)` | создать RFI в проекте | `POST /api/agent-gateway/rfis` | `rfi:write` |
| `send_notification(project_id, entity_type=None, entity_id=None, message="")` | записать уведомление в `AgentLog` (`action="notify"`); `project_id` обязателен; внешней доставки нет | `POST /api/agent-gateway/agent-log` | `agentlog:write` |

Профиль агента — `GATEWAY_AGENT_PROFILE`; в шаге 4.3 единственный профиль
`agent_rfi` (доступны все три Tool). Вызов Tool вне профиля или несуществующего
Tool отклоняется **до** обращения к backend.

## Периметр проекта (R2, долг 4.3(а))

Сервисный токен gateway→backend ограничен проектами — клеймом `projects`
(JSON-список UUID). Backend проверяет его на каждом роуте
`/api/agent-gateway/*` **до** обращения к сервису/БД:

- `project_id` из запроса (query у `GET`, тело у `POST`) входит в `projects`
  токена → запрос обрабатывается;
- проекта нет в `projects` → `403 {"detail": "project not allowed: <uuid>"}`,
  в `agent_logs`/`rfi` ничего не пишется;
- у токена **нет** клейма `projects` (токен старого выпуска) → `projects`
  пуст, любой проектный роут получает `403`: fail-closed, режима «без клейма =
  все проекты» нет. Старые токены перевыпускаются с `--projects` (см. ниже) и
  заменяются в `GATEWAY_SERVICE_TOKEN` у gateway (и в backend, если он
  используется как эталон);
- `project_id` обязателен: `GET /api/agent-gateway/agent-log` без него — `422`
  (журнал «по всем проектам» больше не отдаётся), `POST /api/agent-gateway/agent-log`
  без него — `422` (запись `AgentLog` без проекта не создаётся). В Tool
  `send_notification` `project_id` — обязательный аргумент; `read_rfi_remarks`
  и `create_rfi` уже требовали его.

Имя проекта не является секретом: `project_id` и так адресует запрос. Состав
`projects` виден только из подписанного токена; сам токен gateway — только в
env, в JSON-лог не попадает (маскируется по ключу `authorization`/`token`).

## Переменные окружения

| Переменная | Где | Назначение |
|---|---|---|
| `GATEWAY_TOKEN_SECRET` | backend + скрипт выпуска | HS256-секрет сервисного токена; пусто → сервисная поверхность backend отдаёт 401 |
| `GATEWAY_SERVICE_TOKEN` | gateway | готовый JWT gateway→backend (выпускается скриптом) |
| `GATEWAY_AGENT_TOKEN` | gateway | opaque-токен агента→gateway (`Authorization: Bearer` на `/mcp`) |
| `GATEWAY_AGENT_PROFILE` | gateway | профиль агента, по умолчанию `agent_rfi` |
| `BACKEND_BASE_URL` | gateway | в compose — `http://backend:8000` |
| `REQUEST_TIMEOUT` | gateway | таймаут запроса к backend, секунды (по умолчанию 10) |

## Генерация токенов

Секрет (один и тот же для backend и выпуска токена; ≥32 байта случайных):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
# → GATEWAY_TOKEN_SECRET в .env
```

Сервисный токен gateway→backend (из корня репозитория, секрет берётся
из окружения; сам токен печатается в stdout и в логи не попадает):

```powershell
$env:GATEWAY_TOKEN_SECRET = "<секрет>"
.venv\Scripts\python.exe backend/scripts/issue_gateway_token.py `
    --scopes rfi:read,rfi:write,agentlog:read,agentlog:write `
    --projects <uuid-проекта>[,<uuid-проекта>...]
# → GATEWAY_SERVICE_TOKEN в .env
```

`--projects` обязателен (минимум один UUID через запятую); негодный UUID или
пустой список — код возврата 2, токен не печатается. Значения нормализуются к
каноничным строкам UUID, дубли убираются, порядок детерминированный.

> **Миграция после R2:** токен, выпущенный до появления `--projects`, не
> содержит клейма `projects` и на любой проектный роут получит `403
> project not allowed: ...`. Перевыпустите токен с `--projects` и обновите
> `GATEWAY_SERVICE_TOKEN` в `.env` (и перезапустите gateway).

Токен агента (opaque, ≥32 байта):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
# → GATEWAY_AGENT_TOKEN в .env
```

`.env` в git не коммитится; в `.env.example` — пустые плейсхолдеры.

## Запуск

```powershell
# gateway получает только свои переменные (GATEWAY_*), поэтому значения
# подставляются из корневого .env через --env-file:
docker compose --env-file .env -f docker/docker-compose.yml up -d --build gateway
```

Без `--env-file .env` плейсхолдеры `GATEWAY_*` в compose будут пустыми:
`/mcp` начнёт отвечать `401` (закрытый по умолчанию шлюз), а
`GATEWAY_SERVICE_TOKEN` — пустой, поэтому вызовы backend пойдут без валидного
сервисного токена.

Контейнер `gip_mcp_gateway`: `read_only`, `tmpfs /tmp`, `cap_drop: ALL`,
`no-new-privileges`, `user 10001:10001`, только сеть `agent_net`
(host-порт не публикуется), лимиты `cpus: 0.5`, `memory: 256M`.

## Health

```powershell
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/healthz').read().decode())"
```

Ожидаемый ответ (без auth, для docker healthcheck):

```json
{"status": "ok", "tools": ["read_rfi_remarks", "create_rfi", "send_notification"]}
```

## MCP: фактический URL

Streamable HTTP MCP смонтирован в `/`, внутренний путь SDK — `/mcp`, поэтому
**фактический URL — `http://gateway:8080/mcp`** (внутри сети `agent_net`;
снаружи хоста порт не публикуется). Заголовок обязателен:

    Authorization: Bearer <GATEWAY_AGENT_TOKEN>

Без заголовка (или при несовпадении токена) — `401 {"detail": "Unauthorized"}`
до обработки MCP.

## Smoke MCP-клиентом

Изнутри контейнера (в образе уже есть MCP SDK и токен из env):

```powershell
docker compose -f docker/docker-compose.yml exec gateway python -c "
import asyncio, os
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    headers = {'Authorization': 'Bearer ' + os.environ['GATEWAY_AGENT_TOKEN']}
    async with streamablehttp_client('http://127.0.0.1:8080/mcp', headers=headers) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print([t.name for t in (await s.list_tools()).tools])
            print(await s.call_tool('read_rfi_remarks', {'project_id': '<uuid проекта>'}))
asyncio.run(main())
"
```

Ожидаемо: список из трёх Tool и проекция просроченных RFI; каждый вызов
пишет одну JSON-строку в stdout контейнера (`tool`, `args` с маскированием
секретов, `status`, `duration_ms`, `request_id`).

## Проверка отказов

```powershell
# без токена агента → 401
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import urllib.request,urllib.error; urllib.request.urlopen('http://127.0.0.1:8080/mcp')"
# egress заблокирован (agent_net internal: true)
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)"
# uid и read-only root FS
docker compose -f docker/docker-compose.yml exec gateway id
```

## Ограничения шага

- внешней доставки уведомлений (Telegram) нет: `send_notification` пишет только
  `AgentLog` (решение владельца 09.12.2026);
- планировщика и LLM внутри шлюза нет;
- MCP-клиентского smoke-теста в CI нет: `pytest backend/tests` проверяет ядро
  (`tools.py`) на `httpx.MockTransport`, без живого MCP-транспорта.
