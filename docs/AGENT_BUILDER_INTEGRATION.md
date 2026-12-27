# Интеграция GIP-Assistant ↔ конструктор агентов СОД (К7)

> change `gip-agent-builder-integration`; волна 2.2 (GIP-сторона): задачи
> 3.1–3.7, 4.1–4.2; волна 2.4B: фронтенд GIP — задачи 5.4–5.6 (раздел 6).
> Контракт СОД: `SPINE_CONTRACTS_K7_AGENT_BUILDER.md` (ред. 1.1, репозиторий
> СОД). Адаптер `gip_tools.py` СОД (4.3–4.6) и пакет ядра редактора (5.1–5.3) —
> волна 2.4A; ниже — **точный контракт** и описание GIP-стороны.
> Волна 2.6 (задачи 7.1–7.8): общие фикстуры К7, сквозной сценарий
> BFF → мок СОД, страж токена/URL СОД, выкатка/откат — раздел 8.

## 1. Состав GIP-стороны

| Слой | Файл |
|---|---|
| Порт + DTO/исключения (чистый домен, stdlib) | `backend/src/domain/ports/agent_builder_port.py` |
| DTO BFF (Pydantic) | `backend/src/application/dto/agent_builder.py` |
| Use case (привязка проекта, контекст запуска, периметр) | `backend/src/application/use_cases/agent_builder_service.py` |
| HTTP-адаптер К7 к СОД (httpx) | `backend/src/adapters/agent_builder/client.py` |
| BFF `/api/agent-builder/*` | `backend/src/adapters/api/routes/agent_builder.py` |
| Маппинг ошибок СОД → коды GIP | `backend/src/adapters/api/errors.py` (`register_agent_builder_exception_handlers`) |
| Инструменты GIP для агентов СОД (`/api/agent-gateway/agent-tools/*`) | `backend/src/adapters/api/routes/agent_gateway_tools.py` |
| DTO инструментов | `backend/src/application/dto/agent_tools.py` |
| Аудит инструментов | `backend/src/domain/entities/agent_tool_audit.py`, `adapters/db/models/agent_tool_audit.py`, `adapters/db/repositories/agent_tool_audit_repo.py`, миграция `b1c2d3e4f5a6` |

Прямых HTTP-вызовов СОД из роутов/фронтенда нет: только `AgentBuilderPort`
(реализация — `AgentBuilderClient`). Клиент умеет обращаться только к
whitelist путей К7 (`/graphs/`, `/graphs/{id}/`, `/templates/`, `/validate/`,
`/runs/`, `/runs/{id}/`, `.../events/`, `.../trace/`, `.../cancel/`,
`.../resume/`) и только разрешёнными методами; whitelist «метод + путь»
проверяется в `_request`.

## 2. Настройки (только окружение; `.env` не коммитится)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `SOD_AGENT_BUILDER_ENABLED` | флаг интеграции К7 | `false` |
| `SOD_BASE_URL` | корень API СОД **включая `/api/v1`** (как `SPINE_BASE_URL`), напр. `https://sod.example.ru/api/v1` | пусто |
| `SOD_AGENT_BUILDER_TOKEN` | Bearer `ApiToken` СОД со scope `agent:read,agent:write,agent:run,agent:resume`; только секреты деплоя | пусто |
| `SOD_AGENT_BUILDER_SCOPES` | ожидаемые scope токена (CSV); preflight: нет scope → 403 без сети; пусто → ни один вызов не разрешён | `agent:read,agent:write,agent:run,agent:resume` |
| `SOD_AGENT_BUILDER_TIMEOUT_SECONDS` | таймаут одной попытки | `10.0` |
| `SOD_AGENT_BUILDER_MAX_ATTEMPTS` | попыток для GET и идемпотентных POST | `3` |
| `SOD_AGENT_BUILDER_BACKOFF_BASE_SECONDS` / `..._MAX_SECONDS` | backoff ретраев | `0.5` / `8.0` |
| `SOD_AGENT_BUILDER_COMPANY` | привязка компании **только для диагностики**; в запросы не уходит (компания = токен СОД) | пусто |
| `SOD_AGENT_BUILDER_PROJECT_MAP` | привязка проектов GIP → `project_external_id` СОД: CSV пар `gip_project_uuid=sod_project_external_id` | пусто |

Fail-closed: флаг выключен, или пуст токен, или пуст `SOD_BASE_URL` →
`AgentBuilderClient` не создаётся вовсе (`Container.agent_builder_port is
None`), BFF-маршруты отвечают `503 {"code": "agent_builder_disabled"}` без
сетевых вызовов. `GET /api/agent-builder/meta` вернёт `{"enabled": false}`.

Ретраи клиента: только `GET` и `POST /runs/` (тот же `Idempotency-Key` и то же
тело), `POST /validate/`; `POST /graphs/`, `PUT /graphs/{id}/`, `cancel/`,
`resume/` — одна попытка. Повторяются таймауты, транспортные ошибки, `429` и
`5xx`. `follow_redirects=False`; редирект → ошибка контура (не следуем).
Токен не логируется (заголовки/тела не пишутся; текст ошибки санитизируется).

## 3. BFF `/api/agent-builder/*` (браузер → GIP)

Аутентификация — существующие `get_current_user` (JWT GIP; без токена —
`401`), изоляция проекта — `enforce_ownership` по `project_id` пути
(нет доступа/проекта → `404 {"detail": "Объект не найден"}` **до** вызова
СОД), ролевой гейт `ROLE_GUARD` по матрице GIP (наблюдатель/чтение:
`POST`/`PUT` → `403` до вызова СОД).

Проект и инициатор подставляются сервером:
- `project_external_id` — из `SOD_AGENT_BUILDER_PROJECT_MAP` по `project_id`
  пути; проект вне привязки → `409 {"detail": "Проект не привязан к СОД",
  "code": "project_not_bound"}` без вызова СОД (для запусков/наблюдения);
- `actor_external_id` = UUID текущего пользователя GIP;
- `on_behalf_of` = email пользователя (иначе имя, иначе UUID).

Тело запроса строгое (`extra="forbid"`): `context`, `project_external_id`,
`actor_external_id`, `project_id`, `source` в теле → `422`; проект берётся
только из пути.

