# PROGRESS.md — отчёты подсессий

## Шаг 5.3 — правки по аудиту (09.12.2026)

- Критерий журнала уточнён: pull — одна строка на HTTP-вызов (`to_sod`) +
  одна строка применения (`from_sod`); ingest — одна строка на сообщение
  (не реализуется). Направления проставляются явно.
- Версия/хеш — **на факт** (`schema + hash(факта)`): инкрементальный ответ
  (+1 комплект/протокол) не дублирует неизменные; `accepted` растёт на 1.
- К5: решение и счётчик задач резолвятся по реестру `ExternalIdLink`
  (external_id протокола) и actions всех версий — новая версия протокола
  не теряет Decision/задачи в панели.
- Косметики: нейтральный `detail` для общего `SpineError`; пустой ответ →
  `status="duplicate"`; `count_by_status` отдаёт все ключи с нулями;
  отсутствие К3-снимка → диагностика.
- Проверки: `pytest backend/tests -q` — **810 passed**; `ruff check backend/`
  — 184 (дельта 0); `alembic check` — no new operations; frontend не
  менялся (build не перезапускался).

## Шаг 5.3 — backend «Контракты вверх (К3/К4/К5): pull, модели приёма, API» (09.12.2026)

Ветка: `feat/spine-up`. Push и коммит не выполнялись (коммит — за лидом после
ревью). `frontend/**` и `docs/**` не изменялись. Направление — **PULL**
(решение владельца 09.12.2026): push-ingest, `SpineIngestTokenDep` и
`SPINE_INGEST_TOKEN` не вводились.

### Сделано (backend)

1. **Косметики 5.2 (отдельный первый коммит).** `adapters/spine/client.py`:
   jitter применяется к ограниченной базе, итоговая задержка повторно
   ограничивается `BACKOFF_MAX` (инвариант «никогда > cap»).
   `adapters/api/errors.py`: фиксированный `detail` для всех обработчиков
   спайна/реестра — `str(exc)` в тело не попадает, токен не светится (409
   спайна «конфликт контура спайна», 409 реестра «конфликт реестра внешних
   идентификаторов», 400/403/202 «ошибка контура спайна», 502 «ошибка
   аутентификации в спайне»).
   `domain/services/spine_outbox_service.py`: `claim_due` внутри `try/except`,
   `process_due` не поднимает исключение (ошибка → `result.errors`).
2. **Модели/enum'ы.** Новые enum: `IncrementStatus` (6 значений),
   `PresentationOutcomeStatus` (3), additive `DecisionState.PROPOSED`.
   ORM: `stage_progress`, `presentation_outcomes`, `backlog_item_rfi_links`
   (+ индексы, UNIQUE-ключи идемпотентности, JSONB, `source` enum
   `external_id_source`), доменные сущности и регистрация
   в `models/__init__.py`.
3. **Миграция** `d5f6a7b8c9d0_add_spine_up_models` (ручная,
   `down_revision="c3d4e5f6a7b8"`): `CREATE TYPE` ×2,
   `ALTER TYPE decision_state ADD VALUE IF NOT EXISTS 'proposed'`,
   3 таблицы + индексы; downgrade обратный (значение enum не удаляется —
   докстринг). Существующие таблицы не менялись.
4. **Порты/репозитории.** `StageProgressRepository.add_if_absent`
   (INSERT … ON CONFLICT DO NOTHING по `uq_stage_progress_idempotency`),
   `list_by_stage`, `latest_version`, `exists`; `PresentationOutcomeRepository`
   аналогично; `BacklogItemRfiLinkRepository` (`save`/`get`/`list_by_stage`/
   `get_by_pair`); расширения `ReleaseStageRepository.get_by_spine_external_id`,
   `ExternalIdLinkRepository.list_active_by_objects`,
   `DecisionRepository.get_by_ids`.
