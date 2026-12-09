# PROGRESS.md — отчёты подсессий

## Шаг 5.2 — «Спайн-клиент, контракты вниз (К1/К2), решения со следом» (09.12.2026)

Ветка: `feat/spine-down` (от `main` 8f3c1a7d2b64). Push не делался.

### Сделано

1. **Спайн-клиент:** `domain/ports/spine_port.py` (транспорт, stdlib),
   `domain/services/spine_call_service.py` (журнал `spine_call_log` на каждую
   попытку + `record_skipped`), `adapters/spine/client.py` (httpx, Bearer из
   `.env`, scopes-префлайт без сети, ретраи `base·2^n` + jitter с лимитом,
   маскирование токена). Новых зависимостей нет — `httpx>=0.28` уже был.
2. **Очередь `spine_outbox`:** 4 статуса, дедуп `call_key`, scoped-supersede
   (режим + решение, включая `in_flight`), `reset_dead`, `registry_updates`;
   `SpineOutboxService.process_due` с backoff; после доставки догоняются
   `ManagementDecision`/`ImplementationPlan`.
3. **К1:** вниз `push_backlog_items(mode="all"|"trace")`; стабильные
   `external_id` (приоритет SOD), два ключа идемпотентности (реестр и вызов),
   повтор без дублей, supersede новой версии, 409 при другом `payload_hash`;
   вверх `pull_k1_base_structures` + `ingest_k1_base_structures` (реестр).
4. **К2:** `push_release_stage_calendar` — рамка/вехи со стабильными
   `spine_external_id` (additive-колонки), кандидат цели — только утверждённый
   ГИПом (`UserRole.GIP` + `approved_at`), неизменная рамка → `SKIPPED`.
5. **Решения со следом:** `ManagementDecision`/`ImplementationPlan`/
   `ImplementationPlanItem`, статусы proposed → approved → sent → implemented →
   verified, валидация «решение без следа вниз не передаётся», частичный
   успех К1/K2, ручные переходы под ГИПом.
6. **Enum Decision:** `decision_type` (decision/presentation/retrospective) +
   additive-колонка `decisions.decision_type`; существующие значения не
   переименовывались.
7. **Миграция `c3d4e5f6a7b8`** (`down_revision=8f3c1a7d2b64`): 4 таблицы,
   5 enum-типов, 3 additive-колонки, частичный `uq_external_id_links_idempotency`.
8. **Закрыты долги 5.1:** `payload_hash` в `_is_same_link`, guard `supersede`
   по `object_id`, `deactivate -> bool`; 2 косметики drift-fix (TASKS.md:335,
   докстринг миграции 8f3c1a7d2b64).
9. **Docs-sync:** DATABASE.md (голова/таблицы/enums), API.md §21d,
   ARCHITECTURE.md §7.7, TASKS.md, CONTEXT.md, `.env.example` (SPINE_*).

### Верификация

- `pytest backend/tests -q` — см. TASKS.md §5 (последовательный прогон,
  `pytest-xdist` нет).
- `ruff check backend/` — **185** (baseline на HEAD — 185; дельта 0).
- Миграция: `upgrade → downgrade -1 → upgrade head` — ОК; `alembic check` —
  «No new upgrade operations detected».

### Открыто

- **PROVISIONAL:** пути/scopes К1/К2 вниз до Ф3-спеки СОД (блокер-долг
  TASKS.md §4); контракт `SPINE_CONTRACTS_K1_K5.md` не менялся.
- Приём К3/К4/К5, UI релиз-этапа и health-панель — шаг 5.3.

## Шаг 4.1 — «Завершение RFI-слоя: домен, сервисы, репозитории» (08.12.2026)

Ветка: `feat/rfi-pipeline-cleanup` (от `main` a3efe59). Push не делался.

### Сделано

1. **Серверная дедупликация предложений** — `backend/src/domain/services/rfi_proposal_service.py`:
   `create` не возвращается, если по той же причине (`rfi_cause_decision_id`) уже есть
   открытый RFI (`rfi_state` не в `closed`/`registered`; `None` = открытый);
   `escalate` не возвращается для уже эскалированного RFI. Без `processed_at`, без миграции.