| Метод | Путь | Тело / query | Ответ СОД (проксируется) |
|---|---|---|---|
| GET | `/api/agent-builder/meta` | — | `200 {enabled, schema_version}` (без СОД) |
| GET | `/api/agent-builder/projects/{project_id}/graphs` | — | `200 {schema_version, graphs[], count}` |
| POST | `/api/agent-builder/projects/{project_id}/graphs` | `{name, description?, mode?, graph}` | `201 {schema_version, graph, version}` |
| GET | `/api/agent-builder/projects/{project_id}/graphs/{graph_id}` | `?version=N` | `200 {schema_version, graph, version?}` |
| PUT | `/api/agent-builder/projects/{project_id}/graphs/{graph_id}` | `{graph_json, base_version}` | `200 {schema_version, graph, version}` |
| GET | `/api/agent-builder/projects/{project_id}/templates` | — | `200 {schema_version, templates[], count}` |
| POST | `/api/agent-builder/projects/{project_id}/validate` | `{graph_json}` | `200 {schema_version, valid, errors[], warnings[]}` |
| POST | `/api/agent-builder/projects/{project_id}/runs` | заголовок `Idempotency-Key` (обяз.), тело `{graph_version: int}` **или** `{graph: int, version: int}` + `input{}` | `201 {schema_version, run}`; повтор ключа у СОД → `200` с тем же `run` (BFF отдаёт статус СОД) |
| GET | `/api/agent-builder/projects/{project_id}/runs` | `?status=&graph=` | `200 {schema_version, runs[], count}`; отфильтровано BFF по `run.context.project_external_id == project_external_id` проекта |
| GET | `/api/agent-builder/projects/{project_id}/runs/{run_id}` | — | `200 {schema_version, run}` (только запуск своего проекта, иначе 404) |
| GET | `/api/agent-builder/projects/{project_id}/runs/{run_id}/events` | `?after_seq=N` (≥0) | `200 {schema_version, run_id, status, is_terminal, events[], next_after_seq, has_more}` |
| GET | `/api/agent-builder/projects/{project_id}/runs/{run_id}/trace` | — | `200 {schema_version, run_id, ...трасса}` |
| POST | `/api/agent-builder/projects/{project_id}/runs/{run_id}/cancel` | тело необязательно (лишние поля → 422) | `200 {schema_version, run}`; в СОД уходит `{actor_external_id, on_behalf_of}` |
| POST | `/api/agent-builder/projects/{project_id}/runs/{run_id}/resume` | `{decision: approve\|reject\|edit, data?, comment?}` (≤500) | `200 {schema_version, run}`; в СОД уходит тело + `actor_external_id`, `on_behalf_of` |

Пример запуска:

```http
POST /api/agent-builder/projects/<project_uuid>/runs
Authorization: Bearer <user-access-jwt GIP>
Content-Type: application/json
Idempotency-Key: 8f4c2d1e-...-action-1

{"graph_version": 12, "input": {"query": "Проверь просроченные RFI"}}
```

В СОД уходит `{"graph_version": 12, "input": {...}, "context": {"source":
"gip", "project_external_id": "<sod project ext id>", "actor_external_id":
"<user uuid>", "on_behalf_of": "user@example.com"}}`.

**Типы селектора запуска (К7).** `graph`, `version`, `graph_version` — целые
числа (в СОД `parse_run_create` принимает только `int`, строка `"9"` → `422
invalid_field`). GIP DTO `AgentBuilderRunCreateRequest` объявляет
`graph: int | None` (ge=1), `version/graph_version: int | None` (ge=1), `bool`
отвергается; устаревшая строка `"9"` от клиента приводится Pydantic к `9`,
нечисловая — `422` BFF. Порт `AgentBuilderRunRequest.graph: int | None`, а
`to_dict()` приводит пару к `int` перед отправкой в СОД. Фронтенд
(`AgentRunLauncher`, `agentBuilderAdapter.createRun`) отправляет номер графа
числом. Фильтр списка `GET .../runs?graph=<id>` остаётся строкой query.

Без `Idempotency-Key` на создании запуска → `422 {"detail": "Требуется
заголовок Idempotency-Key"}`.

### 3.1. Коды ошибок BFF (конверт `{detail, code, ...}`)

| Ситуация | HTTP | `code` |
|---|---|---|
| нет JWT GIP | 401 | (стандартный ответ GIP) |
| нет доступа к проекту / проекта нет | 404 | (стандартный `detail: Объект не найден`) |
| нет роли на запись | 403 | (стандартный ответ GIP) |
| СОД 401/403 или scope не настроен локально | 403 | `agent_builder_forbidden` |
| СОД 404 (`graph_not_found`, `graph_version_not_found`, `run_not_found`, `project_not_found`) | 404 | `agent_builder_not_found`, `sod_code` |
| СОД 422 (`validation_error`, `invalid_graph`, `payload_rejected`) | 422 | `agent_builder_validation_error`, `sod_code`, `issues[]`, `reason?` |
| СОД 409 (`state_conflict`, `idempotency_conflict`, `human_timeout`) | 409 | `agent_builder_conflict`, `sod_code`, `reason` |
| таймаут СОД | 504 | `agent_builder_timeout` |
| СОД недоступен (5xx/транспорт после попыток) | 503 | `agent_builder_unavailable` |
| интеграция выключена/не настроена | 503 | `agent_builder_disabled` |
| проект GIP не привязан к СОД | 409 | `project_not_bound` |
| прочий сбой контура | 502 | `agent_builder_error` |

В ответах нет стека, внутренних деталей СОД и сервисного токена: тексты
`detail` фиксированы, `issues` — безопасные замечания валидации (обрезаны).
Остальные разделы GIP не затрагиваются (отдельные обработчики исключений).

## 4. Сервисные инструменты GIP (`/api/agent-gateway/agent-tools/*`) — для СОД

Базовый префикс: `{GIP_BASE_URL}/api/agent-gateway/agent-tools` (порт
backend GIP, по умолчанию `8000`; сервисный маршрут той же поверхности
`/api/agent-gateway`, что уже использует MCP-шлюз). Порт в docker-сети —
порт backend-сервиса GIP (см. `docker/`), путь — как в таблице.

Авторизация — **только** сервисный JWT HS256 (как в существующем gateway):
`Authorization: Bearer <service token>`, `iss=gip-assistant`,
`aud=gip-backend`, подпись `GATEWAY_TOKEN_SECRET`, `jti` в реестре
`gateway_service_tokens` (не отозван, не истёк), scope из пересечения
claim-скопов и скопов записи реестра. Пользовательский JWT GIP (другой
секрет/audience) → `401`. Нет нужного scope → `403 {"detail": "scope
required: ..."}` без чтения данных.

Scope:

| Маршрут | Scope |
|---|---|
| `GET  /projects/{project_id}` | `agent-tools:project:read` |
| `GET  /projects/{project_id}/tasks` | `agent-tools:tasks:read` |
| `GET  /projects/{project_id}/tasks/{task_id}` | `agent-tools:tasks:read` |
| `GET  /projects/{project_id}/rfis/overdue` | `agent-tools:rfi:read` |
| `POST /projects/{project_id}/tasks` | `agent-tools:tasks:write` |
| `PATCH /projects/{project_id}/tasks/{task_id}` | `agent-tools:tasks:write` |

Периметр проекта: `project_id` пути обязан быть в `SOD_AGENT_BUILDER_PROJECT_MAP`
(GIP-проект, привязанный к проекту СОД). Проект вне привязки → `404 {"detail":
"Объект не найден"}` без чтения данных (существование не раскрывается).
Задача вне `project_id` пути → `404`. Удаления задачи нет (`DELETE` → 405).

### 4.1. Чтение — схемы ответов

`GET /projects/{project_id}` → `200`:

```json
{"id": "<uuid>", "name": "Проект GIP", "code": "P-1", "status": "PD"}
```

`status` — стадия проекта GIP (`PP`/`PD`/`RD`), `null` если не задана.

`GET /projects/{project_id}/tasks?` (без параметров; до 200 задач) → `200`:

```json
[{"id": "<uuid>", "project_id": "<uuid>", "title": "Задача",
  "description": null, "status": "IN_PROGRESS", "deadline": "2026-12-31"}]
```

