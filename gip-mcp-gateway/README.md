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

## JSON-лог вызовов (и отказ неизвестного Tool)

Одна строка на вызов Tool, **дошедший до тела Tool** (известный Tool после
валидации аргументов) — логгер `gip_mcp_gateway`, `logging_json.log_call`:

```json
{"event": "mcp_tool_call", "tool": "read_rfi_remarks", "args": {"project_id": "…"}, "status": "ok", "duration_ms": 12.3, "request_id": "…"}
```

`status`: `ok`; `error: <Type>` (исключение Tool/backend, пишет
`run_tool_call`); `rejected: unknown_tool` — вызов **несуществующего** Tool.

**Остаточное ограничение (не регрессия R2):** если зарегистрированный Tool
вызван с нарушением схемы аргументов (например, `send_notification` без
обязательного `project_id`), ошибку бросает валидация FastMCP
(`Tool.run`/`call_fn_with_arg_validation`) **до** входа в функцию Tool —
`run_tool_call` не выполняется, и строки `mcp_tool_call` в логе нет. Ответ SDK
при этом прежний (`isError=true`, текст ошибки валидации). Логирование таких
отказов — отдельная задача (вне R2); здесь документация приведена к
фактическому поведению.

Неизвестное имя SDK отклоняет ещё до `run_tool_call`
(`ToolManager.call_tool` → `ToolError("Unknown tool: …")`). Чтобы отказ
попадал в JSON-лог и на живом `/mcp`, `mcp_server.GatewayFastMCP.call_tool`
пишет строку `rejected: unknown_tool` и пробрасывает исключение — ответ SDK
не меняется (`CallToolResult.isError=true`, текст `Unknown tool: <name>`).
Тест живого пути: `backend/tests/test_gateway_unknown_tool_log.py` (MCP-клиент
SDK → Streamable HTTP → ASGI `/mcp`, не прямой `run_tool_call`).

Безопасность лога: значения ключей `token`/`secret`/`password`/
`authorization`/`api_key` маскируются `***` (рекурсивно), строки длиннее
500 символов укорачиваются, имя Tool — до 200 символов; сам токен агента
(`Authorization`) и сервисный JWT в лог не попадают. `args` (в т.ч. аргументы
неизвестного Tool) ограничены: глубина ≤ 6, ≤ 50 элементов в словаре/списке,
строка ≤ 500 символов, общий бюджет обхода и ≤ 4096 байт сериализованного
`args`; обрезанные места помечаются `…(truncated)` (при превышении общего
бюджета — `{"truncated": "<превью>…(truncated)"}`).

## Чек-лист ревью (новый Tool / периметр / лог)

**Новый Tool** (четвёртый — только через ревью ARCHITECTURE §7.6):

- [ ] имя внесено в `profiles.TOOLS`/`ALLOWED_TOOLS` и осознанно разрешено
  профилю (`agent_rfi` или новому); `/healthz` и `mcp.list_tools()` дают ровно
  согласованный набор (`test_gateway_healthz.py`);
- [ ] у Tool обязательный `project_id`, он уходит в backend; доступ к проекту
  проверяет backend по клейму `projects` сервисного токена — тело запроса
  само по себе доступа не даёт;
- [ ] Tool ходит только через `BackendClient` (без SQL/сети напрямую), ошибки
  backend → `ToolError` без токена в тексте; маппинг payload — 1:1
  (`test_gateway_tools.py`);
- [ ] вызов идёт через `run_tool_call` → одна JSON-строка лога на вызов,
  дошедший до тела Tool; отказ профиля не доходит до backend
  (`test_gateway_scope.py`); отказы валидации аргументов известного Tool до
  входа в функцию сейчас не логируются (остаточное ограничение, см. выше);

**Периметр проекта (R2):**

- [ ] сервисный токен выпущен с `--projects <uuid,…>` (клейм `projects`), а
  `GATEWAY_SERVICE_TOKEN` в `.env` gateway обновлён; токен без клейма
  получает 403 (fail-closed);
- [ ] каждый роут `/api/agent-gateway/*` вызывает `ensure_gateway_project`
  **до** сервиса/БД; `GET`/`POST /api/agent-gateway/agent-log` требуют
  `project_id` (422 без него);
- [ ] тест «токен без нужного проекта → 403 без записи в `agent_logs`»
  зелёный: unit — `backend/tests/test_agent_gateway_routes.py`, интеграционный
  на реальной тестовой PostgreSQL (счётчики `agent_logs`/RFI до/после) —
  `test_agent_gateway_project_perimeter_db.py`; клейм/CLI —
  `test_gateway_token_projects.py`;
- [ ] `projects` не пишется в лог; сам токен — только в env.

**JSON-лог:**

- [ ] на каждый вызов Tool, дошедший до тела Tool, — ровно одна строка
  (`event`, `tool`, `args`, `status`, `duration_ms`, `request_id`);
- [ ] статусы: `ok`, `error: <Type>`, `rejected: unknown_tool`; отказ
  неизвестного Tool на живом `/mcp` логируется `GatewayFastMCP.call_tool`,
  ответ SDK не подменяется;
- [ ] секретные ключи замаскированы `***`; длина строки, глубина, число
  элементов и общий размер `args` ограничены (`test_gateway_logging_json.py`),
  имя Tool урезано; токена агента и сервисного JWT в строке нет;
- [ ] живой тест `test_gateway_unknown_tool_log.py` зелёный (не только прямой
  `run_tool_call`).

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
- MCP-клиентского smoke внутри контейнера в CI нет; живой MCP-путь
  (Streamable HTTP поверх ASGI, MCP-клиент SDK) проверяет
  `backend/tests/test_gateway_unknown_tool_log.py` (через штатный lifespan
  приложения), ядро Tool — `test_gateway_tools.py` на `httpx.MockTransport`;
- отказ валидации аргументов зарегистрированного Tool (до входа в функцию
  Tool) в JSON-лог не пишется — остаточное ограничение, отдельная задача.
