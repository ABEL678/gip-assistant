# gip-mcp-gateway — MCP-шлюз агентов (G-B03/G-B04)

Единственный контролируемый канал агента к данным ГИП-Ассистента:

    [Агент] → MCP/HTTP (agent JWT) → [gip-mcp-gateway] → HTTP (service JWT + X-Agent-Token) → [backend API] → [БД]

Периметр (ARCHITECTURE.md §7.6, RULES.md §12.5):

- шлюз — отдельный контейнер, к PostgreSQL **не** подключается; в образе нет
  SQLAlchemy/asyncpg/psycopg2. Durable-журнал пишется только через backend
  (`POST /api/agent-gateway/tool-calls`, service-токен, scope `audit:write`);
- бизнес-логики нет: права, проект, членство и мутации — на стороне backend;
- ровно **три** Tool, фиксированный набор (четвёртый — только через ревью);
- внешнего egress нет: сеть `agent_net` объявлена `internal: true`;
- сторонних MCP-серверов нет.

## Состав

```
gip-mcp-gateway/
  Dockerfile
  pyproject.toml                 # fastapi, uvicorn, httpx, pydantic-settings, python-jose, mcp==1.30.0
  gip_mcp_gateway/
    settings.py                  # env-настройки (корневой .env не парсится)
    auth.py                      # проверка agent JWT, contextvar текущего субъекта
    backend_client.py            # httpx.AsyncClient: Authorization service + X-Agent-Token + X-Request-Id
    tools.py                     # три Tool как чистые async-функции (без импорта mcp)
    profiles.py                  # профиль agent_rfi, реестр Tool, требуемые scope
    logging_json.py              # stdout-диагностика: секреты и ПД маскируются
    audit.py                     # безопасная сводка аргументов (тип/длина/SHA-256)
    limits.py                    # квоты (скользящее окно) и таймауты Tool
    mcp_server.py                # FastMCP, перехват неизвестного Tool, durable-журнал
    app.py                       # FastAPI: /healthz, agent JWT на /mcp, mount MCP
```

## Tool (ровно три)

| Tool | Что делает | Backend-эндпоинт | Scope |
|---|---|---|---|
| `read_rfi_remarks(project_id, include_log=False)` | просроченные RFI (и — по флагу — последние записи журнала проекта) | `GET /api/agent-gateway/rfis/overdue`, `GET /api/agent-gateway/agent-log` | `rfi:read`; при `include_log` ещё `agentlog:read` |
| `create_rfi(project_id, title, ...)` | создать RFI в привязанном проекте | `POST /api/agent-gateway/rfis` | `rfi:write` |
| `send_notification(project_id, entity_type=None, entity_id=None, message="")` | записать уведомление в `AgentLog` своего проекта (`action="notify"`) | `POST /api/agent-gateway/agent-log` | `agentlog:write` |

Профиль в P0 — только `agent_rfi`. Он берётся из проверенного agent-токена
(env `GATEWAY_AGENT_PROFILE` — только fallback для прямых/тестовых вызовов без
HTTP-контекста). `project_id` обязателен и обязан совпадать с привязанным к
субъекту; `send_notification(project_id=None)` запрещён. Вызов Tool вне
профиля/scope/проекта, неизвестный Tool, превышение квоты или таймаута
отклоняется **до** бизнес-мутации; неизвестный Tool перехватывается до
отклонения SDK и попадает в stdout и durable-журнал.

## Модель токенов (G-B03)

1. **Agent token** — JWT HS256 проектно-привязанного сервисного субъекта.
   Клеймы: `token_use=agent`, `iss`, `aud=gip-mcp-gateway`, `sub=<subject uuid>`,
   `jti`, `iat`, `exp`, `project_id`, `organization_id`, `owner_user_id`,
   `profile=agent_rfi`, `scope=[rfi:read,rfi:write,agentlog:read,agentlog:write]`.
   Выпускается только CLI backend; хранится реестром `jti` + записью субъекта.
   Gateway проверяет подпись/issuer/audience/срок локально и передаёт исходный
   токен в `X-Agent-Token`; backend на каждом запросе проверяет реестр, отзыв,
   статус субъекта, членство и полномочия владельца в проекте.
2. **Service token** — JWT HS256 `token_use=service`, `aud=gip-backend`,
   `sub=gip-mcp-gateway`, `jti`, `scope=[gateway:proxy,audit:write]`, `exp`.
   Транспортная идентичность gateway→backend (прокси и collector журнала).
   Сам по себе данных проекта не даёт: data-роуты дополнительно требуют
   валидный `X-Agent-Token` привязанного субъекта.

Отзыв субъекта/токена — запись в БД (`revoked_at`/статус); backend читает её на
каждом запросе, поэтому отзыв действует со следующего запроса. Gateway
stateless (без БД): отозванный токен получит 401 на первом же вызове backend.
Один static `GATEWAY_AGENT_TOKEN` больше не используется и не принимается.