`status` — `TaskStatus` GIP (`NOT_STARTED`, `IN_PROGRESS`, `REVIEW`, `REWORK`,
`DONE`, `CANCELLED`) или `null` (терпимое чтение); `deadline` — дата или
`null`. Пустой список — `200 []` (не ошибка).

`GET /projects/{project_id}/tasks/{task_id}` → `200` один объект той же
схемы; чужая/несуществующая задача → `404`.

`GET /projects/{project_id}/rfis/overdue` → `200`:

```json
[{"id": "<uuid>", "project_id": "<uuid>", "title": "RFI",
  "rfi_due_date": "2026-12-01", "rfi_state": "OPEN"}]
```

Просроченные RFI проекта (`rfi_due_date < today`, состояние не терминальное).
Пустой список — `200 []`.

### 4.2. Запись — запросы/ответы, HITL, идемпотентность

Обязательные заголовок **`Idempotency-Key`** (≤100 символов) и поле тела
**`approval_id`** (строка 1…200 — идентификатор одобренного решения HITL
СОД). Нет `Idempotency-Key` (или пустой/длиннее 100) → `422 {"detail": "..."}`;
нет/пустой `approval_id` или лишние поля тела → `422` (стандартный конверт
валидации FastAPI `{"detail": [...]}`). Без одобрения данные не меняются.

`POST /projects/{project_id}/tasks` → `201`:

```http
Authorization: Bearer <service-jwt>
Idempotency-Key: approval-123-action-1

{"approval_id": "approval-123", "title": "Новая задача",
 "description": "описание", "status": "IN_PROGRESS", "deadline": "2027-01-15"}
```

`status` необязателен (по умолчанию `NOT_STARTED`), `description`/`deadline`
— `null` допустимы. Ответ — `AgentToolTaskRead` (та же схема, что элемент
списка задач), `status_code=201`.

`PATCH /projects/{project_id}/tasks/{task_id}` → `200`:

```json
{"approval_id": "approval-124", "title": "Новое название",
 "status": "DONE", "deadline": "2027-02-01"}
```

Меняемые поля: `title`, `description`, `status`, `deadline` (только явно
переданные; `title`/`status` не могут быть `null`; хотя бы одно поле — иначе
422). Ответ — `AgentToolTaskRead`.

Идемпотентность: ключ области `(project_id, SHA-256(Idempotency-Key))` —
хранится в аудите (`agent_tool_audit.idempotency_key_hash`, сырой ключ не
пишется). Повтор с тем же ключом и **тем же** телом (`request_hash` включает
`approval_id`, поля и `task_id` для PATCH) → возвращается сохранённый
ответ (`200`/`201` как у первого вызова), задача повторно не создаётся/
не меняется; пишется аудит-запись `status="replayed"`. Тот же ключ с другим
телом → `409 {"detail": "Idempotency-Key уже использован с другим телом
запроса"}`. Уникальность `(project_id, idempotency_key_hash)` в БД —
частичный UNIQUE-индекс. Гонка одинаковых запросов (F-6а, 26.12.2026): вставка
задачи и записи ключа идёт в SAVEPOINT; при `IntegrityError` от частичного
UNIQUE вложенная транзакция откатывается (дубль задачи не остаётся), запись
перечитывается по ключу/проекту и возвращается сохранённый replay-ответ — как
при обычном повторе, без `500`; тот же ключ с другим телом в гонке → `409`.

Аудит (`agent_tool_audit`): каждая успешная операция чтения/записи и повтор
— запись с полями `actor` (сервисный субъект токена), `token_jti`, `tool`
(`get_project`, `list_tasks`, `get_task`, `list_overdue_rfis`, `create_task`,
`update_task`), `operation` (`read`/`write`), `scope`, `project_id`,
`approval_id`, `entity_type`/`entity_id`, `status` (`ok`/`replayed`/`error`),
`idempotency_key_hash`, `request_hash`, `response` (снимок DTO задачи),
`details` (`count`, `fields`, `replayed_of`, ...), `error_code` (для
`update_task` вне проекта: `task_not_found`). Секреты, токен и сырые тела
не пишутся. Запись аудита идёт в транзакции запроса (без ручного
`commit`); отказ по токену/scope/привязке проекта — до аудита.

### 4.3. Выпуск сервисного токена для адаптера СОД

```cmd
.venv\Scripts\python.exe backend\scripts\manage_mcp_access.py issue-service-token ^
  --subject sod-agent-builder ^
  --scopes agent-tools:project:read,agent-tools:tasks:read,agent-tools:tasks:write,agent-tools:rfi:read
```

CLI допускает `agent-tools:*` в `ALLOWED_SERVICE_SCOPES`; для минимальных
прав выпускайте отдельный токен без `gateway:proxy`/`audit:write`. Отзыв:
`revoke-service-token --jti <jti>`. Срок — `--ttl-days` (по умолчанию 30).

## 5. Проверка

```cmd
.venv\Scripts\python.exe -m pytest backend/tests/test_agent_builder_port.py ^
  backend/tests/test_agent_builder_client.py backend/tests/test_agent_builder_settings.py ^
  backend/tests/test_agent_builder_service.py backend/tests/test_agent_builder_bff.py ^
  backend/tests/test_agent_gateway_tools.py backend/tests/test_route_access_guards.py ^
  backend/tests/test_permission_gate.py -q
```

Миграция: `alembic upgrade head` (из `backend/`) — head `b1c2d3e4f5a6`
(`agent_tool_audit`).

## 6. Фронтенд GIP: вкладка «Агенты» (волна 2.4B, задачи 5.4–5.6)

**Пакет.** `@sod/agent-builder-editor@0.1.0` — вендоренный tarball
`frontend/vendor/sod-agent-builder-editor-0.1.0.tgz` (копия
`frontend/agent-builder/vendor/sod-agent-builder-editor-0.1.0.tgz` из СОД,
SHA-256 `573288CF44F386874F62A78AF4BE44ECA342A367C672FFEB89950C77AD389A59`,
67 917 байт; перепакован 26.12.2026 по F-1 — `GraphEditor.tsx` 780 строк,
вынесен `src/canvas/flowView.ts`).
Зависимость в `frontend/package.json`:
`"@sod/agent-builder-editor": "file:vendor/sod-agent-builder-editor-0.1.0.tgz"`;
`frontend/package-lock.json` фиксирует resolved/integrity → `npm ci` ставит пакет
из tarball. Ядро не меняется; Bootstrap в GIP не подключается — в бандле нет
импортов bootstrap, семантические классы ядра (`btn`, `card`, `alert`,
`form-control`, …) стилизует тема хоста.

**Обёртка и тема.** `frontend/src/components/agent-builder/AgentBuilderHost.tsx`
рендерит `AgentBuilderEditor` с GIP-адаптером `EditorApi` (`theme="gip"`) и
показывает баннер последней ошибки API (`onApiError`, `data-testid="agent-builder-host-error"`).
Стили: `agent-builder-theme.css` — селектор `.agent-builder[data-ab-theme="gip"]`
маппит CSS-переменные `--ab-*` на токены GIP (`--foreground`, `--muted-foreground`,
`--card`, `--muted`, `--border`, `--primary`, `--accent`, `--destructive`,
`--s-review-*`, `--s-done-*`, `--s-wait-*`, `--s-attention-*`, радиусы/фокус-кольцо
`--focus-ring`) и оформляет классы-обёртки ядра в духе shadcn/ui (без
CSS-модулей и Bootstrap); стили и React Flow пакета подключаются импортом
`@sod/agent-builder-editor/style.css`.