2. **`RfiRead.description`** — `backend/src/application/dto/rfi.py`; отдаётся в `GET /rfis/{id}`
   и в списке RFI, у старых RFI `null`.
3. **Эскалация §11** — поведение не менялось (соответствует §7: только `rfi_state = escalated`);
   расхождение §7 vs §11 вынесено владельцу в `docs/context/TASKS.md` §4 и `API.md` §14.
4. **N+1 + развязка репозиториев** — новый `backend/src/adapters/db/repositories/task_mapping.py`
   (`to_domain`, `fetch_premise_ids`, `fetch_premise_ids_batch`); `task_repo.py` грузит premise_ids
   батчем (`IN`), `rfi_repository.py` больше не зависит от private-членов `SqlAlchemyTaskRepository`
   (композиция убрана, DI упрощён, списки тоже батчевые).
5. **B027** — `TaskRepository.get_by_pair` объявлен `@abstractmethod`
   (`backend/src/domain/ports/repositories.py`).
6. **Fixture** — `TestGoalPremiseIdsIntegration` без `session.begin()`/COMMIT, изоляция через
   `try/finally: rollback`.
7. **Docs** — `TASKS.md` (журнал, §4, метрики), `API.md` §14. `DATABASE.md` §2.17–2.19:
   дублей нет (проверено), правок не потребовалось.

### Верификация

- `pytest backend/tests/ -q` — **616 passed**, 0 skipped (baseline 604, +12 тестов).
- `ruff check backend/` — **184** (baseline 185; новых замечаний нет, −1 pre-existing).
- `app.openapi()` diff — единственное изменение: `description` в схеме `RfiRead`.
- Серверная дедупликация подтверждена на HTTP-уровне (`test_proposal_disappears_after_approval`,
  `test_escalation_proposal_disappears_after_escalation`) и сквозным тестом с БД
  (`test_rfi_proposal_dedup_end_to_end.py`).

### Открытый вопрос владельцу

`spec_week_4.md` §7 (эндпоинт эскалации: только `rfi_state = escalated`) vs §11 (демо:
«Action «Эскалировать» создан»). Варианты: (а) поправить §11; (б) создавать Action через
`ActionService` по шаблону (`formulation` = «Эскалировать RFI: {title}», `task_id` = RFI,
`state` = plan, `deadline` = `rfi_due_date`) и поправить §7.

Коммит: `ffdec2f fix(rfi): server-side proposal dedup, RfiRead.description, batch premise_ids, B027, fixture isolation`.

## Шаг 4.3 — «gip-mcp-gateway: MCP-шлюз агентов» (09.12.2026)

Ветка: `feat/mcp-gateway` (от `main` f8cd7b3). Push не делался; docker не запускался.

### Сделано

1. **Сервисный токен gateway→backend** — `backend/src/adapters/security/gateway_token.py`:
   `InvalidGatewayTokenError`, `GatewayPrincipal(sub, scopes: frozenset)`,
   `issue_gateway_token(secret, scopes, ttl_days=90, subject="gip-mcp-gateway")` (JWT HS256,
   клеймы `sub`/`scope`/`iat`/`exp`), `verify_gateway_token` (пустой секрет, битая подпись,
   истёкший срок, отсутствие `sub` → доменная ошибка; `scope` нормализуется).
   `Settings.GATEWAY_TOKEN_SECRET` (пусто = сервисная поверхность выключена).
   CLI `backend/scripts/issue_gateway_token.py` (секрет только из env, в приложение не импортируется).
2. **Поверхность `/api/agent-gateway/*`** — `backend/src/adapters/api/routes/agent_gateway.py`
   (+ регистрация в `routes/__init__.py` и `main.py`): 4 эндпоинта строго под своим scope,
   только проксирование в `RfiService` / `RfiAgentService` / `AgentLogService`.
   DI (`dependencies.py`): `get_gateway_principal`, `require_gateway_scope` (403
   `scope required: <scope>`), `get_agent_log_service`/`AgentLogServiceDep`, `SettingsDep`.