## Переменные окружения

| Переменная | Где | Назначение |
|---|---|---|
| `GATEWAY_TOKEN_SECRET` | backend + gateway + CLI | HS256-секрет; пусто → `/api/agent-gateway` и `/mcp` отдают 401 |
| `GATEWAY_TOKEN_ISSUER` | backend + gateway | issuer (по умолчанию `gip-assistant`) |
| `GATEWAY_AGENT_AUDIENCE` | backend + gateway | audience agent-токена (`gip-mcp-gateway`) |
| `GATEWAY_SERVICE_AUDIENCE` | backend | audience service-токена (`gip-backend`) |
| `GATEWAY_SERVICE_TOKEN` | gateway | выпущенный service-токен (`issue-service-token`) |
| `BACKEND_BASE_URL` | gateway | в compose — `http://backend:8000` |
| `REQUEST_TIMEOUT` | gateway | таймаут HTTP-запроса к backend, сек (10) |
| `GATEWAY_TOOL_TIMEOUT_SECONDS` | gateway | таймаут выполнения Tool, сек (15) |
| `GATEWAY_TOOL_TIMEOUT_OVERRIDES_JSON` | gateway | точечно, секунды на Tool: `{"create_rfi": 8}` |
| `GATEWAY_QUOTA_WINDOW_SECONDS` | gateway | окно квот, сек (60) |
| `GATEWAY_QUOTA_PER_SUBJECT` / `GATEWAY_QUOTA_PER_PROJECT` / `GATEWAY_QUOTA_PER_TOOL` | gateway | дефолтные лимиты окна, вызовов: 120 / 300 / 60 |
| `GATEWAY_QUOTA_TOOL_OVERRIDES_JSON` | gateway | точечно, вызовов за окно на Tool: `{"create_rfi": 20}` |

Квоты — разумные настраиваемые дефолты, не SLA. Окно process-local на реплику
gateway; durable-журнал фиксирует фактические вызовы.

Все семь переменных (таймауты и квоты) прокинуты в контейнер `gateway` из
`docker/docker-compose.yml` как `${VAR:-default}`: значения по умолчанию
совпадают с `settings.py` (15 c / 60 c / 120 / 300 / 60, переопределения пусты),
менять их можно в корневом `.env` (см. `.env.example`) без правки compose.

## Выпуск и отзыв токенов

Секрет (один и тот же для backend, gateway и CLI; ≥32 байта случайных):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
# → GATEWAY_TOKEN_SECRET в .env
```

Миграция БД (из `backend/`): `alembic upgrade head` — создаёт
`mcp_service_subjects`, `mcp_agent_tokens`, `gateway_service_tokens`,
`tool_call_logs`.

Service-токен gateway→backend (из корня репозитория; печатается в stdout, в
логи не попадает):

```powershell
$env:GATEWAY_TOKEN_SECRET = "<секрет>"
.venv\Scripts\python.exe backend/scripts/manage_mcp_access.py issue-service-token
# → GATEWAY_SERVICE_TOKEN в .env
```

Проектно-привязанный субъект и его agent-токен (владелец — человек с
фактическим членством в проекте; профиль только `agent_rfi`):

```powershell
.venv\Scripts\python.exe backend/scripts/manage_mcp_access.py issue-subject `
    --name rfi-agent-project-a --project-id <uuid> --owner-user-id <uuid> `
    --scopes rfi:read,rfi:write,agentlog:read,agentlog:write --ttl-days 30
# stdout → agent-токен для конкретного агента/проекта
```

Дополнительный токен субъекта: `issue-token --subject <имя|uuid>`.
Немедленный отзыв: `revoke-subject --subject <имя|uuid> [--reason ...]`,
`revoke-agent-token --jti <uuid>`, `revoke-service-token --jti <uuid>`.
Старый `issue_gateway_token.py` оставлен обёрткой над `issue-service-token`.

## Запуск

```powershell
docker compose --env-file .env -f docker/docker-compose.yml up -d --build gateway
```

Без `--env-file .env` плейсхолдеры пусты: `/mcp` отвечает 401, вызовы backend
без валидных токенов отклоняются. Сеть `agent_net` остаётся `internal: true`;
gateway не подключён к БД и не получает DB_*/JWT_SECRET/LLM_*/TELEGRAM_*.

## Durable-журнал (G-B04)

На каждый вызов Tool gateway отправляет в backend-collector одну запись:
`request_id`, `correlation_id` (= request_id, тот же уходит в `X-Request-Id`),
`subject_id`, `token_jti`, `project_id`, `profile`, `tool`, `scopes`,
`required_scope`, `decision` (allowed/denied), `status`
(allowed/success/denied/error), `duration_ms`, `argument_bytes`,
`argument_hash`, `argument_summary` (только type/length/sha256), `error_code`,
`reason`. Значения аргументов, тексты RFI, `title`/`message`, ПД и секреты не
передаются и не хранятся. Collector принимает только service-токен со scope
`audit:write` и отклоняет лишние поля (422). stdout-строка `mcp_tool_call`
остаётся диагностикой; в ней `title`/`message` и секретные ключи маскируются.

## Health

```powershell
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/healthz').read().decode())"
```

Ожидаемый ответ: `{"status":"ok","tools":["read_rfi_remarks","create_rfi","send_notification"]}`.

## MCP: URL и smoke

Streamable HTTP MCP смонтирован в `/`, внутренний путь SDK — `/mcp`; фактический
URL — `http://gateway:8080/mcp` (внутри `agent_net`, наружу порт не публикуется).

    Authorization: Bearer <agent JWT, выпущенный issue-subject/issue-token>