**Адаптер.** `frontend/src/lib/agentBuilderAdapter.ts` — `createGipEditorApi({projectId, graphId, onNavigate})`
поверх `frontend/src/api/agentBuilderApi.ts` (HTTP — только `frontend/src/api/client.ts`):

| EditorApi | BFF `/api/agent-builder` |
|---|---|
| `validateGraph` | `POST .../projects/{id}/validate` → `{valid, errors, warnings}` → `{is_valid, issues}` |
| `saveGraphVersion` | `PUT .../projects/{id}/graphs/{graphId}` `{graph_json, base_version}` |
| `getGraphDetail` | `GET .../graphs/{graphId}` → `current_version` (из `version`) |
| `getGraphVersion(n)` | `GET .../graphs/{graphId}?version=n` → `{version: {graph_json, …}}` |
| `importGraph` (новый граф) | `POST .../graphs` `{name, mode?, graph}` → `created: true` |
| `importGraph` (target_graph_id) | `PUT .../graphs/{target}`; `base_version` < 1 → берётся `current_version` |
| `createRun` | `POST .../runs` `{graph: <id числом>, version, input}` + `Idempotency-Key` (мемоизируется по отпечатку действия, см. ниже) |
| `listRuns` / `getRunEvents` / `getRunTrace` | `GET .../runs?graph=<id>`, `GET .../runs/{run}/events?after_seq=N`, `GET .../runs/{run}/trace` |
| `cancelRun` / `resumeRun` | `POST .../runs/{run}/cancel` `{}` / `POST .../runs/{run}/resume` `{decision, data?, comment?}` |
| `editorUrlForGraph` / `navigate` | `/projects/{projectId}/agents?graph=<id>` / `onNavigate` хоста (React Router) |

Новых BFF-маршрутов не потребовалось (бэкенд не менялся).

**Идемпотентность запуска из редактора.** `EditorApi.createRun(payload, signal)`
не несёт ключ, поэтому адаптер мемоизирует `Idempotency-Key` по отпечатку
действия `(projectId, graph, version, канонический input)`: повтор после
ошибки/таймаута (SOD уже создал запуск) и одновременный двойной вызов несут
тот же ключ (одновременный — один POST, двойной клик → один запуск);
изменённый запрос (ввод/версия/граф) — новый ключ. Успешный ответ (201 или
повторный `200` с тем же `run`) закрывает действие: следующий явный запуск с
теми же данными — новое действие с новым ключом. Форма запуска
`AgentRunLauncher` по-прежнему использует детерминированный `gip-run-<hash>`
по черновику.

**Ошибки.** `toEditorApiError` разбирает конверт BFF `{detail, code, sod_code, reason, issues}`:
409 (`reason`/`sod_code` = `version_conflict`) → `EditorApiError(409, 'version_conflict')` →
ядро показывает выбор «Загрузить актуальную версию» / «Сохранить как новую»
(вторая ветка берёт актуальный `current_version` через `GET .../graphs/{id}` и
повторяет `PUT` с локальными правками); 422 `invalid_graph` →
`EditorApiError(422, 'invalid_graph', issues[])` → сообщение и список замечаний,
подсветка узла/поля по `node_id`/`path`; граф и введённые значения остаются в
состоянии, dirty не сбрасывается. Отмена (`AbortSignal`) пробрасывается как есть;
сеть → `EditorApiError(0, 'network_error')`.

**Маршрут и доступ.** `frontend/src/App.tsx`: `projects/:projectId/agents` внутри
`<Route element={<ProtectedRoute />}>` → `<Layout />`; пункт «Агенты» —
`ProjectSectionNav`. Страница `frontend/src/pages/AgentBuilderPage.tsx`:
1) `GET /api/projects/{id}` (существующая проверка доступа GIP; 403/404 → экран
ошибки, запросы в BFF/СОД не уходят); 2) `GET /api/agent-builder/meta` (флаг К7,
`enabled=false` → заглушка); 3) `GET .../graphs` + `GET .../templates`; 4) выбранный
граф `?graph=<id>` (по умолчанию первый) → `GET .../graphs/{id}` → хост.
Без графов показываются все шаблоны СОД (`GET .../templates/`): с волны 2 СОД это
3 встроенных `builtin:*` + 24 шаблона должностей `institute:<position_code>` с
`metadata`. Страница группирует их по источнику (`src/lib/agentTemplates.ts`):
«Встроенные шаблоны СОД» и «Агенты института (шаблоны должностей)», у карточек —
бейдж источника («СОД»/«Институт») и `position_code` у институтских; неизвестные id
не отбрасываются (группа «Прочие шаблоны»). Старый ответ из 3 `builtin:` без
`metadata` показывает одну группу — как прежде. «Создать граф» → `POST .../graphs`
с `name/description/mode/graph` выбранного шаблона как есть → переход на
`?graph=<id>`. В форме запуска (`AgentRunLauncher.tsx`) цель институтского шаблона
подписана «Шаблон (Институт): …», value — `template:institute:<code>`; создание
графа из него идёт тем же потоком, id шаблона в тело запроса не передаётся. Роли без права записи (`canWrite(user.role)` —
OBSERVER/неизвестная роль): бейдж «Только просмотр», кнопка создания скрыта,
редактор получает `canWrite=false` (сохранение/HITL скрыты ядром; backend
`ROLE_GUARD` остаётся последним рубежом).

**Тесты.** `frontend/tests/agent-builder/`: `adapter.test.tsx` (маршруты BFF и
маппинг ответов/ошибок 409/422/403/404/503/сеть/отмена), `host.test.tsx` (холст
React Flow, инспектор, `data-ab-theme="gip"`, режим только чтения),
`persistence.test.tsx` (успех, 409 + обе ветки, 422 с подсветкой, данные не
потеряны), `page.test.tsx` (загрузка проекта/meta/графов/шаблонов, нет доступа →
нет запросов в BFF, `enabled=false`, OBSERVER, создание из шаблона, вкладка в
навигации). Запуск: `cd frontend && npm ci && npm run build && npm test`
(`node --test` — 159, Vitest — 31 в 4 файлах; `npm run lint` — 0 ошибок).
Backend-прокси 409/422 покрыт `backend/tests/test_agent_builder_bff.py`
(`test_sod_error_mapping`, `test_422_invalid_graph_issues_passed_through`,
`test_409_human_timeout_reason`) — 116 passed вместе с
`test_route_access_guards.py` и `test_permission_gate.py`. Ручной сценарий в
реальном браузере не выполнялся (нет живого контура СОД/LLM в этой сессии) —
не проверено.

## 7. Рабочее место «Агенты» GIP (волна 2.5, задачи 6.1–6.6)

