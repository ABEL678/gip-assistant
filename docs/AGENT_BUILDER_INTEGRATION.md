# Интеграция GIP-Assistant ↔ конструктор агентов СОД (К7)

> change `gip-agent-builder-integration`; волна 2.2 (GIP-сторона): задачи
> 3.1–3.7, 4.1–4.2; волна 2.4B: фронтенд GIP — задачи 5.4–5.6 (раздел 6).
> Контракт СОД: `SPINE_CONTRACTS_K7_AGENT_BUILDER.md` (ред. 1.1, репозиторий
> СОД). Адаптер `gip_tools.py` СОД (4.3–4.6) и пакет ядра редактора (5.1–5.3) —
> волна 2.4A; ниже — **точный контракт** и описание GIP-стороны.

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
| POST | `/api/agent-builder/projects/{project_id}/runs` | заголовок `Idempotency-Key` (обяз.), тело `{graph_version}` **или** `{graph, version}` + `input{}` | `201 {schema_version, run}`; повтор ключа у СОД → `200` с тем же `run` (BFF отдаёт статус СОД) |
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
частичный UNIQUE-индекс.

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
SHA-256 `DA3AD7BD401B31F8991912269DD470BC38BA24FD6DB94A4B44A70EB537F1A4CF`).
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
| `createRun` | `POST .../runs` `{graph: "<id>", version, input}` + `Idempotency-Key` (генерируется адаптером) |
| `listRuns` / `getRunEvents` / `getRunTrace` | `GET .../runs?graph=<id>`, `GET .../runs/{run}/events?after_seq=N`, `GET .../runs/{run}/trace` |
| `cancelRun` / `resumeRun` | `POST .../runs/{run}/cancel` `{}` / `POST .../runs/{run}/resume` `{decision, data?, comment?}` |
| `editorUrlForGraph` / `navigate` | `/projects/{projectId}/agents?graph=<id>` / `onNavigate` хоста (React Router) |

Новых BFF-маршрутов не потребовалось (бэкенд не менялся).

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
Без графов показываются встроенные шаблоны СОД: «Создать граф» → `POST .../graphs`
→ переход на `?graph=<id>`. Роли без права записи (`canWrite(user.role)` —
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