5. **Pull К3/К4/К5** (`SpineSyncService.pull_k3|pull_k4|pull_k5`,
   `spine_pull_validation.py`, `value_objects/spine_pull.py`): GET через
   `SpineCallService` (`PULL_PATHS` PROVISIONAL `/projects/{code}/increments/`,
   `/speed/`, `/presentations/`; схемы `k3-sets-v1`/`k4-speed-v1`/
   `k5-presentations-v1`; `payload_version=<schema>.<sha256[:12]>`).
   Двухфазно: проверки (схема, правила версий `PULL_SCHEMAS`, этап/проект,
   валидация фактов, дедупликация) → запись (`add_if_absent`, К5-маппинг) →
   одна строка `SpineCallService.record_inbound` (`from_sod`); HTTP-попытки
   пишет `execute`. Отказ — `rejected` без исключения и без частичной записи;
   ошибка записи не перехватывается (rollback).
   `remark_mapping.py` — чистая функция: `rejected` → core
   `Decision(decision_type=presentation, state=proposed)` + `ExternalIdLink`
   на протокол; `blocking/major` → `Task(TaskStatus.NOT_STARTED)`; `minor` —
   только факт; дедупликация по `remark_actions`; формулировка > 500 симв. —
   объект не создаётся, факт принимается.
6. **Сервисы чтения.** `ReleaseStageViewService.build_overview` (последние
   снимки, привязка элементов по `ExternalIdLink`, агрегация «максимум
   `COALESCE(status_changed_at, received_at)`, при равенстве — худший статус»,
   исход последнего протокола, решения из `remark_actions`,
   `diagnostics` без выдуманных связей), `BacklogItemRfiLinkService`
   (валидация: RFI-задача, один проект, `sla_type`, `impact_days` 0…365,
   идемпотентная пара).
7. **API.** `POST /api/spine/pull/k3|k4|k5` (JWT + роль ГИП, тело
   `{release_stage_id}`; отказ — `JSONResponse(422)` **без** `raise`, чтобы
   журнал закоммитился; `SpineUnavailableError` → 503, без outbox);
   `GET /api/spine/health` (счётчики outbox + последние `spine_call_log`);
   новый роут-модуль `release_stages.py`: `GET /api/release-stages?project_id`,
   `GET /api/release-stages/{id}/overview`,
   `GET /api/management-decisions?release_stage_id`,
   `GET /api/management-decisions/{id}`,
   `POST /api/backlog-items/{item_id}/rfi-links` (ГИП). Регистрация в
   `routes/__init__.py` и `main.py`; DTO — `application/dto/spine_pull.py`,
   `application/dto/release_stage.py`; DI — новые репозитории/сервисы,
   `get_spine_sync_service` расширен.
8. **Seed демо** — `backend/scripts/seed_release_stage_demo.py`
   (идемпотентный: проект `GIP-DEMO-530`, этап со `spine_external_id`,
   3 вехи, 4 элемента с разными `section_code`/`estimate_norm_hours`;
   `logging`, без `print`). Запуск из корня:
   `.venv\Scripts\python.exe -m backend.scripts.seed_release_stage_demo`.

### Верификация

- `pytest backend/tests -q` — **805 passed, 0 failed** (baseline 748;
  +57: 49 новых кейсов §5 плана — pull/чтение/модели/роуты — и 8
  параметризованных проверок трёх косметик 5.2).
- `ruff check backend/` — **184** (baseline 184, дельта 0).
- `alembic upgrade head → downgrade -1 → upgrade head` — ok;
  `alembic check` — «No new upgrade operations detected».
- Seed прогнан дважды: первый — создал, второй — `проект=0, этап=0,
  вехи=0, элементы=0`; в БД 1 этап, 3 вехи, 4 элемента.

### Отступления / проблемы

- `python -m alembic` не работает (у пакета нет `__main__`); использован
  `.venv\Scripts\alembic.exe` из `backend/`.
- PROVISIONAL-пути/схемы К3/К4/К5 зафиксированы в коде и в отчёте
  (`TASKS.md` §4 обновляет лид); `SPINE_CONTRACTS_K1_K5.md` не менялся.
- Политика версий для К5 опирается на `PresentationOutcomeRepository`
  (`latest_version`/`set_remark_actions` добавлены при интеграции лидом):
  откат версии К5 → 422 без частичного применения (тест
  `test_k5_version_downgrade_rejected_without_partial`).
- `docs/context/*` не обновлялись (по указанию: доки обновляет лид).

## Шаг 5.3 — frontend «Контракты вверх (К3/К4/К5): страница релиз-этапа» (09.12.2026)

Ветка: `feat/spine-up`. Push и коммит не выполнялись. Backend шага 5.3 пишет
параллельный агент; `backend/**` не изменялся.

### Сделано (frontend)