**Маршрут и доступ.** `frontend/src/App.tsx`: `projects/:projectId/agents/runs` —
`frontend/src/pages/AgentWorkspacePage.tsx` (внутри `ProtectedRoute` → `Layout`).
Вкладки раздела — `frontend/src/components/agent-builder/AgentWorkspaceTabs.tsx`:
«Запуски и история» (`/agents/runs`) и «Конструктор графов» (`/agents`); пункт
ленты проекта «Агенты» активен на обеих. Гейты те же, что у конструктора:
`GET /api/projects/{id}` → доступ к проекту (403/404 → экран ошибки, в BFF/СОД
запросов нет) → `GET /api/agent-builder/meta` (`enabled=false` → заглушка
«Сервис агентов не подключён»; флаг публикуется в
`frontend/src/lib/agentBuilderAvailability.ts`, и `ProjectSectionNav` скрывает
вкладку «Агенты»; пока флаг неизвестен — вкладка видима) → `GET .../graphs`,
`GET .../templates`, `GET .../runs`. Новых BFF-маршрутов нет, backend-прокси
не менялся; добавлены только точечные backend-тесты прав.

**6.1 Запуск и история.** `AgentRunLauncher.tsx`: выбор цели (граф `graph:<id>`
или шаблон `template:<id>`), JSON-вход (`parseRunInput`: только JSON-объект),
кнопка «Запустить». Граф → `POST .../runs` `{graph, version, input}`; шаблон →
`POST .../graphs` (один раз) → запуск созданной версии. `Idempotency-Key`
детерминирован по черновику (`deterministicIdempotencyKey` в
`frontend/src/lib/agentRuns.ts`: проект + цель + версия + канонический JSON
входа) → повторный клик/тот же черновик не создаёт второй запуск; кнопка
блокируется на время запроса (+ синхронный `inFlightRef`). 409/422 показываются
понятным сообщением (`describeAgentServiceError`). `AgentRunHistory.tsx`:
история запусков с фильтрами «статус» и «граф» (`status`, `graph` уходят в
`GET .../runs`), строки кликабельны → монитор.

**6.2 Опрос.** `frontend/src/hooks/useAgentRuns.ts` (`useAgentRunEvents`,
TanStack Query): ключ `["agent-builder","run-events",project,run,cursor]`,
`queryFn` → `GET .../runs/{id}/events?after_seq=<cursor>`; `refetchInterval`
(1500 мс) пока статус не терминальный (`succeeded/failed/cancelled/
budget_exceeded/guardrail_blocked`) и нет ошибки; курсор — максимум из
текущего, `next_after_seq` и `seq` событий (не уменьшается); `has_more` →
следующая порция; склейка по `seq` без дублей; ошибка → опрос остановлен,
сообщение и «Повторить» с последнего `seq`; терминальный `initialStatus` →
опрос не стартует. `AgentRunMonitor.tsx`: статус, активный шаг, токены, итог,
ошибка запуска, отмена (`POST .../cancel`), форма HITL, трасса.

**6.3 Трасса и replay.** `AgentRunTrace.tsx` + `buildReplaySteps`
(`frontend/src/lib/agentRuns.ts`): данные только из `GET .../runs/{id}/trace`
(события + спаны: длительность, токены, статус, модель; сырые тексты LLM и
секреты не запрашиваются и не рендерятся), шаги сортируются по `seq`,
навигация «назад/вперёд» и выбор шага. Replay — чистая функция по сохранённым
данным: никаких POST запуска/cancel/resume и вызовов инструментов/LLM.

**6.4 HITL.** `AgentHitlForm.tsx` при `paused_human`: «Одобрить / Отклонить /
Отредактировать» (+ комментарий; для «Отредактировать» — JSON-данные
`data` с валидацией) → `POST .../runs/{id}/resume` `{decision, data?, comment?}`
→ опрос до терминального статуса. 409 (`human_timeout` / пауза уже завершена)
→ сообщение «Время ожидания решения истекло» + актуальный статус через
`GET .../runs/{id}`, без повторного запуска.

**6.5 Деградация.** `describeAgentServiceError`: 503 «Сервис агентов временно
недоступен» (повтор), 504 «Сервер СОД не ответил вовремя» (повтор), сеть «Нет
связи с сервером» (повтор), 403/404 — без повтора, 409/422 — конфликт/замечания
сервера. Ошибки графов/шаблонов/истории локализованы в своих блоках — форма,
история и вкладки проекта продолжают работать; бесконечной загрузки нет.

**6.6 Права.** Frontend: `canWrite(user.role)` (OBSERVER/неизвестная роль) →
бейдж «Только просмотр» и строка-предупреждение, форма запуска отключена,
кнопки запуска/отмены скрыты, HITL-форма только для чтения, POST не уходят.
Backend (без изменений, guard уже был): `ROLE_GUARD` → 403 OBSERVER на
`POST/PUT` графов, `POST /runs`, `cancel`, `resume` при чтении 200; нет доступа
к проекту → 404 без вызова СОД; чужой запуск → 404 (в СОД только `get_run`).

**Тесты.** Vitest+RTL (`frontend/tests/agent-builder/`): `workspace.test.tsx`
(10: списки/фильтры, Idempotency-Key + двойной клик, 409/422, шаблон, meta
503/504, графы 503, disabled → вкладка скрыта, OBSERVER, нет доступа к
проекту), `polling.test.tsx` (8: after_seq, has_more, сбой/повтор без дублей,
терминальный initialStatus + чистые помощники), `run-monitor.test.tsx` (5:
approve/reject/edit, 409 human_timeout, replay только GET). Итого Vitest 54 в
7 файлах, `node --test` 159. Playwright:
`frontend/e2e/agent-workspace.spec.ts` + `frontend/playwright.config.ts`
(`@playwright/test`, chromium, Vite dev-server `127.0.0.1:4317`, весь `/api/**`
замокан `page.route`, без СОД/LLM и прод-`.env`) — сценарий «запуск шаблона →
`paused_human` → одобрение → `succeeded`; replay только читает GET».
Запуск: `cd frontend && npx playwright install chromium && npm run test:e2e`.
Backend: `pytest backend/tests/test_agent_builder_bff.py
backend/tests/test_route_access_guards.py backend/tests/test_permission_gate.py -q`
— 118 passed (добавлены `test_foreign_run_404_all_proxied_ops`,
`test_no_project_access_404_all_project_routes_without_sod_call`).

**Не проверено:** живой контур СОД/LLM (реальные запуски, реальный BFF-прокси)
в этой сессии не поднимался; Playwright идёт на замоканном BFF.

## 8. Волна 2.6: контрактные фикстуры, страж, выкатка и откат (задачи 7.1–7.8)