Без заголовка, с битой подписью/сроком/issuer/audience — `401 {"detail":"Unauthorized"}`
до обработки MCP.

Smoke изнутри контейнера (токен агента передаётся вызывающей стороной; в env
самого gateway он не хранится):

```powershell
docker compose -f docker/docker-compose.yml exec -e GIP_AGENT_TOKEN="<agent JWT>" gateway python -c "
import asyncio, os
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    headers = {'Authorization': 'Bearer ' + os.environ['GIP_AGENT_TOKEN']}
    async with streamablehttp_client('http://127.0.0.1:8080/mcp', headers=headers) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print([t.name for t in (await s.list_tools()).tools])
            print(await s.call_tool('read_rfi_remarks', {'project_id': '<uuid привязанного проекта>'}))
asyncio.run(main())
"
```

Ожидаемо: три Tool, проекция просроченных RFI, одна stdout-строка на вызов и
одна запись `tool_call_logs` (проверяется на backend/БД). Чужой `project_id`
отклоняется до сервиса (404 от backend / deny на gateway) и попадает в журнал.

### Живой smoke G-B12 (воспроизводимый скрипт)

`backend/scripts/smoke_mcp_live.py` (+ `smoke_mcp_live_checks.py`,
`smoke_live_common.py`) проверяет живой `/mcp` и журналы: 401 без токена, ровно
3 Tool, отказ по scope и чужому проекту, неизвестный Tool → durable
`tool_call_logs` (denied/unknown_tool), успешный `create_rfi` без ПД в журнале,
немедленный отзыв токена, прямой HTTP backend (401/403/404), запись
`llm_call_logs` (denied red-external) без сырых полей. Пишет только тестовые
данные; destructive wipe/`down -v` в скрипте нет.

```powershell
# 1) засеять ТОЛЬКО test_*-БД и выпустить токены (dev-БД отклоняется)
.venv\Scripts\python.exe backend/scripts/smoke_mcp_live.py prepare `
    --dsn postgresql+psycopg2://gip:gip@127.0.0.1:15555/test_gip_smoke `
    --token-secret <GATEWAY_TOKEN_SECRET> --prepared-file .\smoke-prepared.json `
    --mcp-url http://127.0.0.1:18080/mcp --backend-url http://127.0.0.1:18000
# 2) прогнать проверки по поднятому стенду
.venv\Scripts\python.exe backend/scripts/smoke_mcp_live.py run `
    --prepared-file .\smoke-prepared.json --gateway-log gateway.log `
    --json-out smoke-result.json
```

Коды выхода: `0` passed, `1` failed, `2` blocked (нет стенда/конфигурации —
JSON со `status: blocked`), `3` partial (DSN тестовой БД не задан → проверки
БД пропущены). Без конфигурации скрипт ничего не делает и печатает понятную
причину. В CI job `live-mcp-smoke` поднимает эфемерный compose-проект
`gip_ci_smoke` с БД `test_gip_smoke` через overlay
`docker/docker-compose.smoke.yml` (loopback-порты 15555/18000/18080; базовый
compose не меняется), прогоняет миграции и `prepare`/`run`, сканирует stdout
gateway на маркер ПД и в `always()` удаляет только свой compose-проект.

## Проверка отказов

```powershell
# без agent-токена → 401
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import urllib.request,urllib.error; urllib.request.urlopen('http://127.0.0.1:8080/mcp')"
# egress заблокирован (agent_net internal: true)
docker compose -f docker/docker-compose.yml exec gateway `
    python -c "import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)"
# uid и read-only root FS
docker compose -f docker/docker-compose.yml exec gateway id
```

## Ограничения

- внешней доставки уведомлений нет: `send_notification` пишет только `AgentLog`;
- планировщика и LLM внутри шлюза нет;
- квоты — per-process gateway (не распределённый счётчик); durable-журнал —
  фактический след вызовов;
- новых опасных Tool/мутаций вне RFI-контура нет; такие операции в будущем
  требуют человека-валидатора (в этом инкременте только deny вне контура);
- живой MCP/Docker smoke в этом инкременте не запускался, если не указано иное
  в отчёте `_analysis/mpi_wave0_mcp_report.md`.