1. **API-слой** — `frontend/src/api/releaseStageApi.ts`: типы контракта
   (ReleaseStage, Milestone, BacklogItem(+Overview), StageProgress,
   PresentationOutcome/Remark/Decision, ManagementDecision, RFI-link,
   ReleaseStageOverview, SpineHealth, SpineCallLog, SpinePullResult,
   SpineSyncResult) и вызовы через `apiClient`: `fetchStages`, `fetchOverview`,
   `fetchStageDecisions`, `fetchDecision`, `fetchSpineHealth`, `syncStage`,
   `pullContract` (К3/К4/К5), `approveDecision`, `sendDecision`,
   `updateDecisionStatus`, `createRfiLink`. Хелперы `toNumber`,
   `describeApiError`, `hideUuids` (внутренние UUID не попадают в текст UI).
2. **Словарь** — `frontend/src/api/spineDictionary.ts`: `INCREMENT_STATUS_LABELS`,
   `PRESENTATION_OUTCOME_LABELS`, `MANAGEMENT_DECISION_STATUS_LABELS`,
   `DECISION_TYPE_LABELS`, `DECISION_STATE_LABELS`, `SLA_LABELS`,
   `SEVERITY_LABELS`, `MILESTONE_TYPE_LABELS`, `STAGE_TYPE_LABELS`,
   `RELEASE_STAGE_STATUS_LABELS`, `BACKLOG_ITEM_STATE_LABELS`,
   `SPINE_CONTRACT_LABELS`, `SPINE_CALL_STATUS_LABELS`, порядок статусов,
   `STATUS_TONE` + tone-карты и `dictionaryLabel`.
3. **Хуки** — `useReleaseStage.ts` (`useReleaseStages`,
   `useReleaseStageOverview`, `useSpineHealth`, `useSyncStage`,
   `usePullContract`; инвалидация `["release-stage", stageId]` и
   `["spine-health"]`), `useManagementDecision.ts` (`useStageDecisions`,
   `useApproveDecision`, `useSendDecision`, `useUpdateDecisionStatus`;
   инвалидация overview и `["management-decisions", stageId]`).
4. **Страница** — `pages/ReleaseStagePage.tsx`: карточка этапа (название,
   стадия, статус, плановые даты), кнопки «Синхронизировать (К1/К2)» и
   «Обновить из СОД» (К3/К4/К5), сводка (прогноз приёмки, принято
   нормо-часов x из y, отклонение от плана, счётчики комплектов,
   замечания по severity/исходам), burn-up, вехи, таблица элементов состава
   (статус комплекта, RFI-SLA подсветкой, число замечаний), панели исходов,
   решений и health, пустые состояния, inline `Alert` на ошибках и
   диагностике; 422 pull показывается как отказ с диагностикой.
5. **Компоненты** — `BurnupChart.tsx` (recharts 3.10: стек `Area` по
   `section_code`, X — `received_at`, Y — нормо-часы, `ReferenceLine`
   прогноза; своих расчётов нет), `IncrementStatusBadge.tsx`,
   `ManagementDecisionPanel.tsx` (5 статусов + переходы 5.2),
   `PresentationOutcomesPanel.tsx` (read-only, замечания, связанное
   `Decision` с `DecisionState`), `SpineHealthPanel.tsx` (очередь
   pending/in_flight/sent/dead, последние вызовы, ошибки).
6. **Роутинг/проект** — `App.tsx`: `projects/:id/stages/:stageId`;
   `ProjectPage.tsx`: секция «Релиз-этапы» (`useReleaseStages`, ссылки,
   пустое состояние «Этапов пока нет»).

### Верификация

- `cd frontend && npx tsc -b` — **зелёный** (exit 0).
- `npm run lint` (oxlint) — 0 errors; 25 warnings — все в существующих
  файлах, по новым файлам замечаний нет.
- `npm run build` — **зелёный** (`tsc -b` + `vite build`, 2958 модулей,
  4.5 с). В песочнице DSH первый запуск падал `spawn EPERM`; прогон выполнен
  с разрешением danger-full-access (ограничение среды, не кода).

### Отступления

- Типы overview приведены к фактическому контракту backend
  (`backlog_items`, `presentations`, `presentation_outcome`,
  `rfi_sla_overdue`, `last_calls`) при интеграции лидом.
- Новых npm-зависимостей нет (`recharts@3.10.1` уже установлен).
- Подписи статусов — provisional (решение владельца №8), текстуально
  совпадают с палитрой СОД.
- Формы создания/редактирования не добавлялись (план §4.5).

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
- `ruff check backend/` — **184** (baseline 184; дельта 0).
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