**Общие фикстуры К7 (7.1).** `backend/tests/fixtures/k7/` — 19 JSON-файлов +
`manifest.json` (SHA-256 каждого файла); байт-в-байт копия
`agent_builder/contracts/k7/` из СОД. Состав: ответы `graph_list`, `graph_detail`,
`validate`, `validate_invalid`, `run_create`, `run_detail`, `run_list`, `events`,
`resume`; запросы GIP→СОД `run_create.request.json` (граф/версия, вход, `context`:
`source='gip'`, `project_external_id`, `actor_external_id`, `on_behalf_of`) и
`resume.request.json` (`decision`, `comment`, инициатор); 8 конвертов ошибок —
`401 unauthorized`, `403 forbidden`, `404 graph_not_found`,
`409 idempotency_conflict`, `409 state_conflict` (`reason=run_not_paused`),
`422 validation_error` (`reason=graph_version_required`), `422 invalid_graph`,
`422 invalid_human_decision`. `schema_version` всех успешных ответов —
`agent-builder-v1`. Тесты: `backend/tests/test_agent_builder_k7_contract.py`
(16 тестов) — хеши `manifest.json`; DTO запросов собирают ровно фикстуру; DTO
ответов BFF и httpx-клиент (`AgentBuilderClient` + `httpx.MockTransport`)
разбирают те же файлы; ошибки маппятся в типизированные исключения порта с
`code`/`reason`/`http_status`; негативная самопроверка — мутация поля фикстуры
в памяти (переименование `graphs`, смена `schema_version`, удаление `payload`
события) роняет контрактную проверку, файлы не изменяются. СОД-сторона:
`external_api/tests/test_k7_contract_fixtures.py` (16 тестов) сверяет с этими же
фикстурами форму реальных ответов К7.

**Сквозной сценарий BFF → мок СОД (7.2).**
`backend/tests/test_agent_builder_contract_flow.py` (3 теста): реальные BFF-роуты
GIP + `AgentBuilderService` + настоящий `AgentBuilderClient`, вместо СОД —
`httpx.MockTransport` (без сети, реального СОД и LLM). Сценарий: `GET graphs` →
`POST runs` с `Idempotency-Key` → `GET events?after_seq=0` (`paused_human`,
`human.requested`) → `POST resume` `{decision: approve, comment}` → `GET events?
after_seq=1` (`succeeded`, `is_terminal=true`, `run.succeeded`), `GET run` —
`succeeded`. Проверено по исходящим запросам GIP→СОД: только
`{SOD_BASE_URL}/agent-builder/*` с `Authorization: Bearer`, тело запуска несёт
`context` (`source='gip'`, `project_external_id` из `SOD_AGENT_BUILDER_PROJECT_MAP`,
`actor_external_id` = id текущего пользователя GIP, `on_behalf_of` = email),
тело resume — `decision`, `comment`, `actor_external_id`, `on_behalf_of`, курсор
`after_seq` растёт `0 → 1`; токен и URL СОД не попадают в ответы BFF. Статическая
проверка фронтенда: `frontend/src/api/agentBuilderApi.ts` вызывает только
`apiClient` GIP по путям `/agent-builder/...` (база `/api`), в agent-builder-коде
фронтенда нет `SOD_BASE_URL`, `SOD_AGENT_BUILDER_TOKEN`, `SOD_AGENT_BUILDER_PROJECT_MAP`,
`/api/v1/agent-builder`, `fetch`/`axios`/`XMLHttpRequest`.

**Страж (7.3).** `backend/tests/test_agent_builder_secret_guard.py`. Порядок:
`cd frontend; npm run build` → `pytest backend/tests/test_agent_builder_secret_guard.py`.
Нет `frontend/dist/assets` или в нём нет `*.js|*.css` — явный fail с сообщением
(не тихий pass). Проверки: (а) в каждом `dist/assets/*.js|css` нет имён
`SOD_AGENT_BUILDER_TOKEN`, `SOD_BASE_URL`, `SOD_AGENT_BUILDER_PROJECT_MAP`, пути
`/api/v1/agent-builder` и абсолютных URL `…/api/v1/agent-builder`; (б) нет значений
`SOD_AGENT_BUILDER_TOKEN`/`SOD_BASE_URL` из окружения (если обе переменные не
заданы — явный `pytest.skip` только этой проверки значений, структурный страж
выполняется; на стенде с настроенным окружением проверка выполняется); (в) ответы
BFF (`/meta`, `graphs`, `runs` 201, ошибка 404 СОД) содержат токен/URL? — нет:
клиент на `MockTransport` с канарейкой/значением из env, ответы проверяются
целиком; (г) негативная самопроверка — подстановка синтетических канареек
токена/URL/имени переменной в синтетический код, фикстуру и текст ответа роняет
страж. Реальный токен в тестах не используется и не печатается. Прогон без env —
3 passed, 2 skipped; с синтетическими `SOD_AGENT_BUILDER_TOKEN`/`SOD_BASE_URL` —
5 passed.

**Выкатка (7.4; прод-действия — только владелец, в волне 2.6 не выполнялись).**
1. **СОД API (+миграции):** выкатить ветку `feat/agent-builder-k7`; `manage.py migrate`
   (`external_api.0002` — choices scope, `external_api.0003` — `AgentRunIdempotency`,
   `storage.0076` — choices `object_type=project`, `agent_builder.0005` — контекст
   запуска); `GET {SPINE_BASE_URL}/agent-builder/graphs/` → `200`, `schema_version:
   "agent-builder-v1"`.
2. **Сервисный токен со scopes:** `ApiToken` СОД со scope `agent:read`, `agent:write`,
   `agent:run`, `agent:resume`; значение — только в окружение GIP
   (`SOD_AGENT_BUILDER_TOKEN`). Для инструментов GIP — отдельный сервисный токен
   GIP (`agent-tools:*`) и `SOD_AGENT_BUILDER_PROJECT_MAP` (привязка проекта GIP →
   `project_external_id` в реестре СОД).
3. **GIP backend (+alembic):** выкатить ветку `feat/agent-builder-integration`;
   из `backend/` — `alembic upgrade head` (голова `b1c2d3e4f5a6`, таблица
   `agent_tool_audit`; в этой сессии к БД не применялась); задать `SOD_BASE_URL`,
   `SOD_AGENT_BUILDER_TOKEN`, `SOD_AGENT_BUILDER_SCOPES`,
   `SOD_AGENT_BUILDER_PROJECT_MAP`; флаг `SOD_AGENT_BUILDER_ENABLED=false` на
   первом шаге.
4. **GIP frontend:** `cd frontend; npm ci; npm run build` → выкатить `dist/`;
   страж 7.3 (build→test) подтверждает отсутствие токена/URL СОД в бандле.
5. **Включение флага:** `SOD_AGENT_BUILDER_ENABLED=true` → перезапуск GIP backend;
   при использовании инструментов GIP — `AGENT_BUILDER_GIP_ENABLED=true` и
   `AGENT_BUILDER_GIP_*` в СОД.

**Откат.** Быстрый: `SOD_AGENT_BUILDER_ENABLED=false` → вкладка «Агенты» скрыта
(`meta.enabled=false`), BFF отвечает `503 agent_builder_disabled`, запросов в СОД
нет. Полный: деактивировать сервисный токен СОД (`ApiToken.is_active=false`) →
`401` СОД → `403`/`503` BFF; при необходимости снять `SOD_AGENT_BUILDER_PROJECT_MAP`
и выкатить предыдущие версии GIP/СОД. **Данные в СОД остаются** (графы, версии,
запуски, события, аудит, идемпотентность), откат миграций и удаление данных не
выполняются. При выключенном флаге вкладка/действия недоступны (тесты 6.5,
`workspace.test.tsx`), при включённом сценарий проходит в тестах (Playwright 1 passed,
контрактный сценарий 7.2).