3. **`AgentLogService`** — `backend/src/domain/services/agent_log_service.py`, тонкий
   `record(...)` поверх `AgentLogRepository.save` (по решению владельца 09.12.2026);
   `RfiService`/`RfiAgentService` не изменены, `ACTION_NOTIFY` — в gateway-профиле.
4. **Пакет `gip-mcp-gateway/`** — `pyproject.toml` (`mcp==1.30.0`), `settings.py`,
   `backend_client.py` (Bearer сервисного токена, `BackendError(status, detail)`, токен не
   попадает в исключения/логи), `tools.py` (три Tool, UUID-валидация до backend),
   `profiles.py` (`agent_rfi`, `ALLOWED_TOOLS`, `ACTION_NOTIFY`), `logging_json.py`
   (одна JSON-строка на вызов + маскирование token/secret/password/authorization),
   `mcp_server.py` (FastMCP, 3 Tool), `app.py` (`/healthz` без auth, `/mcp*` под
   `GATEWAY_AGENT_TOKEN` через `secrets.compare_digest`, MCP смонтирован в `/`),
   `Dockerfile` (python:3.12-slim, user 10001, без БД-драйверов), `README.md`.
5. **Инфраструктура** — compose-сервис `gateway` (read_only, tmpfs, cap_drop ALL,
   no-new-privileges, user 10001, сеть `agent_net` без host-портов, лимиты 0.5 CPU/256M),
   `backend` в `default` + `agent_net`, `agent_net: internal: true`; `.env.example` — блок
   `GATEWAY_*`; CI — `pip install -e "gip-mcp-gateway"` рядом с `backend[dev]`.
6. **Docs-sync** — `API.md` §21c (4 эндпоинта, 401/403), `DATABASE.md` (изменений нет,
   `AgentLog` переиспользован, `action="notify"`), `ARCHITECTURE.md` §7.6 (факт реализации),
   `TASKS.md` (журнал 09.12.2026, §2/§3/§4, метрики, исключение из «НЕТ UI — НЕТ ФИЧИ»).

### Верификация (после установки `gip-mcp-gateway` + `mcp==1.30.0`)

- `pytest backend/tests -q` — **672 passed, 0 failed** (baseline 639; +15 роутов
  `/api/agent-gateway/*` + 18 gateway-тестов), последовательно (xdist нет).
- `ruff check backend/` — **184** (baseline 184, дельта 0; новые файлы чистые).
  `ruff check gip-mcp-gateway/` — чисто. YAML compose разобран `yaml.safe_load` — ok.
- `assert app.openapi()`: 137 операций / 87 путей (+4/+3 относительно 08.12.2026).
- **Рантайм MCP:** uvicorn `gip_mcp_gateway.app:app` → `initialize` + `list_tools` живым
  MCP-клиентом: ровно 3 Tool (`read_rfi_remarks`, `create_rfi`, `send_notification`);
  `/healthz` 200; `/mcp` без токена и с неверным токеном → 401.
- **Сквозной smoke gateway→backend** (backend на 8001, gateway на 8098, реальная БД):
  `read_rfi_remarks` → просрочка проекта; `send_notification` → запись `AgentLog`
  (`action="notify"`, evidence.message) и 201; невалидный UUID → ошибка Tool без вызова
  backend; токен с `rfi:read` на `POST /agent-log` → 403 `scope required: agentlog:write`
  **без записи в БД** (проверено запросом к `agent_logs`); без токена / битая подпись → 401.
  Smoke-запись из журнала удалена после проверки.

### Не проверено

- Docker-проверки: `docker compose up -d --build gateway`, health в контейнере, egress
  (`agent_net: internal: true`), `uid=10001`, read-only root FS — docker в сессии недоступен;
  конфигурация проверена только разбором YAML. Проверить на машине с docker.

### Открытый вопрос владельцу

`RfiCreate` в проекте не содержит `project_id` (spec_week_4 §4: проект — path-параметр),
а gateway-путь `/rfis` без path-параметра. Чтобы не менять существующий DTO и контракт
RFI-роутов, введён `GatewayRfiCreate(RfiCreate)` + `project_id` в `application/dto/agent.py`
(поля RFI — 1:1 с `RfiCreate`). Альтернатива — расширять сам `RfiCreate`.