**Smoke после включения флага:** вкладка «Агенты» → список графов → запуск →
опрос `after_seq` → HITL-одобрение → `succeeded`; на стенде — глазами владельца,
в тестах — `frontend/e2e/agent-workspace.spec.ts` и
`backend/tests/test_agent_builder_contract_flow.py`.

**Проверки волны 2.6 (факт, 25.12.2026).** `pytest` по 12 модулям
(`test_agent_builder_port`, `test_agent_builder_client`, `test_agent_builder_settings`,
`test_agent_builder_service`, `test_agent_builder_bff`, `test_agent_builder_k7_contract`,
`test_agent_builder_contract_flow`, `test_agent_builder_secret_guard`,
`test_agent_gateway_routes`, `test_agent_gateway_tools`, `test_route_access_guards`,
`test_permission_gate`) — 277 passed, 2 skipped (skip — env-значения стража не
заданы; с синтетическими env-значениями страж — 5 passed); `npm run build` — OK
(`index-*.js` 2 065.17 kB / gzip 577.07 kB, `index-*.css` 117.01 kB / gzip 19.41 kB);
`npm test` — `node --test` 159 passed + Vitest 54 passed (7 файлов); `npm run
test:e2e` — Playwright 1 passed (chromium); `ruff check` по новым тестам —
`All checks passed!`. СОД: `manage.py check` — 0 issues; `makemigrations --check
--dry-run` — `No changes detected`; `manage.py test
external_api.tests.test_k7_agent_builder_api agent_builder --parallel 4
--verbosity=1` — Ran 915, `OK (skipped=1)`.

**Не проверено / риски.** Живой СОД и LLM, живой браузер на реальном стенде,
реальный CI и прод-выкатка — не выполнялись; миграция `b1c2d3e4f5a6` к БД не
применялась; фактические значения `SOD_AGENT_BUILDER_TOKEN`/`SOD_BASE_URL` в
окружении этой сессии не заданы (проверка значений из env стража выполнена с
синтетической канарейкой); пуш не выполнялся — только после подтверждения
владельца.

## 9. Необязательные находки аудита этапа 2 (26.12.2026, F-1/F-2/F-3/F-6а)

Необязательные находки аудита этапа 2 закрыты отдельными коммитами в
`feat/agent-builder-integration` (ГИП) и `feat/agent-builder-k7` (СОД); `main` не
трогался, change не архивировался.

- **F-1 (MINOR, СОД) — ядро редактора ≤ 800 строк.** `GraphEditor.tsx` 803 → 780
  строк: чистые проекции холста вынесены в новый `src/canvas/flowView.ts`
  (`buildFlowNodes`, `buildFlowEdges`, `issueLevelForNode`, 93 строки), поведение
  не менялось. Пакет пересобран (`lint`/`typecheck`/`test` 266/`build`), tarball
  перепакован: SHA-256 `573288CF44F386874F62A78AF4BE44ECA342A367C672FFEB89950C77AD389A59`,
  67 917 байт — идентичен в `frontend/agent-builder/vendor/` СОД и `frontend/vendor/` ГИП;
  `integrity` обновлён в обоих lock-файлах, `npm ci` ставит новый tarball.
- **F-2 (MINOR, спека) — шаблоны своей компании вне объёма v1.**
  `openspec/changes/gip-agent-builder-integration/specs/agent-builder-external-api/spec.md`
  (Requirement «Чтение графов и шаблонов», сценарий «Список шаблонов»): `GET templates/`
  отдаёт только глобальные встроенные шаблоны; шаблоны своей компании — вне объёма v1
  (отдельное изменение). Синхронно: `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` СОД
  (ред. 1.3, §3, §3.1, журнал). `openspec validate gip-agent-builder-integration` — valid.
- **F-3 (INFO, СОД) — фактический порядок проверок `POST runs/`.** Код не менялся; в
  `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` §5.1 (ред. 1.3) зафиксировано: токен (`401`)
  → scope `agent:run` (`403`) → `Idempotency-Key` (нет/пуст → `422 idempotency_key_required`,
  длиннее 100 → `422 payload_rejected`) → `parse_run_create` (схема тела → `422`) → хеш
  `payload_hash` и поиск ключа (`200` повтор с тем же хешем / `409 idempotency_conflict` с
  другим) → `parse_context` (`422`) → `project_external_id` по реестру (`404`) → версия
  графа (`404`) → валидация графа и создание запуска (`422 invalid_graph` / `201`). Повтор
  с невалидным телом → `422`, а не `409`.
- **F-6а (INFO, ГИП) — гонка `Idempotency-Key` в gateway.** `agent_gateway_tools.py`
  (`create_task`, `update_task`): запись задачи и аудит-запись ключа выполняются внутри
  `session.begin_nested()` (SAVEPOINT); `IntegrityError` частичного UNIQUE
  `uq_agent_tool_audit_idem` → SAVEPOINT откатывается (дубля задачи нет), запись
  перечитывается `find_by_idempotency_key` и возвращается сохранённый replay-ответ
  (`_replay_write`: тот же хеш → ответ победителя + аудит `replayed`, другой хеш → `409`).
  Ручного `commit` нет — сессией управляет зависимость. Тесты
  `test_agent_gateway_tools.py`: `test_create_task_idempotency_race_returns_replay_not_500`,
  `test_create_task_idempotency_race_other_body_409`,
  `test_update_task_idempotency_race_returns_replay_not_500` (эмуляция гонки: запись
  победителя скрыта от проверки проигравшего, вставка ключа → `IntegrityError`).
- **Остаётся в бэклоге (принятые наблюдения, не исправлялись):** F-4 (`sod_core/settings.py`
  850 строк), F-5 (`backend/src/adapters/api/dependencies.py` 1446 строк), F-6б–з.

## 10. Независимость СОД и синхронизация

> Пользовательская инструкция по работе с агентом в ГИП — `AGENT_BUILDER_GUIDE.md`.
> Памятка «Как создать агента: 5 шагов» встроена в рабочее место «Агенты» ГИП
> (`frontend/src/components/agent-builder/AgentBuilderGuide.tsx`, сворачиваемый
> блок на вкладке «Запуски и история»).

**СОД — самостоятельный продукт.** Конструктор агентов СОД полноценно работает
без ГИП: редактор графов, запуск через настройки ИИ компании, история запусков и
HITL-решения доступны в самом СОД. Интеграция К7 ничего в СОД не переключает и
не требует постоянного присутствия ГИП.

**ГИП — необязательный клиент.** Вкладка «Агенты» (`/projects/:projectId/agents`
и `/agents/runs`) — ещё один вход в тот же конструктор: ГИП вызывает только
BFF `/api/agent-builder/*`, а тот — API К7 СОД. Выключенный флаг
`SOD_AGENT_BUILDER_ENABLED`, недоступность ГИП или его backend на СОД не влияют:
данные, запуски и решения HITL в СОД продолжают работать. Откат интеграции в
ГИП (флаг `false` / деактивация токена) лишь скрывает вкладку и отключает BFF —
данные в СОД остаются (см. §8 «Откат»).

**Единое хранилище, без синхронизации.** Графы (с версиями), шаблоны, запуски,
события, спаны и идемпотентность запусков хранятся в СОД — в одном месте.
ГИП не создаёт копий графов/запусков, не ведёт «очередей синхронизации» и не
мержит данные: каждый запрос из ГИП читает и пишет то же хранилище СОД. Поэтому
созданное в СОД сразу видно в ГИП (при включённой интеграции и доступе к
проекту), а созданное в ГИП — в СОД, без шага «передать/дождаться синхронизации».
Рассинхрона по определению нет; возможен лишь конфликт версий при одновременном
редактировании одного графа — он разрешается штатно (409 `version_conflict` →
«Загрузить актуальную версию» / «Сохранить как новую», §6).

**Шаблоны.** Список шаблонов единый: глобальные шаблоны СОД
(`GET .../templates/`) — 3 встроенных `builtin:*` и с волны 2 СОД ещё 24 шаблона
должностей «Агенты института» `institute:<position_code>` с `metadata` (см. §11).
ГИП отдаёт их как есть и совместим с обоими ответами (27 и старые 3); шаблонов
своей компании в v1 нет (см. §9, F-2).

**Инструменты ГИП — только для запусков из ГИП.** Сервисные инструменты ГИП
(`/api/agent-gateway/agent-tools/*`: чтение проекта, задач, RFI; запись задач с
`approval_id` и `Idempotency-Key`) доступны только запускам СОД с
`context.source='gip'` и при наличии привязки проекта
(`SOD_AGENT_BUILDER_PROJECT_MAP` → `project_external_id`). Запуски с
`source='sod'` (в том числе запущенные из самого СОД) инструментов ГИП не
получают; при выключенной интеграции или без привязки проекта они недоступны.

**Что это значит на практике.**

| Ситуация | СОД | ГИП (вкладка «Агенты») |
|---|---|---|
| ГИП недоступен / интеграция выключена | Работает штатно | Вкладка скрыта, BFF → `503 agent_builder_disabled`, запросов в СОД нет |
| Граф создан в СОД | Виден в СОД (все версии) | Виден в ГИП при включённой интеграции |
| Граф создан в ГИП | Сразу виден в СОД | Виден в ГИП |
| Запуск из ГИП (`source='gip'`) | Виден в истории СОД; доступны инструменты ГИП для привязанного проекта | Виден в «Запусках и истории» ГИП |
| Запуск из СОД (`source='sod'`) | Виден в истории СОД | Отдельного копирования нет; инструменты ГИП такому запуску недоступны |
| HITL-решение | Принимается в СОД | Принимается в ГИП (тот же запуск в СОД, `POST .../resume`) |

**Проверки.** Сторона ГИП: Vitest (`tests/agent-builder/project-section-nav.test.tsx`,
`workspace.test.tsx`), Playwright `e2e/agent-workspace.spec.ts`. Сторона СОД:
независимость редактора/запуска/истории/HITL закреплена тестами СОД (см.
`docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` и журнал СОД). Живой совместный стенд
СОД + ГИП в этой сессии не поднимался — не проверено.

## 11. Шаблоны должностей «Агенты института» (волна 2 СОД, 27 шаблонов)

**Источник.** СОД `agent_builder/services/templates.py` (`builtin_templates()`),
реэкспорт `external_api/k7_templates.py` → `GET /api/v1/agent-builder/templates/`.
Ответ — прежний конверт `{schema_version:"agent-builder-v1", templates, count}`;
`count` = 27: 3 файловых `builtin:*` (`human-approval`, `rag-agent`, `support-bot`)
и 24 должности `institute:<position_code>` (по одной на должность с навыками
матрицы v2). У builtin-карточек состав полей не менялся (`id`, `name`,
`description`, `mode`, `builtin`, `graph_json`; `mode` бывает `agent` или
`workflow`). У institute-карточек добавлен ключ `metadata`: `position_code`,
`title`, `origin`, `functions`, `disciplines`, `stages`, `catalog_url`;
`graph_json` — валидный workflow `start → llm → end` (роль-промпт должности,
в узле указана `GigaChat-4-708B-A41`, без инструментов — fail-closed; модель в
узле/политике должности игнорируется — действует модель компании: Cloud.ru
`GigaChat/GigaChat-4-708B-A41` через `openai_compatible`).

**ГИП-сторона.**
- Backend: `AgentBuilderTemplateList.from_payload` (`backend/src/domain/ports/agent_builder_port.py`)
  и `AgentBuilderTemplateListResponse` (`backend/src/application/dto/agent_builder.py`,
  `extra="allow"`, `templates: list[dict[str, Any]]`) сохраняют `metadata`,
  `graph_json` и неизвестные id; `to_dict()` возвращает исходный `raw`, поэтому BFF
  `GET /api/agent-builder/projects/{project_id}/templates` отдаёт ответ СОД без
  изменений. `POST .../graphs` принимает `graph` из институтского шаблона как есть
  (id шаблона в тело не входит; подмены на builtin нет).
- Frontend: `frontend/src/lib/agentTemplates.ts` — `templateOrigin` (`builtin:` →
  `builtin`, `institute:` → `institute`, иное → `other`), `templateSourceLabel`
  («СОД»/«Институт»/«Шаблон»), `templateOptionLabel`, `groupAgentTemplates`
  (порядок групп builtin → institute → other, элементы внутри — в порядке ответа).
  `frontend/src/pages/AgentBuilderPage.tsx` (нет графов) показывает все шаблоны
  группами «Встроенные шаблоны СОД» / «Агенты института (шаблоны должностей)» /
  «Прочие шаблоны», счётчик «Доступно шаблонов: N», бейдж источника и
  `position_code` у институтских; OBSERVER — без кнопок «Создать граф».
  `frontend/src/components/agent-builder/AgentRunLauncher.tsx` — цель запуска
  «Шаблон (Институт): <name>» (value `template:institute:<code>`), запуск создаёт
  граф из `graph_json` и запускает его версию — существующий поток.
- Совместимость: старый ответ (3 `builtin:` без `metadata`, `count: 3`) — одна
  группа builtin, `metadata` не требуется; неизвестные id и лишние ключи не ломают
  разбор и показываются в группе «Прочие шаблоны».

**Фикстура и тесты.** `backend/tests/fixtures/k7/templates.response.json` — снимок
фактического ответа К7 (27 шаблонов, SHA-256 в `manifest.json`); паритет с
СОД-стороной (`agent_builder/contracts/k7/`) на стороне ГИП проверяется по
`manifest.json`, синхронизацию файла в СОД выполняет оркестратор. Тесты:
`test_agent_builder_k7_contract.py` (состав 27 = 3+24, `metadata`/`graph_json`,
DTO на новом/старом/неизвестном списке, клиентский `list_templates`),
`test_agent_builder_port.py`, `test_agent_builder_bff.py` (passthrough 27 и 3);
`frontend/tests/agent-templates.test.ts`, `page.test.tsx` (27 в группах, старые 3,
создание из institute), `workspace.test.tsx` (запуск institute-шаблона),
`e2e/agent-workspace.spec.ts` (+1 сценарий в Chromium: 27 шаблонов, группы/бейджи,
создание графа из `institute:rail-engineer`).
