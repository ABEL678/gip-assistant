# DATABASE.md — схема базы данных

> **Назначение:** описание всех таблиц, полей, связей и индексов.
> **Автогенерация:** в MVP-2 файл обновляется автоматически через
> `sqlacodegen` + GitHub Actions. Пока — вручную.

**Версия:** 2.13
**Изменения 2.13 (23.12.2026, MPI P2 — G-B07, ветка `feat/mpi-gip-p2-org-isolation`):** схема не менялась; `organization_id` (`users`, `projects`) теперь участвует в проверках прав (обязателен и должен совпадать, `NULL` → fail-closed; `ADMIN` — глобальное исключение). Ревизия `e0b7c1d2a3f4` (down `d9e0f1a2b3c4`) — data-backfill: `projects.organization_id` ← `users.organization_id` владельца (`projects.owner_user_id`) только там, где `NULL`; downgrade данные не обнуляет (схема не менялась).
**Изменения 2.12 (21.12.2026, MPI wave 0 — G-B03/G-B04, ветка `fix/mpi-wave0-gip-mcp`):** новые таблицы MCP-безопасности: `mcp_service_subjects`, `mcp_agent_tokens`, `gateway_service_tokens`, `tool_call_logs` (PG-типы `mcp_subject_status`, `tool_call_decision`, `tool_call_status`), ревизия `c8d1e2f3a4b5`. Миграция проверена только offline-SQL; на БД не накатывалась.
**Изменения 2.11 (21.12.2026, MPI wave 0, ветка `fix/mpi-wave0-gip`):** уточнено разделение токенов и стоимости в §2.47: без `usage` отсутствующие токены NULL; при отсутствии тарифа/цены токены остаются записанными, `cost_est=NULL`, `cost_status='unknown'`. Схема БД не менялась.
**Изменения 2.10 (21.12.2026, MPI wave 0 — G-B01/G-B02, ветка `fix/mpi-wave0-gip`):**
новая таблица `llm_call_logs` (G-B02, ревизия `b7c1d2e3f4a5`: поля, PG-типы
`llm_call_status`/`llm_call_cost_status`, индексы, CHECK `latency_ms >= 0`);
`llm_settings.placement` (PG-тип `llm_provider_placement`: `local`/`external`,
nullable, G-B01, ревизия `8f2a4c6d1b90`); `projects.data_security_level` —
`NOT NULL` и `server_default 'green'` сняты, существующие `green` обнулены
(NULL = «не классифицирован» → отказ светофора), `yellow`/`red` сохранены.
Миграции в окружении исполнителя на БД не накатывались (только файлом);
числа сверки 15.12.2026 в шапке после этих ревизий не пересчитывались.
**Изменения 2.9 (15.12.2026):** долг №2 «рассинхрон тип поля ↔ перечисление» —
**Изменения 2.9 (15.12.2026):** долг №2 «рассинхрон тип поля ↔ перечисление» —
четыре колонки переведены с `VARCHAR` на PG enum-типы: `tasks.status` →
`task_status`, `projects.stage` → `stage_type`, `cross_tasks.status` →
`cross_task_status`, `import_logs.status` → `import_status`; ревизия
`848492512dbf`, **head `848492512dbf`**. Правки по вердикту аудита пакета:
шаг 0 миграции (нормализация значений до создания типов, `REWORK` →
`IN_PROGRESS` в `cross_tasks.status`, остальное нераспознанное → `NULL`),
`NOT NULL` снят с четырёх колонок, терпимое чтение статуса у трёх сущностей
(`status=None` + `status_raw`), эта же дата относится к правкам пакета.
Длины и индексы не менялись; downgrade возвращает `VARCHAR` без потери данных.
**Изменения 2.8 (15.12.2026, история):** зеркало К0 — стадия из снимка
применяется, признаки задания разбираются и хранятся:
`projects.object_type_source` (enum `object_type_source`: `sod`/`gip`),
`project_sections.origin` (enum `section_origin`: `preset`/`manual`/`assigned`),
`project_sections.assigned_by_label`/`assigned_at` — ревизия `8d4b2f7c1a90`.
`projects.stage` в том пакете схемой не менялась (`VARCHAR(10)`), перевод на
enum `stage_type` выполнен позже, в 2.9.
**Обновлено:** 15.12.2026 (долг №2: enum-типы четырёх колонок, ревизия `848492512dbf`; ранее — 15.12.2026 (пакет Г11 «задание сверху», правки по аудиту 14.12.2026: значение `K6` в enum `spine_contract` — ревизия `f3c4d5e6a7b8` и **новая таблица** `spine_assignment` (+ PG-типы `assignment_kind`/`assignment_outcome`) — ревизия `7c1d9e3a5b02`; head `7c1d9e3a5b02`; ранее — 15.12.2026 (правки по вердикту аудита пакета `feat/preset-codes-alignment`:
**схема не менялась**; добавлен рецепт лечения базы, у которой в `alembic_version`
осталась удалённая ревизия `c4e6a8b0d2f4` (M1), счётчики таблиц/индексов сверены с
живой БД (i3), описание пресета — построчное зеркало К0-b: 19/11 строк, в
`project_sections` по-прежнему 13/5 верхнего уровня; ранее — 15.12.2026 (чистый
старт по СОД: data-миграция переноса старых кодов `c4e6a8b0d2f4` удалена по решению
владельца от 14.12.2026, голова — `f2c3d4e5f6a7`, база `gip_assistant` пересоздана;
15.12.2026 (пакет К3/Г10: отчёт о покрытии разделов §5.8 — `stage_progress`
`coverage_applied`/`section_scope`/`section_coverage`/`uncovered_sections`/
`out_of_scope_waves` и `spine_call_log.response_body`, миграция `03c835e43eef`;
enum'ов не добавлялось);
вмороженный пресет сида `d0e1f2a3b4c5` приведён к словарю СОД: 13 кодов ПД
вместо 19, `ПОД` нет (входит в `ПОС`); ранее — 15.12.2026 (шаг Г3: ревизия
`c4e6a8b0d2f4` переводила *значения* `project_sections.code` на коды СОД с
журналом `alembic_section_code_map`; ревизия **удалена** 15.12.2026, см. выше;
ранее — 12.12.2026 (дефекты живого прогона: **схема не менялась,
миграции не нужны** — `object_type` у `projects` уже nullable, новые исходы
пишутся в существующие графы `spine_call_log`; ранее — 11.12.2026 (контракт спайна ред. 2.1, шаги Г4/Г5: `projects.object_type` (enum `object_type`), `project_sections.mirror_state` (enum `section_mirror_state`), значение `K0` в enum `spine_contract`; миграции `f0a1b2c3d4e5`, `f1b2c3d4e5f6`, `f2c3d4e5f6a7`; ранее — 10.12.2026 (гейты П-1 «двойная запись владельца» и TOCTOU разделов: **схема не менялась, миграции нет** — инвариант владельца и атомарные `DELETE`/`UPDATE` разделов; ранее — 10.12.2026, пакет «модель ролей», R1.2: `organizations`, `project_members`, `organization_id` у `users`/`projects`, backfill владельцев, миграция `b8c9d0e1f2a3`; 09.12.2026, шаг 5.3: pull К3/К4/К5 — `stage_progress`, `presentation_outcomes`, `backlog_item_rfi_links`, миграция `d5f6a7b8c9d0`; шаг 5.2: спайн-клиент, К1/К2 вниз, очередь `spine_outbox`, решения со следом, миграция `c3d4e5f6a7b8`; шаг 5.1: модели состава работ + реестр `external_id` + журнал спайна, миграция `97e9e6e85214`; fix/type-drift: `project_standards.value` JSON→JSONB, миграция `8f3c1a7d2b64`))

**СУБД:** PostgreSQL 15+
**ORM:** SQLAlchemy 2.0 async
**Текущая миграция:** `03c835e43eef` (head)

> **Если alembic падает с `Can't locate revision identified by 'c4e6a8b0d2f4'`** —
> это копия, поднятая из промежуточного коммита `bfe8737` (ревизия удалена).
> Лечение — `alembic stamp --purge f2c3d4e5f6a7` (обычный `stamp` на такой базе
> сам падает; данные копии не сохраняем по решению владельца 14.12.2026);
> полный рецепт — в разделе «Если в `alembic_version` стоит удалённая ревизия
> `c4e6a8b0d2f4`» ниже.

---

## 1. Обзор

**Всего таблиц:** **55** (53 прикладных + `alembic_version` + `alembic_seed_sections`;
сверено с живой базой `gip_assistant` 15.12.2026: `information_schema.tables`,
`public`). Ранее указанное «51 (50 прикладных)» относилось к dev-БД 10.12.2026 и не
учитывало `project_sections`, `project_member_sections` и `alembic_seed_sections`
(найдено аудитом пакета «пресеты = зеркало СОД», i3).
Пакет «модель ролей» R1.2 добавил 2 таблицы (49 → 51): `organizations`,
`project_members`.
Шаг 5.1 добавил 7 таблиц состава работ и спайна (34 → 41); шаг 5.2 — 4 таблицы
контура вниз (41 → 45); шаг 5.3 — 3 таблицы приёма К3/К4/К5 (45 → 48);
шаг 6.1 — `revoked_tokens` (48 → 49); R1.3 — `project_sections`,
`project_member_sections` (49 → 51); R1.5 — журнал `alembic_seed_sections`
(51 → 52 прикладные).
17.12.2026 — `premises.notified` (колонка, ревизия `b8d2f0a1c3e7`), состав
таблиц и число индексов не изменились. Признак «изменение доказательства
доведено до исполнителя» (DOMAIN.md §4.4.1): `boolean NOT NULL DEFAULT true`,
`upgrade` — `ALTER TABLE premises ADD COLUMN notified BOOLEAN DEFAULT true NOT NULL`,
`downgrade` — `DROP COLUMN notified` (обратимо, доказательства не затрагиваются).
`true` — непокрытых изменений нет; ведёт приложение: правка `data` ставит
`false`, `POST /api/premises/{id}/acknowledge` — `true`.

| Группа | Таблицы |
|--------|---------|
| Проекты и задачи | projects, tasks, cross_tasks, task_status_history |
| Вводные и цели | premises, goals, goal_premises |
| Решения | decisions, decision_goals, decision_premises, **norms, decision_links, decision_norms** |
| Пользователи | users, executors |
| **Организации и членство (R1.2)** | **organizations, project_members** |
| **Состав проекта (R1.3)** | **project_sections, project_member_sections** |
| Импорт | import_logs |
| Универсальные сущности | entity_types, entities |
| LLM | llm_settings, **llm_call_logs** (G-B02, `b7c1d2e3f4a5`) |
| MCP-безопасность | **mcp_service_subjects, mcp_agent_tokens, gateway_service_tokens, tool_call_logs** (G-B03/G-B04, `c8d1e2f3a4b5`) |
| Состав работ и спайн (шаг 5.1) | release_stages, release_stage_results, release_stage_milestones, backlog_items, backlog_item_premises, external_id_links, spine_call_log |
| Спайн вниз и решения со следом (шаг 5.2) | management_decisions, implementation_plans, implementation_plan_items, spine_outbox |
| Контракты вверх К3/К4/К5 (шаг 5.3) | stage_progress, presentation_outcomes, backlog_item_rfi_links |
| Служебные | alembic_version, alembic_seed_sections (журнал строк, созданных сид-ревизией `d0e1f2a3b4c5`; исключён из autogenerate в `env.py`) |

**Всего индексов:** **192** (55 PK + 26 UNIQUE + 111 прочих; сверено с живой базой
15.12.2026 после ревизии `7c1d9e3a5b02`, `pg_indexes`, схема `public`; до неё — 188). Ранее указанное «180 (50 PK + 23 UNIQUE +
107 прочих; dev-БД 10.12.2026)» устарело (i3).
R1.2 (M2): +8 — `organizations_pkey`, `project_members_pkey`,
`uq_project_members_project_user`, `uq_project_members_id_project`,
`uq_project_members_one_gip` (частичный UNIQUE), `ix_project_members_user_id`,
`ix_users_organization_id`, `ix_projects_organization_id`.
Шаг 5.3: +10 индексов (3 PK, 3 UNIQUE-ключа идемпотентности, 7 прочих).
Шаг 5.1: +27 индексов на новых таблицах — 7 PK, 2 UNIQUE (включая **частичный**
`uq_external_id_links_active ... WHERE is_active`), 18 прочих, из них 2 GIN
(`release_stages.section_codes`, `spine_call_log.external_ids`).
6.14a: +1 PK (`llm_settings`) +1 partial unique (`idx_llm_settings_active`).
+4 partial-индекса в tasks (6.12a) + 1 в actions + 1 в documents.
После 6.8a: +3 таблицы (premises, goals, goal_premises) и +1 индекс (idx_goals_verification_status).
После 6.11a: +3 таблицы (decisions, decision_goals, decision_premises) + колонка tasks.decision_id + enum decision_state.

**ГОСТ-документы (MVP-1.5, сессия 5.1):**

| Группа | Таблицы | Этап |
|--------|---------|------|
| Документы (ГОСТ) | document_types, documents, document_versions, document_links | ✅ Сессия 5.1 |
| Шаблоны | entity_type_templates | MVP, нед. 3 |
| XML | xml_schemas, xml_documents | MVP-1.5 |

---

## 2. Таблицы

### 2.1. projects

**Назначение:** проектная разработка (объект).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| name | VARCHAR(500) | NOT NULL | Название |
| code | VARCHAR(50) | NOT NULL | Шифр проекта |
| stage | stage_type | NULL, default='PD' | PG enum `stage_type` (`PP`/`PD`/`RD`) — перечень контракта спайна ред. 2.3, §1.3; `EP` исключён. Долг №2 (12.12.2026): колонка была `VARCHAR(10)`, переведена на enum миграцией `848492512dbf` — значение вне перечня теперь отвергает БД. Неизвестное значение при чтении → `UnknownStageError` → 409, а не 500. В агрегирующем списке (`GET /api/projects`) строка не роняет ответ: приходит с `stage=null` + фактическим кодом в `stage_raw` (правка по аудиту Г12, S-1). `NOT NULL` снят шагом 0 миграции (решение владельца M-3): нераспознанное значение сводится к `NULL`, а не подменяется (Д2) |
| client | VARCHAR(300) | nullable | Заказчик |
| contract_number | VARCHAR(100) | nullable | № договора |
| owner_user_id | UUID | nullable, **deprecated**, FK → users.id ON DELETE RESTRICT | Владелец проекта; вытесняется членством `project_members(role_in_project='gip')` (решение D2), но пока продолжает писаться (П-1) |
| organization_id | UUID | nullable, FK → organizations.id ON DELETE RESTRICT | Организация-заказчик работ (R1.2, D1). **G-B07:** участвует в проверках прав — обязана быть задана и совпадать с организацией пользователя/сервисного субъекта; `NULL` → доступ только у `ADMIN` (fail-closed). Backfill из организации владельца — ревизия `e0b7c1d2a3f4` |
| data_security_level | data_security_level | **nullable, без default** (G-B01, `8f2a4c6d1b90`) | enum green/yellow/red (светофор для LLM). `NULL` — уровень не задан → отказ `unknown_classification` (fail-closed). При накате G-B01 прежние `green` (в т.ч. явно выставленные) обнулены как недоверенный default; `yellow`/`red` сохранены. `downgrade` заполняет все NULL обратно `green` — **данные необратимы**, до наката нужен бэкап `projects(id, data_security_level)` и план переклассификации |
| object_type | object_type | nullable | enum residential/public/industrial/linear — **тип объекта**, зеркало значения СОД (контракт спайна ред. 2.1, §3.1/§3.3, шаг Г4): вторая половина ключа пресета разделов `(стадия, тип объекта)`. Пишет только pull К0-a; `NULL` — СОД тип ещё не сообщал |
| object_type_source | object_type_source | nullable | enum `sod`/`gip` — **кем задано** значение `object_type` (контракт ред. 2.5, §3.1, шаг Г5, миграция `8d4b2f7c1a90`): `sod` — человеком в СОД (норма), `gip` — разовым заданием ГИП (§3.7). Пишет только pull К0-a; `NULL` — признак ещё не приходил. Права менять тип повторно не даёт; ручная правка в СОД снимает признак (`sod`) следующим pull'ом |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:** `projects_pkey` (PK), `ix_projects_owner_user_id`,
`ix_projects_organization_id` (R1.2).

**FK (обратные):** от `tasks`, `cross_tasks`, `entity_types`, `entities`, `import_logs`,
`project_members` (ON DELETE CASCADE — удаление проекта убирает членство).

### 2.2. tasks

**Назначение:** задачи проекта (участвуют в матрице смежников).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| title | VARCHAR(500) | NOT NULL | Название |
| description | TEXT | nullable | Описание |
| status | task_status | NULL, default='NOT_STARTED' | PG enum `task_status`: `NOT_STARTED`/`IN_PROGRESS`/`REVIEW`/`REWORK`/`DONE`/`CANCELLED` (`TaskStatus`). Значение вне перечня отвергают БД и валидация DTO (`422`); дефектная строка читается терпимо (`status=null` + `status_raw`, `409` только на записи — решение M-3, миграция `848492512dbf` шаг 0: нераспознанное → `NULL`, `NOT NULL` снят) |
| assignee_id | UUID | FK → executors.id, nullable | Исполнитель |
| deadline | DATE | nullable | Дедлайн |
| section_code | VARCHAR(50) | nullable | Раздел-источник |
| sort_order | INT | NOT NULL, default=0 | Порядок |
| source | VARCHAR(20) | NOT NULL, default='manual' | Источник |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |
| to_section_code | VARCHAR(50) | nullable | Раздел-получатель |
| decision_id | UUID | FK → decisions.id (SET NULL), nullable | Решение |
| is_rfi | BOOLEAN | NOT NULL, default=false | Флаг RFI (spec_week_4 §2.1) |
| rfi_cause_decision_id | UUID | FK → decisions.id (SET NULL), nullable | Причина RFI: Decision |
| rfi_cause_goal_id | UUID | FK → goals.id (SET NULL), nullable | Причина RFI: Goal |
| rfi_due_date | DATE | nullable | Срок ожидания ответа |
| rfi_state | rfi_state | nullable | Состояние RFI (enum: open/sent/answered/registered/closed/escalated) |

**Внимание:** `decision_id` — добавлена миграцией `8aad8fd713f0`. RFI-колонки — миграция `c0a9ff2f6038` (6.12a).

**Индексы:**

- `tasks_pkey` (PK)
- `idx_tasks_project` (project_id)
- `idx_tasks_status` (status)
- `idx_tasks_deadline` (deadline)
- `idx_tasks_section` (section_code)
- `idx_tasks_to_section` (to_section_code)
- `idx_tasks_decision` (decision_id)
- `idx_tasks_rfi_due_date` (rfi_due_date, partial: `is_rfi = true`)
- `idx_tasks_rfi_cause_decision` (rfi_cause_decision_id, partial: `is_rfi = true`)
- `idx_tasks_rfi_cause_goal` (rfi_cause_goal_id, partial: `is_rfi = true`)
- `idx_tasks_is_rfi` (is_rfi, partial: `is_rfi = true`)

**CHECK:**

- `ck_tasks_rfi_cause`: `(is_rfi = false) OR (rfi_cause_decision_id IS NOT NULL OR rfi_cause_goal_id IS NOT NULL)`
- `ck_tasks_rfi_state`: `(is_rfi = false AND rfi_state IS NULL) OR (is_rfi = true AND rfi_state IS NOT NULL)`

**FK:**

- `tasks_project_id_fkey` → projects.id (CASCADE)
- `tasks_rfi_cause_decision_id_fkey` → decisions.id (SET NULL)
- `tasks_rfi_cause_goal_id_fkey` → goals.id (SET NULL)
- `tasks_assignee_id_fkey` → executors.id

### 2.3. cross_tasks

**Назначение:** ячейки матрицы смежников.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| from_section_code | VARCHAR(50) | NOT NULL | Откуда |
| to_section_code | VARCHAR(50) | NOT NULL | Куда |
| status | cross_task_status | NULL, default='NOT_STARTED' | PG enum `cross_task_status`: `NOT_STARTED`/`IN_PROGRESS`/`WAITING_INFO`/`DONE`/`OVERDUE` (`CrossTaskStatus`). Значение вне перечня отвергают БД и валидация DTO (`422`); дефектная строка читается терпимо (`status=null` + `status_raw`, `409` только на записи — решение M-3). Шаг 0 миграции `848492512dbf` переводит сохранённую метку `REWORK` в `IN_PROGRESS` (B-1: задача на доработке агрегируется как незавершённая), остальные нераспознанные значения — в `NULL` |
| description | TEXT | nullable | Описание |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL | Обновлено |

**Индексы:**

- `cross_tasks_pkey` (PK)
- `uq_cross_task_project_sections` (UNIQUE по project_id, from_section_code, to_section_code)

**FK:** `cross_tasks_project_id_fkey` → projects.id (CASCADE).

### 2.4. task_status_history

**Назначение:** история изменений статусов задач.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| task_id | UUID | FK → tasks.id (CASCADE), NOT NULL | Задача |
| old_status | VARCHAR(20) | nullable | Старый статус |
| new_status | VARCHAR(20) | NOT NULL | Новый статус |
| changed_by | UUID | FK → users.id, nullable | Кто изменил |
| changed_at | TIMESTAMPTZ | NOT NULL, default=now() | Когда |

**Индексы:** `task_status_history_pkey` (PK).

**FK:**

- `task_status_history_task_id_fkey` → tasks.id (CASCADE)
- `task_status_history_changed_by_fkey` → users.id

### 2.5. executors

**Назначение:** исполнители (штат, подрядчики).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| name | VARCHAR(300) | NOT NULL | Имя |
| type | VARCHAR(10) | NOT NULL, default='STAFF' | STAFF / CONTRACTOR |
| position | VARCHAR(200) | nullable | Должность |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |

**Индексы:** `executors_pkey` (PK).

### 2.6. users

**Назначение:** пользователи системы.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| name | VARCHAR(300) | NOT NULL | Имя |
| email | VARCHAR(200) | nullable, частичный UNIQUE | Email (уникален среди не-NULL) |
| organization_id | UUID | nullable, FK → organizations.id ON DELETE RESTRICT | Организация сотрудника (R1.2, D1). **G-B07:** область действия прав — `ORG_HEAD` видит проекты своей организации; для остальных не-администраторов `NULL` → отказ (fail-closed), не «все компании» |
| password_hash | VARCHAR(255) | nullable | Argon2-хеш (NULL — вход по паролю недоступен) |
| telegram_id | BIGINT | UNIQUE, nullable | Telegram ID |
| role | VARCHAR(20) | NOT NULL, default='OBSERVER' | GIP / ORG_HEAD / GROUP_LEAD / ADMIN / OBSERVER |
| is_active | BOOLEAN | NOT NULL, default=true | Активен |
| email_verified_at | TIMESTAMPTZ | nullable | **Момент подтверждения email** (задача 6.1a, миграция `b8d1c6a4e2f7`). NULL — адрес не подтверждён (в т. ч. у всех учёток, созданных до шага). Отдельного булева флага нет: два источника истины разошлись бы после первой ручной правки |
| is_admin | BOOLEAN | NOT NULL, default=false, **deprecated** | Флаг вытеснен ролью `ADMIN` (пакет R1.1); с шага R2.x проверки прав его не читают нигде, а ответы API вычисляют `is_admin` из роли. Колонка остаётся до снятия поля из контракта (вместе с фронтом) |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |

**Ограничения:** `ck_users_role_valid` — `CHECK (role IN ('GIP', 'ORG_HEAD',
'GROUP_LEAD', 'ADMIN', 'OBSERVER'))` (миграция `a7b8c9d0e1f2`).

**Индексы:** `users_pkey` (PK); `uq_users_email` — частичный уникальный
(`UNIQUE (email) WHERE email IS NOT NULL`, миграция `b3f7c1d94a20`, волна 2);
`ix_users_organization_id` (R1.2, миграция `b8c9d0e1f2a3`).
`password_hash` хранит только Argon2-хеш; пароль в БД и логах не хранится.

**FK (обратные):** от `projects.owner_user_id` (RESTRICT), `project_members.user_id`
(CASCADE — удаление пользователя убирает членство), `email_verification_tokens.user_id`
(CASCADE — токены подтверждения живут ровно столько, сколько учётка).

**Подтверждение email (задача 6.1a):** флаг — `users.email_verified_at`,
одноразовые токены — таблица `email_verification_tokens` (§2.44). Правила
входа не меняются: неподтверждённый пользователь входит как раньше, факт
виден в ответах как `email_verified`.

### 2.7. import_logs

**Назначение:** логи импорта Excel.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id, NOT NULL | Проект |
| filename | VARCHAR(500) | nullable | Имя файла |
| rows_imported | INT | NOT NULL, default=0 | Строк импортировано |
| rows_failed | INT | NOT NULL, default=0 | Строк с ошибками |
| status | import_status | NULL, default='SUCCESS' | PG enum `import_status`: `SUCCESS` / `PARTIAL` / `FAILED` (`ImportStatus`). Значение считает сервис импорта (клиент его не присылает), поэтому граница — маппинг: дефектная строка читается терпимо (`status=null` + `status_raw`), `409` `unknown_enum_value` — только на записи (решение M-3; шаг 0 миграции `848492512dbf` сводит нераспознанное к `NULL`) |
| column_mapping | JSONB | nullable | Маппинг колонок |
| error_details | JSONB | nullable | Детали ошибок |
| imported_at | TIMESTAMPTZ | NOT NULL, default=now() | Когда |

**Индексы:**

- `import_logs_pkey` (PK)
- `idx_import_logs_project` (project_id)

**FK:** `import_logs_project_id_fkey` → projects.id.

**Особенность:** нет `created_at`/`updated_at` — вместо них `imported_at`.

### 2.8. entity_types

**Назначение:** типы универсальных сущностей (ИД, Запросы, Тома).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| name | VARCHAR(200) | NOT NULL | Название |
| icon | VARCHAR(50) | NOT NULL, default='📄' | Иконка |
| color | VARCHAR(20) | NOT NULL, default='gray' | Цвет |
| description | TEXT | nullable | Описание |
| schema | JSONB | NOT NULL, default='{}' | Схема полей |
| is_system | BOOLEAN | NOT NULL, default=false | Системный? |
| sort_order | INT | NOT NULL, default=0 | Порядок |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL | Обновлено |
| xml_schema_code | VARCHAR(50) | nullable | Код схемы Минстроя (PZ/TZ) |

**Внимание:** `xml_schema_code` — **последняя колонка** (добавлена миграцией `d357e719c8bf`).

**Индексы:**

- `entity_types_pkey` (PK)
- `idx_entity_types_project` (project_id)

**FK:** `entity_types_project_id_fkey` → projects.id (CASCADE).

### 2.9. entities

**Назначение:** экземпляры универсальных сущностей.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| entity_type_id | UUID | FK → entity_types.id (CASCADE), NOT NULL | Тип |
| data | JSONB | NOT NULL, default='{}' | Данные |
| sort_order | INT | NOT NULL, default=0 | Порядок |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL | Обновлено |

**Индексы:**

- `entities_pkey` (PK)
- `idx_entities_project` (project_id)
- `idx_entities_type` (entity_type_id)
- `idx_entities_data_gin` (GIN по data) — **для поиска по JSONB**

**FK:**

- `entities_project_id_fkey` → projects.id (CASCADE)
- `entities_entity_type_id_fkey` → entity_types.id (CASCADE)

### 2.10. premises

**Назначение:** вводные проекта (договор, ТЗ, требования, ИД, нормы, НПА, бюрократия, внутренние).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| category | ENUM(premise_category) | NOT NULL | Категория |
| name | VARCHAR(500) | NOT NULL | Название |
| source | VARCHAR(500) | nullable | Откуда пришла |
| date | DATE | nullable | Вступила в силу |
| actual | BOOLEAN | NOT NULL, default=true | Актуальна |
| mandatory | BOOLEAN | NOT NULL, default=true | Обязательна |
| link | VARCHAR(1000) | nullable | Ссылка на источник |
| valid_until | DATE | nullable | Срок действия |
| data | JSONB | NOT NULL, default='{}' | Типизированные поля |
| schema | JSONB | NOT NULL, default='{}' | Схема полей |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:**

- `premises_pkey` (PK)
- `idx_premises_project` (project_id)
- `idx_premises_category` (category)
- `idx_premises_actual` (actual)

**Файл-исходник (08.12.2026):** при загрузке через
`POST /api/projects/{id}/premises/upload` байты пишутся в `StoragePort`
(Спека 8.0 §0.3 п.10), в `data` хранится ключ объекта: `storage_key`, `file_name`,
`file_size`, `mime_type`. Легаси-строки хранят абсолютный путь в `data.file_path`;
роут скачивания читает `storage_key`, а при его отсутствии — `file_path`
(совместимость до разового переноса).

**FK:** `premises_project_id_fkey` → projects.id (CASCADE).

**Формат `data`:** каждое значение — `{"value": ..., "owner": ..., "source": ...}`;
в домене это `PremiseDataField` (`domain/value_objects/premise_data.py`) — с волны 1 Гигиены
`@dataclass(frozen=True, slots=True)` без зависимости от Pydantic (M1).

### 2.11. goals

**Назначение:** цели управления проектом (выводятся из вводных).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| formulation | VARCHAR(1000) | NOT NULL | Формулировка |
| deadline | DATE | nullable | Срок |
| responsible_id | UUID | FK → users.id (SET NULL), nullable | Ответственный |
| priority | INT | nullable | Приоритет (1–5) |
| state | ENUM(goal_state) | NOT NULL, default='plan' | Состояние |
| verification_status | ENUM(verification_status) | NOT NULL, default='requires_check' | Статус проверки |
| created_by | UUID | FK → users.id (SET NULL), nullable | Кто создал |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:**

- `goals_pkey` (PK)
- `idx_goals_project` (project_id)
- `idx_goals_state` (state)
- `idx_goals_deadline` (deadline)
- `idx_goals_verification_status` (verification_status)

**FK:** projects (CASCADE), users (SET NULL).

### 2.12. goal_premises

**Назначение:** связь Goal ↔ Premise (M:N).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| goal_id | UUID | PK, FK → goals.id (CASCADE) | Цель |
| premise_id | UUID | PK, FK → premises.id (CASCADE) | Вводная |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `goal_premises_pkey` (PK, composite: goal_id, premise_id).

**FK:**

- `goal_premises_goal_id_fkey` → goals.id (CASCADE)
- `goal_premises_premise_id_fkey` → premises.id (CASCADE)

### 2.13. decisions

**Назначение:** решения управления проектом.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| formulation | VARCHAR(500) | NOT NULL | Формулировка |
| rationale | TEXT | nullable | Обоснование |
| context | TEXT | nullable | Контекст |
| deadline | DATE | nullable | Срок |
| state | ENUM(decision_state) | NOT NULL, default='plan' | Состояние |
| created_by | UUID | FK → users.id (SET NULL), nullable | Кто создал |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:**

- `decisions_pkey` (PK)
- `idx_decisions_project` (project_id)
- `idx_decisions_state` (state)
- `idx_decisions_deadline` (deadline)

**FK:** projects (CASCADE), users (SET NULL).

### 2.14. decision_goals

**Назначение:** связь Decision ↔ Goal (M:N).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| decision_id | UUID | PK, FK → decisions.id (CASCADE) | Решение |
| goal_id | UUID | PK, FK → goals.id (CASCADE) | Цель |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `decision_goals_pkey` (PK, composite), `idx_decision_goals_decision`, `idx_decision_goals_goal`.

### 2.15. decision_premises

**Назначение:** связь Decision ↔ Premise (M:N).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| decision_id | UUID | PK, FK → decisions.id (CASCADE) | Решение |
| premise_id | UUID | PK, FK → premises.id (CASCADE) | Вводная |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `decision_premises_pkey` (PK, composite), `idx_decision_premises_decision`, `idx_decision_premises_premise`.

### 2.16. norms

**Назначение:** нормативные документы проекта (ГОСТ, СНиП, НПА, XML-схема).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| code | VARCHAR(100) | NOT NULL | Обозначение |
| title | VARCHAR(500) | NOT NULL | Название |
| norm_type | ENUM(norm_type) | NOT NULL | Тип (gost/snip/npa/xml_schema/other) |
| issued_at | DATE | nullable | Дата введения |
| source_url | VARCHAR(1000) | nullable | Источник |
| document_id | UUID | FK → documents.id (SET NULL), nullable | Документ |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Ограничения:** UniqueConstraint(project_id, code) — uq_norms_project_code.

**Индексы:** `norms_pkey` (PK), `idx_norms_project` (project_id), `idx_norms_type` (norm_type).

**FK:** projects (CASCADE), documents (SET NULL).

### 2.17. decision_links

**Назначение:** связь между решениями проекта (M:N с типом).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| from_decision_id | UUID | FK → decisions.id (CASCADE), NOT NULL | Исходное решение |
| to_decision_id | UUID | FK → decisions.id (CASCADE), NOT NULL | Целевое решение |
| link_type | ENUM(decision_link_type) | NOT NULL | sequential/parallel/nested |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Ограничения:**
- UniqueConstraint(from_decision_id, to_decision_id, link_type) — uq_decision_links_triple.
- CheckConstraint(from_decision_id != to_decision_id) — ck_decision_links_no_self.

**Индексы:** `decision_links_pkey` (PK), `idx_decision_links_from` (from_decision_id), `idx_decision_links_to` (to_decision_id).

**FK:** projects (CASCADE), decisions (CASCADE, обе стороны).

### 2.18. decision_norms

**Назначение:** связь Decision ↔ Norm (M:N).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| decision_id | UUID | PK, FK → decisions.id (CASCADE) | Решение |
| norm_id | UUID | PK, FK → norms.id (CASCADE) | Норма |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `decision_norms_pkey` (PK, composite), `idx_decision_norms_decision`, `idx_decision_norms_norm`.

**FK:** decisions (CASCADE), norms (CASCADE).

### 2.19. document_types

**Назначение:** справочник типов ГОСТ-документов.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| code | VARCHAR(50) | NOT NULL, UNIQUE | Код типа (drawing, scheme, ...) |
| name | VARCHAR(200) | NOT NULL | Название |
| description | TEXT | nullable | Описание |
| gost_code | VARCHAR(50) | nullable | Код по ГОСТ (ПЗ, ТЗ, УЛ) |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `document_types_pkey` (PK), `uq_document_types_code` (UNIQUE).

### 2.20. documents

**Назначение:** карточка ГОСТ-документа (ГОСТ Р 21.101-2026).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| guid | UUID | NOT NULL, UNIQUE | GUID документа (ГОСТ Р 21.101-2026, 4.1.2.2) |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| entity_id | UUID | FK → entities.id (SET NULL), nullable | Сущность |
| task_id | UUID | FK → tasks.id (SET NULL), nullable | Задача |
| cipher | VARCHAR(500) | NOT NULL | Обозначение (АБЗ-XXX-XX ЭД) |
| base_designation | VARCHAR(200) | nullable | Базовое обозначение |
| section_code | VARCHAR(50) | nullable | Код раздела |
| document_kind | VARCHAR(10) | NOT NULL, default='ПД' | ПД / РД |
| mark | VARCHAR(50) | nullable | Марка |
| doc_part_type | VARCHAR(10) | nullable | ТЧ / ГЧ |
| document_name | VARCHAR(500) | NOT NULL | Наименование |
| document_type_id | UUID | FK → document_types.id, NOT NULL | Тип |
| current_version_id | UUID | nullable, НЕ FK | Текущая версия |
| version_parent_id | UUID | FK → documents.id, nullable | Родитель |
| replaces_id | UUID | FK → documents.id, nullable | Заменяемый |
| replaced_by_id | UUID | FK → documents.id, nullable | Заменяющий |
| lifecycle_status | VARCHAR(20) | NOT NULL, default='DRAFT' | Статус |
| signed_by | UUID | FK → users.id, nullable | Кто подписал |
| signed_at | TIMESTAMPTZ | nullable | Когда подписал |
| signature_hash | VARCHAR(255) | nullable | Хеш ЭП |
| signature_status | VARCHAR(50) | nullable | Статус ЭП |
| created_by | UUID | FK → users.id, nullable | Кто создал |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:** `documents_pkey` (PK), `uq_documents_guid` (UNIQUE), `idx_documents_project`, `idx_documents_entity`, `idx_documents_task`, `idx_documents_type`, `idx_documents_status`.

**FK:** projects, entities (SET NULL), tasks (SET NULL), document_types, documents (само-рекурсия), users.

### 2.21. document_versions

**Назначение:** версия файла ГОСТ-документа.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| document_id | UUID | FK → documents.id (CASCADE), NOT NULL | Документ |
| version | VARCHAR(20) | NOT NULL | Номер версии (v1.0, v1.1) |
| change_number | INT | nullable | Номер изменения |
| s3_key | VARCHAR(1000) | NOT NULL | Ключ объекта в хранилище (local/S3) |
| file_name | VARCHAR(500) | NOT NULL | Имя файла |
| hash_sha256 | VARCHAR(64) | NOT NULL | Хеш SHA-256 |
| format_original | VARCHAR(20) | NOT NULL | Формат (dwg, docx, pdf) |
| format_archive | VARCHAR(20) | nullable | Архивный формат |
| size_bytes | BIGINT | NOT NULL | Размер в байтах |
| is_current | BOOLEAN | NOT NULL, default=False | Текущая версия |
| uploaded_by | UUID | FK → users.id, nullable | Загрузил |
| uploaded_at | TIMESTAMPTZ | NOT NULL, default=now() | Загружено |

**Ограничения:** UniqueConstraint(document_id, version).

**Индексы:** `document_versions_pkey` (PK), `idx_document_versions_document`, `idx_document_versions_current` (partial: WHERE is_current = TRUE).

### 2.22. document_links

**Назначение:** связь между ГОСТ-документами.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| source_document_id | UUID | FK → documents.id (CASCADE), NOT NULL | Источник |
| target_document_id | UUID | FK → documents.id (CASCADE), NOT NULL | Цель |
| link_type | VARCHAR(30) | NOT NULL, default='reference' | Тип связи |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Ограничения:** UniqueConstraint(source_document_id, target_document_id, link_type).

**Индексы:** `document_links_pkey` (PK), `idx_document_links_source`, `idx_document_links_target`.

### 2.23. llm_settings

**Назначение:** настройки LLM-провайдера (активный провайдер, модель, шифрованный ключ).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| provider | llm_provider | да | PG enum: `qwen` / `openai_compatible` |
| model_name | str(100) | да | |
| base_url | str(500) | нет | |
| api_key_encrypted | BYTEA | нет | Fernet-ciphertext |
| api_key_last4 | str(4) | нет | для UI (не секрет) |
| params | JSONB | да | server_default `'{}'::jsonb` |
| is_active | bool | да | не более одной активной строки |
| placement | llm_provider_placement | нет | G-B01 (`8f2a4c6d1b90`): PG enum `local` / `external` — явное размещение endpoint. `NULL` — не задано: светофор выводит локальность из фактического `base_url` (петлевой хост или `LLM_LOCAL_ALLOWED_HOSTS` → local, иначе external). Заявленное размещение, расходящееся с фактическим, → отказ `placement_mismatch`; неизвестное значение → `unknown_placement` |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` (updated_at + onupdate) |

**CHECK:**

- `ck_llm_settings_key_pair`: `(api_key_encrypted IS NULL) = (api_key_last4 IS NULL)`.

**Индексы:**

- `llm_settings_pkey` (PK);
- `idx_llm_settings_active` — UNIQUE partial `WHERE is_active = true`.

### 2.24. alembic_version

**Назначение:** служебная таблица Alembic.

| Поле | Тип | Ограничения |
|------|-----|-------------|
| version_num | VARCHAR(32) | PK |

**Текущая версия:** `d5f6a7b8c9d0` (шаг 5.3: контракты вверх, 09.12.2026).

### 2.25. agent_logs

**Назначение:** журнал действий агентов (6.12e; RULES.md §12.5.5, DOMAIN.md §9.2):
кто (агент/пользователь), что, где, с каким результатом и на основе каких данных.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK, `uuid4` в приложении |
| agent_name | str(100) | да | `rfi_agent` (имя агента) |
| actor_user_id | UUID | нет | FK → `users.id` (SET NULL); пользователь, запустивший агента вручную |
| project_id | UUID | нет | FK → `projects.id` (CASCADE); проект-периметр агента |
| action | str(100) | да | `run` / `list_overdue` / `escalate_rfi` / `manual_escalation` (ручная эскалация ГИП/ADMIN, `agent_name="manual"`) / `notify` (gateway, шаг 4.3) |
| entity_type | str(50) | нет | `project` / `rfi` |
| entity_id | UUID | нет | объект действия (без FK — полиморфная ссылка) |
| result | str(20) | да | `success` / `partial` / `failed` / `skipped`; server_default `success` |
| error | str(2000) | нет | текст доменной ошибки |
| evidence | JSONB | нет | на основе каких данных (срок, предыдущее состояние, счётчики) |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:**

- `agent_logs_pkey` (PK);
- `idx_agent_logs_project_created` — (`project_id`, `created_at`) для журнала проекта;
- `idx_agent_logs_entity` — (`entity_type`, `entity_id`) для истории объекта;
- `idx_agent_logs_agent` — (`agent_name`).

**Миграция:** `4a2e7c9f1b63` (08.12.2026).

**Шаг 4.3 (`gip-mcp-gateway`, 09.12.2026): изменений в БД нет.** Новых таблиц,
колонок, индексов и миграций не добавлено: gateway не подключается к PostgreSQL
(образ без драйверов БД), а tool `send_notification` пишет в существующую
`agent_logs` (`action="notify"`) через уже существующий `AgentLogRepository.save`
(новый тонкий `AgentLogService.record` — доменный сервис, без схемы БД).

### 2.26. release_stages

**Назначение:** релиз-этап договора — владелец календаря (К2), покрытие разделов
ПП № 87 (шаг 5.1, пакет 7.1).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK, `uuid4` в приложении |
| project_id | UUID | да | FK → `projects.id` (CASCADE), периметр |
| name | str(300) | да | название этапа договора |
| stage | VARCHAR(10) | да | стадия `PP`/`PD`/`RD` — строкой с именем члена `StageType`; отдельный PG-тип здесь не вводится (в отличие от `projects.stage`, переведённой на enum `stage_type` долгом №2). Стадия `EP` исключена (контракт ред. 2.3, §1.3); неизвестная строка читается отказом `UnknownStageError` → 409, не 500 и не подменой на `PD` (решение владельца Д2) |
| status | release_stage_status | да | PG enum: `plan`/`in_progress`/`accepted`/`closed`/`cancelled`; server_default `plan` |
| planned_start_date, planned_end_date | DATE | нет | плановая рамка (К2) |
| actual_start_date, actual_end_date | DATE | нет | факт |
| section_codes | JSONB (`list[str]`) | да | разделы ПП № 87; server_default `'[]'::jsonb` |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:**

- `release_stages_pkey` (PK);
- `idx_release_stages_project` — (`project_id`);
- `idx_release_stages_status` — (`status`);
- `idx_release_stages_stage` — (`stage`);
- `idx_release_stages_sections` — GIN (`section_codes`) для «этапы, покрывающие раздел X».

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.27. release_stage_results

**Назначение:** M:N `ReleaseStage` ↔ `Result` — какие результаты реализует этап
(этап — владелец календаря, направление задаёт `Result`, К2).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| release_stage_id | UUID | да | PK (составной), FK → `release_stages.id` (CASCADE) |
| result_id | UUID | да | PK (составной), FK → `results.id` (CASCADE) |
| created_at | TIMESTAMPTZ | да | server_default `now()` |

**Индексы:** `release_stage_results_pkey` (PK), `idx_release_stage_results_result`
(`result_id`) — обратный запрос «этапы результата».

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.28. release_stage_milestones

**Назначение:** веха релиз-этапа — приёмка или экспертиза (шаг 5.1).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| release_stage_id | UUID | да | FK → `release_stages.id` (CASCADE), N:1 |
| formulation | str(500) | да | формулировка вехи |
| milestone_type | milestone_type | да | PG enum: `acceptance` / `expertise` |
| planned_date | DATE | нет | плановая дата |
| actual_date | DATE | нет | факт; NULL — веха не наступила |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:** `release_stage_milestones_pkey` (PK),
`idx_release_stage_milestones_stage` (`release_stage_id`),
`idx_release_stage_milestones_planned` (`planned_date`).

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.29. backlog_items

**Назначение:** элемент состава работ — след решения вниз (шаг 5.1, пакет 7.1).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| project_id | UUID | да | FK → `projects.id` (CASCADE), периметр |
| release_stage_id | UUID | да | FK → `release_stages.id` (CASCADE), N:1 |
| formulation | str(1000) | да | формулировка элемента |
| estimate_norm_hours | NUMERIC(10,2) | да | оценка в нормо-часах |
| priority | SMALLINT | да | приоритет 1–5 |
| order_index | INTEGER | да | порядок в составе (default 0) |
| state | backlog_item_state | да | PG enum: `draft`/`ready`/`in_progress`/`done`/`cancelled`; server_default `draft` |
| section_code | str(20) | да | раздел ПП № 87 |
| source_decision_id | UUID | нет | FK → `decisions.id` (SET NULL) — решение-источник |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:** `backlog_items_pkey` (PK), `idx_backlog_items_stage`,
`idx_backlog_items_project`, `idx_backlog_items_state`,
`idx_backlog_items_stage_order` (`release_stage_id`, `order_index`),
`idx_backlog_items_section` (`section_code`).

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.30. backlog_item_premises

**Назначение:** M:N `BacklogItem` ↔ `Premise` — «вводная → элемент» (шаг 5.1).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| backlog_item_id | UUID | да | PK (составной), FK → `backlog_items.id` (CASCADE) |
| premise_id | UUID | да | PK (составной), FK → `premises.id` (CASCADE) |
| created_at | TIMESTAMPTZ | да | server_default `now()` |

**Индексы:** `backlog_item_premises_pkey` (PK),
`idx_backlog_item_premises_premise` (`premise_id`) — «какие элементы созданы из вводной».

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.31. external_id_links

**Назначение:** реестр соответствия внутренних объектов и идентификаторов обмена
с СОД (полиморфный, шаг 5.1). Полиморфизм: `object_type` + `object_id` **без FK**
(целостность — сервисом). `object_id` — внутренний UUID, **не сериализуется**
как идентификатор обмена (К1–К5, §4 плана).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| object_type | external_id_object_type | да | PG enum: `backlog_item`/`task`/`increment`/`deliverable`/`decision`/`rfi` |
| object_id | UUID | да | внутренний UUID объекта, без FK |
| source | external_id_source | да | PG enum: `sod` / `assistant` |
| external_id | str(200) | да | идентификатор обмена (никогда не внутренний UUID) |
| payload_version | str(50) | да | версия схемы payload (К1/K2/…) |
| idempotency_key | str(200) | да | `external_id + payload_version` |
| is_active | bool | да | default `true`; superseded-ссылки — история |
| payload_hash | str(64) | нет | sha256 тела payload |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:**

- `external_id_links_pkey` (PK);
- `uq_external_id_links_active` — **частичный** UNIQUE (`source`, `external_id`)
  `WHERE is_active` (история версий не конфликтует);
- `uq_external_id_links_idempotency` — UNIQUE (`source`, `idempotency_key`);
- `idx_external_id_links_object` — (`object_type`, `object_id`);
- `idx_external_id_links_external` — (`external_id`).

**Миграция:** `97e9e6e85214` (09.12.2026).

### 2.32. spine_call_log

**Назначение:** каркас журнала вызовов спайна (К0–К5, шаг 5.1). `external_ids` —
только идентификаторы обмена, внутренние UUID не пишутся.

**Инвариант строк (уточнён 12.12.2026 по живому прогону):** на логический
вызов pull пишется строка `to_sod` на каждую HTTP-попытку **и ровно одна**
строка применения `from_sod` — при любом исходе: успех, отказ (схема/разбор/
чужой проект/404) и ошибка (недоступность СОД). В отказе причина лежит в
`error`, код ответа — в `http_status`; для успешного применения с замечаниями
(например, пустой `object_type` в К0-a) замечание также пишется в `error`,
потому что это единственная текстовая графа строки `from_sod`. Иначе число
отправок и число применений в журнале расходится и по нему нельзя понять,
чем кончился вызов.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| contract | spine_contract | да | PG enum: `K0`…`K6` (с 15.12.2026, пакет Г11: `K6` — задание сверху, ревизия `f3c4d5e6a7b8`) |
| direction | spine_direction | да | PG enum: `to_sod` / `from_sod` |
| external_ids | JSONB (`list[str]`) | да | набор external_id вызова; server_default `'[]'::jsonb` |
| status | spine_call_status | да | PG enum: `ok`/`failed`/`timeout`/`skipped` |
| duration_ms | INTEGER | нет | длительность вызова |
| error | TEXT | нет | текст ошибки (без токенов) |
| response_body | JSONB | нет | ответ СОД как есть — только у отказа, который разбирает человек (например, расхождение `uncovered_sections` с `has_gap=true`, §5.8.1 п. 4). В остальных исходах `NULL`: тело ради экономии журнала не хранится (15.12.2026, пакет К3/Г10) |
| payload_version | str(50) | нет | версия схемы payload |
| http_status | SMALLINT | нет | код ответа СОД |
| request_id | str(64) | нет | корреляция с логами |
| created_at, updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:** `spine_call_log_pkey` (PK), `idx_spine_call_log_external_ids` — GIN
(`external_ids`), `idx_spine_call_log_contract` (`contract`, `created_at`),
`idx_spine_call_log_status` (`status`).

**Миграция:** `97e9e6e85214` (09.12.2026); колонка `response_body` —
`03c835e43eef` (15.12.2026, пакет К3/Г10).

---

## 2.33–2.36. Контур вниз (шаг 5.2, миграция `c3d4e5f6a7b8`)

### 2.33. management_decisions

**Назначение:** управленческое решение со следом. Статусы
`proposed/approved/sent/implemented/verified`; основание
`bi_slice/rule/llm_proposal`.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| project_id | UUID | да | FK → projects (CASCADE) |
| release_stage_id | UUID | да | FK → release_stages (CASCADE) |
| formulation | str(1000) | да | формулировка |
| rationale | TEXT | нет | обоснование |
| basis | management_decision_basis | да | основание |
| basis_ref | str(300) | нет | ссылка на BI-срез/правило/LLM |
| status | management_decision_status | да | default `proposed` |
| created_by / approved_by | UUID | нет | FK → users (SET NULL) |
| approved_at / sent_at / implemented_at / verified_at | TIMESTAMPTZ | нет | метки переходов |
| created_at / updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:** `idx_management_decisions_project`, `_stage`, `_status`.

### 2.34. implementation_plans

**Назначение:** версия реализационного следа решения (1:N).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| management_decision_id | UUID | да | FK → management_decisions (CASCADE) |
| version | INT | да | default 1; UNIQUE (decision, version) |
| status | implementation_plan_status | да | default `draft` |
| payload_version | str(50) | да | схема К1 |
| sent_at | TIMESTAMPTZ | нет | когда передан |
| last_error | TEXT | нет | без токенов |

### 2.35. implementation_plan_items

**Назначение:** строка следа: элемент состава + план-период + человеко-часы +
DoD-критерии.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| implementation_plan_id | UUID | да | FK → implementation_plans (CASCADE) |
| backlog_item_id | UUID | да | FK → backlog_items (CASCADE); UNIQUE (план, элемент) |
| plan_start_date / plan_end_date | DATE | да | план-период |
| man_hours | NUMERIC(10,2) | да | человеко-часы |
| priority | SMALLINT | нет | переопределение приоритета |
| dod_criteria | JSONB | да | список DoD; default `[]` |
| order_index | INT | да | default 0 |

### 2.36. spine_outbox

**Назначение:** очередь недоставленного. Отказ СОД не блокирует Ассистента.
`payload`/`external_ids`/`registry_updates` — без байтов и внутренних UUID.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| contract / direction | spine_contract / spine_direction | да | K1/K2, `to_sod` |
| method / path | str(10) / str(500) | да | подготовленный запрос |
| payload | JSONB | да | тело вызова |
| payload_version | str(50) | да | `<schema>.<hash12>` |
| call_key | str(200) | да | UNIQUE; ключ вызова |
| mode | str(10) | да | `all`/`trace` (область supersede) |
| external_ids | JSONB | да | набор обмена; default `[]` |
| management_decision_id / implementation_plan_id | UUID | нет | FK SET NULL — догонка статусов |
| registry_updates | JSONB | нет | per-item обновление реестра после K1 |
| status | spine_outbox_status | да | `pending/in_flight/sent/dead`; default `pending` |
| attempts / max_attempts | SMALLINT/INT | да | 0 / 5 |
| next_attempt_at | TIMESTAMPTZ | нет | NULL — можно сразу |
| last_error / last_http_status | TEXT / SMALLINT | нет | без токенов |
| sent_at | TIMESTAMPTZ | нет | |

**Индексы:** `uq_spine_outbox_call_key` (UNIQUE), `idx_spine_outbox_due`
(`status`, `next_attempt_at`), `idx_spine_outbox_contract`,
GIN `idx_spine_outbox_external_ids`, `idx_spine_outbox_decision`.

**Изменения существующих таблиц (additive):**
- `decisions.decision_type` — enum `decision_type`, NOT NULL, default `decision`;
- `release_stages.spine_external_id` — str(200), nullable, частичный UNIQUE;
- `release_stage_milestones.spine_external_id` — то же;
- `uq_external_id_links_idempotency` стал частичным (`WHERE is_active`).

---

## 2.37–2.39. Контракты вверх К3/К4/К5 (шаг 5.3, миграция `d5f6a7b8c9d0`)

Направление — **pull** (решение владельца 09.12.2026): Ассистент читает СОД
через `SpinePort`; входящего приёма нет. Таблицы — append-only снимки фактов
СОД; замечания К5 не редактируются.

### 2.37. stage_progress

**Назначение:** неизменяемый снимок факта К3 (статус комплекта) или К4
(скорость, burn-up, прогноз приёмки, отклонение от плана). История — строки
разных `payload_version`; UI берёт последнюю по `received_at`.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| release_stage_id | UUID | да | FK `release_stages` CASCADE |
| contract | spine_contract | да | K3/K4 |
| external_id | str(200) | да | id комплекта (К3) / id этапа (К4) / id этапа у снимка покрытия (К3, §5.8) |
| increment_status | increment_status | нет | К3 |
| status_changed_at | TIMESTAMPTZ | нет | К3 |
| norm_hours_accepted / norm_hours_total | NUMERIC(10,2) | нет | К4 |
| burnup | JSONB | да | `[{section_code, accepted_norm_hours, total_norm_hours}]`; default `[]` |
| increments | JSONB | да | `[{external_id, norm_hours_accepted}]`; default `[]` |
| backlog_item_external_ids | JSONB | да | элементы состава, покрытые комплектом; default `[]` |
| forecast_acceptance_date / forecast_generated_at | DATE / TIMESTAMPTZ | нет | К4, факт СОД |
| plan_deviation_norm_hours / plan_deviation_days | NUMERIC(10,2) / SMALLINT | нет | К4, факт СОД |
| coverage_applied | BOOLEAN | нет | К3, снимок покрытия (§5.8): `true` — область этапа ограничена, покрытие считается; `false` — не ограничена; `NULL` — строка не является снимком покрытия |
| section_scope | JSONB (`list[str]`) | нет | эхо применённой области этапа; `NULL` — этап по всем разделам |
| section_coverage | JSONB (`list[dict]`) | нет | строки §5.8.1 (`code`, `section_state`, `waves_count`, `increments_count`, `accepted_count`, `has_gap`); `NULL` при `coverage_applied=false` (пустой список означал бы «считали, строк нет») |
| uncovered_sections | JSONB (`list[str]`) | да | коды разделов области с `has_gap=true`; default `'[]'::jsonb` |
| out_of_scope_waves | SMALLINT | нет | циклы этапа вне объявленной области (§5.3.1) |
| source | external_id_source | да | `sod`; default `sod` |
| payload_version | str(50) | да | `<schema>.<hash12>` |
| payload_hash | str(64) | нет | sha256 тела ответа |
| raw | JSONB | да | принятый факт как есть; default `{}` |
| received_at | TIMESTAMPTZ | да | default `now()` |

**Индексы:** `uq_stage_progress_idempotency` UNIQUE (`contract`, `source`,
`external_id`, `payload_version`); `idx_stage_progress_stage`
(`release_stage_id`, `contract`, `received_at`); `idx_stage_progress_external`;
`idx_stage_progress_forecast`.

**Отчёт о покрытии (§5.8, 15.12.2026):** отдельной таблицы нет — снимок живёт
строкой `stage_progress` с `external_id` = `spine_external_id` этапа, по тому же
образцу, что снимок К4 (`section_coverage` — вычисляемый факт СОД, §5.8.1 п. 5:
в СОД он не хранится, у ГИПа хранится как принятый снимок). Миграция
`03c835e43eef` (колонки `coverage_applied`, `section_scope`,
`section_coverage`, `uncovered_sections`, `out_of_scope_waves`).

### 2.38. presentation_outcomes

**Назначение:** протокол предъявления К5 (append-only). `remarks` — факты
СОД как есть; `remark_actions` — учёт созданных `Task`/`Decision` (внутренние
UUID только в БД).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| release_stage_id | UUID | да | FK `release_stages` CASCADE |
| external_id | str(200) | да | id протокола из СОД |
| increment_external_id | str(200) | нет | предъявленный комплект |
| outcome | presentation_outcome_status | да | accepted/accepted_with_remarks/rejected |
| presented_at | TIMESTAMPTZ | нет | |
| remarks | JSONB | да | `[{external_id, formulation, severity, section_code, due_date}]`; default `[]` |
| backlog_item_external_ids | JSONB | да | элементы состава; default `[]` |
| remark_actions | JSONB | да | `[{kind, source_key, remark_external_id, object_id, created_at}]`; default `[]` |
| source | external_id_source | да | `sod` |
| payload_version / payload_hash | str(50) / str(64) | да / нет | ключ идемпотентности |
| raw | JSONB | да | тело протокола; default `{}` |
| received_at | TIMESTAMPTZ | да | default `now()` |

**Индексы:** `uq_presentation_outcomes_idempotency` UNIQUE (`source`,
`external_id`, `payload_version`); `idx_presentation_outcomes_stage`
(`release_stage_id`, `presented_at`); `idx_presentation_outcomes_outcome`.

### 2.39. backlog_item_rfi_links

**Назначение:** RFI как SLA-зависимость элемента состава работ (M:N через
`tasks` с `is_rfi=true`). Расчёт влияния на прогноз — веха 7.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| backlog_item_id | UUID | да | FK `backlog_items` CASCADE |
| rfi_task_id | UUID | да | FK `tasks` CASCADE; `is_rfi=true` |
| sla_type | str(20) | да | `response`/`delivery`/`escalation`; default `response` |
| affects_forecast | BOOL | да | default `true` |
| impact_days | SMALLINT | нет | 0–365 |
| created_at / updated_at | TIMESTAMPTZ | да | `TimestampMixin` |

**Индексы:** UNIQUE `uq_backlog_item_rfi_links_pair`
(`backlog_item_id`, `rfi_task_id`); `idx_backlog_item_rfi_links_item`;
`idx_backlog_item_rfi_links_rfi`.

**Additive-расширение enum:** `decision_state` + значение `proposed`
(решение владельца №4; downgrade значение не удаляет — ограничение PG).

---

## 3. Enum'ы (значения)

**Конвенция (волна 1 Гигиены, M2):**

- Каждая `sa.Enum`-колонка объявляется с `values_callable=lambda e: [x.value for x in e]` —
  в PostgreSQL попадает **значение** члена enum (`plan`), а не его имя (`PLAN`).
- Репозитории пишут `domain.field.value`, читают `EnumClass(model.field)` — обе стороны
  работают с `.value`, поэтому литерал-строка против enum-колонки считается дефектом.
- Строковые колонки-«псевдоenum» — это `String`; из них остались `users.role`,
  `executors.type`, `documents.lifecycle_status`. Долг №2 (12.12.2026) перевёл четыре
  прежние «псевдоenum»-колонки (`tasks.status`, `cross_tasks.status`, `import_logs.status`,
  `projects.stage`) на PG enum-типы `task_status`, `cross_task_status`, `import_status`,
  `stage_type` (миграция `848492512dbf`, имена типов = `name=` в моделях, `create_type=False`).
  Для тех, что остались строковыми, по-прежнему действует UPPER_CASE (`GIP`, `DRAFT`);
  конвенция `.value` на них не распространяется.
- Значение enum-колонки вне перечня — дефект данных, а не повод для `500`: чтение идёт
  через терпимый разбор `status_from_db` (`status=None` + `status_raw`) для `tasks.status`,
  `cross_tasks.status`, `import_logs.status` и через `stage_from_db` (`stage=None` +
  `stage_raw`) для `projects.stage`; изменение строки с нераспознанным статусом даёт `409`
  с машинной причиной (`unknown_enum_value` / `unknown_stage`) и указанием строки и значения
  (`enums.status_for_write`). Отказ на входе (тело запроса) даёт `422` от валидации DTO
  (`TaskUpdate.status`, `CrossTaskUpdate.status`, `ProjectCreate/Update.stage`).

**Порядок применения миграции `848492512dbf` (решение владельца M-3):**

1. **Снять `NOT NULL` — шаг 0а, самый первый.** PostgreSQL проверяет `NOT NULL` на каждой
   обновляемой строке, поэтому обнуление нераспознанного значения в `NOT NULL`-колонку падает
   `NotNullViolationError` на первой же строке вне перечня (на пустых таблицах дефект невидим —
   `UPDATE` не трогает ни одной строки). Правильный порядок: **`DROP NOT NULL` → нормализация →
   `CREATE TYPE` → `ALTER ... USING`**.
2. **Нормализация значений — шаг 0б, до создания типов.** `cross_tasks.status` `REWORK` →
   `IN_PROGRESS` (B-1), остальные нераспознанные значения четырёх колонок → `NULL`. Тип
   создаётся **после** нормализации, не наоборот.
3. `CREATE TYPE` четырёх типов, затем `ALTER COLUMN ... USING <col>::text::<type>`.
4. Числа до/после (dev-база `gip_assistant`, 15.12.2026): `tasks` 0/0, `projects` 0/0,
   `cross_tasks` 0/0 (`REWORK` — 0), `import_logs` 0/0; таблицы пусты, правок нет.
   На копии из бэкапа шаг 0 — единственное, что защищает от падения `USING`.
5. Проверка порядка — не на текущей dev-базе (там колонки уже nullable, поэтому шаг 0
   «проходит» при любом порядке), а на одноразовой scratch-схеме в откатываемой транзакции:
   `backend/tests/test_migration_step0.py` проигрывает весь новый порядок на `NOT NULL`-таблице
   с тремя строками-мусором и отдельно требует падения `NOT NULL` на прежнем порядке.
6. `NOT NULL` снят **осознанно** (решение владельца M-3): инвариант «статус не `NULL` у здоровой
   строки» держит код (`enums.status_for_write` — `409` на записи), а не БД. Любой писатель в
   обход кода (ручной SQL, будущий сервис, миграция данных) `NULL` положить может; это цена
   нормализации «нераспознанное → `NULL`» (N-8 повторной проверки аудита).

**Если `upgrade` всё же упал на значении вне перечня (i-3) — операционный рецепт:**

```sql
-- 1. Найти строки вне перечня (пример для tasks; так же для остальных трёх колонок)
SELECT id, status FROM tasks
WHERE status IS NOT NULL
  AND status NOT IN ('NOT_STARTED','IN_PROGRESS','REVIEW','REWORK','DONE','CANCELLED');
-- 2. ШАГ 0а: снять NOT NULL — без него шаг 3 упадёт NotNullViolationError
--    (PostgreSQL проверяет NOT NULL на каждой обновляемой строке)
ALTER TABLE tasks ALTER COLUMN status DROP NOT NULL;
-- 3. Решить вручную: привести к доменному значению либо обнулить (status = NULL)
UPDATE tasks SET status = NULL WHERE id = '<id из шага 1>';
-- 4. Повторить alembic upgrade head (после шага 0 падения не будет)
```

| Enum | Значения | Где используется |
|------|----------|------------------|
| StageType | PP, PD, RD | projects.stage, release_stages.stage (стадия `EP` исключена — контракт спайна ред. 2.3, §1.3) |
| TaskStatus | NOT_STARTED, IN_PROGRESS, REVIEW, REWORK, DONE, CANCELLED | tasks.status |
| CrossTaskStatus | NOT_STARTED, IN_PROGRESS, WAITING_INFO, DONE, OVERDUE | cross_tasks.status |
| ExecutorType | STAFF, CONTRACTOR | executors.type |
| UserRole | GIP, ORG_HEAD, GROUP_LEAD, ADMIN, OBSERVER | users.role |
| ImportStatus | SUCCESS, PARTIAL, FAILED | import_logs.status |
| PremiseCategory | contract, tz, customer_requirement, source_data, norm, npa, bureaucracy, internal | premises.category |
| GoalState | plan, in_progress, achieved, cancelled | goals.state |
| DecisionState | plan, in_progress, **proposed**, accepted, cancelled, replaced | decisions.state |
| ActionState | plan, in_progress, done, overdue, cancelled | actions.state |
| NormType | gost, snip, npa, xml_schema, other | norms.norm_type |
| ChangeStatus | added, removed, changed, unchanged | changes.status |
| DecisionLinkType | sequential, parallel, nested | decision_links.link_type |
| ProjectStandardType | deadline, composition, format | project_standards.type |
| RevisionDecisionType | accepted, accepted_with_frame, remark, rejected, moved, deadline | revision_decisions.decision |
| VerificationStatus | confirmed, not_confirmed, requires_check, no_data, **changed_silently** | goals.verification_status |
| XMLDocumentStatus | DRAFT, GENERATED, VALIDATED, INVALID, EXPORTED | xml_documents (план) |
| DocumentKind | ПД, РД | домен (value_objects/document.py) |
| DocPartType | ТЧ, ГЧ | домен (value_objects/document.py) |
| LifecycleStatus | DRAFT, IN_REVIEW, NORMOCONTROL, APPROVED, ARCHIVED, ANNULLED, REPLACED | домен (value_objects/document.py) |
| DocumentLinkType | appendix, reference, replaces, version_of | домен (value_objects/document.py) |
| RfiState | open, sent, answered, registered, closed, escalated | tasks.rfi_state |
| LLMProvider | qwen, openai_compatible | llm_settings.provider |
| LLMProviderPlacement | local, external | llm_settings.placement (G-B01) |
| LLMCallStatus | success, error, denied, stopped | llm_call_logs.status (G-B02) |
| LLMCallCostStatus | known, unknown | llm_call_logs.cost_status (G-B02); `unknown` = стоимость не известна (не 0 как факт) |
| DataSecurityLevel | green, yellow, red | projects.data_security_level |
| ReleaseStageStatus | plan, in_progress, accepted, closed, cancelled | release_stages.status |
| MilestoneType | acceptance, expertise | release_stage_milestones.milestone_type |
| BacklogItemState | draft, ready, in_progress, done, cancelled | backlog_items.state |
| ExternalIdObjectType | backlog_item, task, increment, deliverable, decision, rfi | external_id_links.object_type |
| ExternalIdSource | sod, assistant | external_id_links.source |
| SpineContract | K0, K1, K2, K3, K4, K5, K6 | spine_call_log.contract |
| SpineDirection | to_sod, from_sod | spine_call_log.direction |
| SpineCallStatus | ok, failed, timeout, skipped | spine_call_log.status |
| DecisionType | decision, presentation, retrospective | decisions.decision_type |
| ManagementDecisionStatus | proposed, approved, sent, implemented, verified | management_decisions.status |
| ManagementDecisionBasis | bi_slice, rule, llm_proposal | management_decisions.basis |
| ImplementationPlanStatus | draft, ready, sent, failed | implementation_plans.status |
| SpineOutboxStatus | pending, in_flight, sent, dead | spine_outbox.status |
| IncrementStatus | draft, ready, presented, accepted, accepted_with_remarks, rejected | stage_progress.increment_status |
| PresentationOutcomeStatus | accepted, accepted_with_remarks, rejected | presentation_outcomes.outcome |
| AssignmentKind | object_type, section | spine_assignment.kind |
| AssignmentOutcome | applied, duplicate, value_already_set, idempotency_conflict, reason_required, rejected, forbidden, unauthorized, not_found, unavailable, unexpected_response, skipped, invalid_assignment | spine_assignment.outcome |
| ObjectType | residential, public, industrial, linear | projects.object_type |
| ObjectTypeSource | sod, gip | projects.object_type_source |
| SectionOrigin | preset, manual, assigned | project_sections.origin |
| SectionMirrorState | active, archived, orphan_referenced | project_sections.mirror_state |

**Примечание по `decision_links.link_type`:** колонка получила `values_callable`,
PG-тип `decision_link_type` приведён к меткам `sequential`/`parallel`/`nested`
миграцией `d1f3a7c95e42` (08.12.2026, отдельная задача вне плана волн). До неё
репозиторий писал `.value` (`sequential`) в тип с UPPER-метками, и INSERT падал
(`invalid input value for enum decision_link_type`). Теперь конвенция `.value`
соблюдается всеми 13 enum-колонками.

**Примечание по `action_state` / `change_status`:** их PG-типы созданы сразу с lowercase-метками
(миграции `f9eba6941cdf` и `a1b2c3d4e5f7`), поэтому миграция `b7c1e9a4d3f8` их не трогает;
`values_callable` на этих колонках добавлен, чтобы конвенция была единой.

---

## 4. Новые таблицы/колонки (6.12a)

### 4.1. actions — новая колонка

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| result_document_id | UUID | FK → documents.id (SET NULL), nullable | Документ-результат Action |

**Индекс:** `idx_actions_result_document`.

### 4.2. documents — новая колонка

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| trigger_action_id | UUID | FK → actions.id (SET NULL), nullable | Action, породивший Document |

**Индекс:** `idx_documents_trigger_action`.

### 4.3. rfi_state enum

**Значения:** `open`, `sent`, `answered`, `registered`, `closed`, `escalated`.

**Создание:** `CREATE TYPE rfi_state AS ENUM ('open', 'sent', 'answered', 'registered', 'closed', 'escalated')`.

**Удаление (downgrade):** `DROP TYPE IF EXISTS rfi_state`.

---

## 5. Миграции Alembic

**Текущая цепочка:**

| Rev | Описание | Дата |
|-----|----------|------|
| `f9f9bed0be0f` | initial: 7 tables | 2026-10-07 |
| `272f011cf740` | add to_section_code to tasks | 2026-10-08 |
| `78ada0d52056` | add entity_types and entities tables | 2026-10-10 |
| `d357e719c8bf` | add indexes and xml_schema_code | 2026-10-11 |
| `c719d9b4537e` | add gost document model | 2026-10-13 |
| `686491cea3fd` | add_premises_and_goals | 2026-10-16 |
| `de7ac71d9ae0` | goal_premise_links_relationship | 2026-10-17 |
| `cd056578f798` | add verification_status to goals | 2026-10-18 |
| `a1b2c3d4e5f7` | add revisions, changes, revision_decisions, stop_flags; premise_id to documents | 2026-10-18 |
| `b8f3a1c2d9e0` | add result, project_standard, result_goals, standard_goals | 2026-10-20 |
| `8fc3a69b4247` | add source_goal_id to premises | 2026-10-20 |
| `f9eba6941cdf` | add actions table | 2026-10-20 |
| `25cd82ea2cf7` | add is_complex to tasks | 2026-10-20 |
| `8aad8fd713f0` | add decisions + decision_goals + decision_premises + tasks.decision_id | 2026-10-22 |
| `c52a3c176d47` | add norms + decision_links + decision_norms | 2026-10-22 |
| `c0a9ff2f6038` | add Task.is_rfi + Document-Action links (RFI) | 2026-10-22 |
| `b76037d5f79c` | add documents.rfi_id + premises.source_document_id | 2026-10-22 |
| `65999c8dbf97` | add llm_settings and data_security_level | 2026-10-27 |
| `b7c1e9a4d3f8` | rename enum labels to enum values (M2: `goal_state`, `decision_state`, `premise_category`, `norm_type`) | 2026-12-08 |
| `b3f7c1d94a20` | add users.password_hash + partial unique index on users.email (M3) | 2026-12-08 |
| `c5a7e2f18d34` | rename document_versions.file_path → s3_key (M4) | 2026-12-08 |
| `4a2e7c9f1b63` | add agent_logs (6.12e: журнал агента RFI) | 2026-12-08 |
| `8f3c1a7d2b64` | fix pre-existing type drift: `project_standards.value` JSON→JSONB (+default); `result_goals`/`standard_goals.created_at` — только метаданные моделей (БД уже timestamptz) | 2026-12-09 |
| `c3d4e5f6a7b8` | add spine down: `spine_outbox`, `management_decisions`, `implementation_plans`, `implementation_plan_items`; `decisions.decision_type`; `spine_external_id` этапа/вех; частичный `uq_external_id_links_idempotency` | 2026-12-09 |
| `d5f6a7b8c9d0` | add spine up: `stage_progress`, `presentation_outcomes`, `backlog_item_rfi_links`; enum `increment_status`, `presentation_outcome_status`; additive `decision_state.proposed` | 2026-12-09 |
| `e6a7b8c9d0e1` | add full auth: `users.is_admin`, `projects.owner_user_id`, `revoked_tokens` | 2026-12-09 |
| `a7b8c9d0e1f2` | roles and admin (M1, пакет R1.1): `users.role` → `VARCHAR(20)`; `CHECK ck_users_role_valid` по 5 кодам; данные `DESIGNER → OBSERVER`, `is_admin → role='ADMIN'` | 2026-12-10 |
| `b8c9d0e1f2a3` | orgs and membership (M2, пакет R1.2): `organizations`; `users.organization_id`, `projects.organization_id` (FK RESTRICT + индексы); `project_members`; backfill `owner_user_id → project_members(role='gip')` | 2026-12-10 |
| `c9d0e1f2a3b4` | project sections (M3, пакет R1.3): `project_sections`, `project_member_sections` (DDL; данные — сид R1.5, составные FK фактов — M4/R1.6) | 2026-12-10 |
| `d0e1f2a3b4c5` | seed project sections (M3-данные, пакет R1.5): разделы по пресету стадии (`EP/PP/PD` — **13** кодов ПД по словарю СОД, `RD` — 11 РД) + фактические коды проектов; `ON CONFLICT DO NOTHING`, существующие строки не меняются; журнал созданных строк `alembic_seed_sections` (для безопасного отката). Пресет приведён к СОД 15.12.2026 (было 19 кодов, среди них legacy `СХ`/`ИО`/`ТК`/`ЭС`/`ГС` и `ПОД`); на новой базе ревизия — no-op: проектов ещё нет | 2026-12-10 |
| `e1f2a3b4c5d6` | `project_sections.code` → `VARCHAR(50)`: согласование длины с кодами фактов (`tasks`, `cross_tasks`, `documents`; аудит P-3). Откат возвращает 20 и отказывает, если в данных уже есть код длиннее | 2026-12-10 |
| `f0a1b2c3d4e5` | проекты — зеркало СОД (контракт спайна ред. 2.1, шаг Г4): enum `object_type` (`residential`/`public`/`industrial`/`linear`) + nullable `projects.object_type`; значение пишет только pull К0-a | 2026-12-11 |
| `f1b2c3d4e5f6` | enum `spine_contract` += `K0` (шаг Г5): журнал вызовов и очередь учатся контракту К0-a/К0-b. Откат пересоздаёт тип без `K0` и **отказывает**, если строки с `K0` уже есть | 2026-12-11 |
| `f2c3d4e5f6a7` | `project_sections.mirror_state` (шаг Г5): enum `section_mirror_state` (`active`/`archived`/`orphan_referenced`), NOT NULL, server_default `'active'` — 476 живых строк помечены `active` без миграции данных | 2026-12-11 |
| `f3c4d5e6a7b8` | enum `spine_contract` += `K6` (пакет Г11, §3.7): журнал вызовов и очередь учатся «заданию сверху». Откат пересоздаёт тип без `K6` и **отказывает**, если строки с `K6` уже есть | 2026-12-14 |
| `7c1d9e3a5b02` | `spine_assignment` (пакет Г11, правки по аудиту): новая таблица замороженного факта задания + PG-типы `assignment_kind`/`assignment_outcome` | 2026-12-14 |
| `8d4b2f7c1a90` | признаки задания (зеркало К0, §3.1/§3.2): PG-типы `object_type_source` (`sod`/`gip`), `section_origin` (`preset`/`manual`/`assigned`) + nullable `projects.object_type_source`, `project_sections.origin`/`assigned_by_label`/`assigned_at`. Данные не заполняются (СОД пришлёт pull'ом). Откат снимает колонки и типы | 2026-12-15 |
| `a7c1e9d4b2f8` | enum `verification_status` += `changed_silently` (агент-валидатор, DOMAIN.md §4.4.1, §2.45): пятый статус проверки — «изменено молча». `ALTER TYPE ... ADD VALUE IF NOT EXISTS` в autocommit-блоке, идемпотентно. Откат переводит данные в `requires_check` (значение enum PostgreSQL удалить не умеет, тип остаётся пятизначным) | 2026-12-16 |
| `8f2a4c6d1b90` | G-B01 (MPI wave 0): тип `llm_provider_placement` (`local`/`external`, идемпотентный DO-блок) + nullable `llm_settings.placement`; `projects.data_security_level` — снять `NOT NULL`/`server_default 'green'`, `UPDATE ... SET NULL WHERE = 'green'`. Откат: NULL → `green`, вернуть `NOT NULL`/default, удалить `placement` и тип. **Данные `green` необратимы** (бэкап/переклассификация до наката). На dev-базе не применялась | 2026-12-18 |
| `b7c1d2e3f4a5` | G-B02 (MPI wave 0): новая append-only таблица `llm_call_logs` + PG-типы `llm_call_status` (`success`/`error`/`denied`/`stopped`), `llm_call_cost_status` (`known`/`unknown`); 3 индекса + CHECK `latency_ms >= 0`. Откат: drop index ×3 → drop table → drop types. На dev-базе не применялась | 2026-12-18 |
| `e0b7c1d2a3f4` | G-B07 (MPI P2, down `d9e0f1a2b3c4`, один head): схема не меняется. Data-backfill `projects.organization_id` = `users.organization_id` владельца для строк, где `organization_id IS NULL` и у владельца организация задана; остальные остаются `NULL` (fail-closed). Downgrade — no-op по данным и схеме (значение — легитимные данные, старый код его в правах не читает). Проверено upgrade/downgrade на отдельной `test_*` БД | 2026-12-23 |
| `b1c2d3e4f5a6` | GIP-сторона К7 (волна 2.2, задачи 4.1–4.2; `down_revision = e0b7c1d2a3f4`, голова): новая append-only таблица `agent_tool_audit` (аудит сервисных инструментов GIP `/api/agent-gateway/agent-tools/*`: `project_id` FK CASCADE, `tool`, `operation`, `status`, `actor`, `token_jti`, `scope`, `approval_id`, `idempotency_key_hash` (SHA-256), `request_hash`, `entity_type`, `entity_id`, `error_code`, `details` JSONB, `response` JSONB, `created_at`/`updated_at`), индексы `idx_agent_tool_audit_project_created` и уникальный частичный `uq_agent_tool_audit_idem (project_id, idempotency_key_hash) WHERE idempotency_key_hash IS NOT NULL`. Обратима (drop index ×2 → drop table). **К БД не применялась** (в волнах 2.2–2.6 `alembic upgrade head` не выполнялся; прод-выкатка — на владельце) | 2026-12-25 |

**Голова:** `a7c1e9d4b2f8` (агент-валидатор, 16.12.2026: `verification_status`
+= `changed_silently`). До неё — `e2f3a4b5c6d7` (`k4_data_state_in_stage_progress`),
далее `b8d1c6a4e2f7` (задача 6.1a; до неё `a4d5e6f7b8c9`, `03c835e43eef`,
`848492512dbf` — в таблицу выше не внесены). Ревизия переноса старых кодов `c4e6a8b0d2f4`
**удалена** (15.12.2026): по решению владельца от 14.12.2026 старые данные ГИП не
переносятся, база пересоздаётся, архивов нет, СОД — единственный источник
истины. Удаление **безопасно для чистых баз и для баз, стоящих на
`f2c3d4e5f6a7`**: ревизия была головой, ни один `down_revision` на неё не
ссылался, поэтому `upgrade head` теперь ведёт до `f2c3d4e5f6a7`. Копию,
поднятую из промежуточного коммита `bfe8737` (ревизия накатывалась), удаление
**ломает** — лечение в рецепте ниже. Старая dev-база с журналом
`alembic_section_code_map` удалена целиком (на новой базе этой таблицы нет).
Проверка цепочки — тест `test_sod_only_sections.py` (одна голова, линейность).
`alembic check` — дрейфа моделей нет (журналы `alembic_*` исключены из
autogenerate в `env.py`).

#### Если в `alembic_version` стоит удалённая ревизия `c4e6a8b0d2f4`

Симптом (любая alembic-команда, включая `current`/`upgrade head`/`check`):

    alembic.util.exc.CommandError: Can't locate revision identified by 'c4e6a8b0d2f4'

Причина: файла ревизии больше нет в `backend/alembic/versions/`, а в базе
штамп остался. Так выглядит **чужая/промежуточная копия** — база, развёрнутая
из коммита `bfe8737`. Данные такой копии не нужны (решение владельца
14.12.2026: старые данные ГИП не сохраняем), поэтому «перелить» ничего не надо
— достаточно снять штамп.

**Рецепт (не пересоздавая базу).** Ревизия `c4e6a8b0d2f4` была чисто
data-ревизией **поверх** `f2c3d4e5f6a7` (DDL она не меняла), поэтому штамп на
текущую голову корректен:

1. Убедиться, что это та самая база (сверка имени — обязательна, правило из
   `AGENTS.md` про деструктивные операции):

       docker exec -it gip_db psql -U gip -d gip_assistant -c "select current_database(), version_num from alembic_version"

   Ожидаемо: `gip_assistant | c4e6a8b0d2f4`.

2. Снять штамп на актуальную голову. **Обычный `alembic stamp f2c3d4e5f6a7` на
   такой базе не работает** — падает тем же `CommandError`: перед записью
   alembic резолвит **текущую** версию из `alembic_version` по каталогу ревизий
   (`MigrationContext.stamp` → `_stamp_revs(revision, get_current_heads())`), а
   файла `c4e6a8b0d2f4` уже нет (сверено по коду `alembic/command.py:761` +
   `runtime/migration.py:548`). Поэтому строку версии сначала чистят:

       cd backend
       ..\.venv\Scripts\alembic.exe stamp --purge f2c3d4e5f6a7

   `--purge` удаляет записи всех ветвей и ставит указанную ревизию, не разрешая
   старую (проверено по `runtime/migration.py`: при `purge` `heads = ()`).

   Эквивалент без alembic (и если alembic-окружение недоступно):

       docker exec -it gip_db psql -U gip -d gip_assistant -c "UPDATE alembic_version SET version_num = 'f2c3d4e5f6a7'"

   Вариант «`DELETE FROM alembic_version;` затем `alembic stamp
   f2c3d4e5f6a7`» даёт тот же результат: пустая таблица версий нечего
   резолвить.

3. Убрать след отменённой data-ревизии, если таблица журнала всё-таки
   появилась (на новой базе её нет; `IF EXISTS` — на всякий случай):

       docker exec -it gip_db psql -U gip -d gip_assistant -c "DROP TABLE IF EXISTS alembic_section_code_map"

4. Проверить: `alembic current` → `f2c3d4e5f6a7 (head)`, `alembic upgrade head`
   → «already up to date», `alembic check` → «No new upgrade operations
   detected». Затем — штатный сид и работа.

Альтернатива, если данные копии всё равно не нужны (а по решению владельца они
не нужны): пересоздать базу по процедуре чистого старта (см. «Чистый старт»
ниже и `_analysis`-worklog `gip_clean_start_sod_codes.md`). Штамп дешевле и не
трогает ничего, кроме строки версии.
Откат M1 возвращает DDL (тип, CHECK) и `is_admin`
для `ADMIN`, но данные `DESIGNER → OBSERVER` необратимы, а `ORG_HEAD`/`GROUP_LEAD`
схлопываются в `GIP` — подробности в докстринге ревизии и `TASKS.md` §5.
Откат M2 удаляет `project_members`, обе колонки `organization_id` и
`organizations`; `owner_user_id` миграцией не менялся, поэтому повторный
`upgrade` восстановит членства из владельцев. Откат M3 удаляет
`project_member_sections` и `project_sections` (разделы и связи теряются;
собираются повторным `upgrade` + сидом, ручные правки `name`/`order`
необратимы), колонки `section_code` в фактах не затрагиваются. Откат сида
(`downgrade` от `d0e1f2a3b4c5`, исправлено по аудиту P-1) удаляет **только
строки журнала** `alembic_seed_sections`, то есть разделы, созданные самой
миграцией: разделы, созданные приложением (`POST /api/projects`), вручную или
сидом CLI, остаются, дисциплины участников по ним не теряются. Если журнала
нет (ревизия накатывалась до правки), откат не удаляет ничего и предупреждает
в логе; потеря дисциплин (если она возможна) считается и логируется до
удаления. Откат ревизии `e1f2a3b4c5d6` возвращает `VARCHAR(20)` и отказывает,
если найден код длиннее 20 символов.

### Сид разделов проекта (R1.5)

**Точки вызова:** `POST /api/projects` (новый проект получает пресет по стадии
сразу) и скрипт `backend/scripts/seed_project_sections.py`
(`--project <ID|CODE>`, `--all`, `--dry-run`, `--preset auto|pp|pd|rd`).
Точка истины логики — доменная функция
`ensure_project_sections(section_repo, project_id, preset, *, include_fact_codes=True, apply=True)`
(`domain/services/project_section_seed_service.py`).

**Пресет** (`section_presets.preset_for`, шаг Г1 — **построчное зеркало**
пресетов СОД, контракт спайна ред. 2.5, §3.3/§3.3.1): набор выбирается парой
«стадия + тип объекта», как снимок К0-b. Строк в снимке: `PP` — **11** (5 кодов
`ПЗ`, `ПЗУ`, `АР`, `КР`, `ИОС` + 6 подразделов `ИОС1`…`ИОС6`), `PD`
нелинейного типа — **19** (13 кодов + 6 подразделов), `PD` линейного — 10,
`RD` — 10 (жилой) / 11 (общественный, производственный) / 2 (линейный).
Коды верхнего уровня — из словаря СОД (ПД 13/13/13/10, ПП 5/5/5/5, РД
10/11/11/2), строки подразделов — с `parent_code='ИОС'` и порядком 6…11
(тех же кодов и в том же порядке, что у К0-b; проверяется тестом
`test_section_presets_mirror.py`).

**В `project_sections` пишутся только строки верхнего уровня**
(`preset_top_level`): 13 разделов у нелинейного ПД-проекта, 5 у ПП-проекта,
10/11/2 у РД. Причина — таблица плоская, колонки `parent_code` в ней нет до
шага Г5; строки подразделов приходят в проект снимком К0-a из СОД. Это
отклонение **по схеме, а не по составу**: зеркало пресета построчное (19/11),
а материализация строк подразделов в `project_sections` — шаг Г5.

Тип объекта у проекта приходит из СОД pull'ом К0-a; пока он `NULL` (§3.1.1),
действует нелинейный набор стадии (`preset_for`). Кодов вне словаря СОД в
пресетах нет — инвариант §3.3.1 проверяется при импорте модуля и тестом
(подразделы — по родителю, наименования — из `IOS_SUBSECTION_NAMES`);
локальная правка пресета запрещена (Г2). Старые коды действующих проектов
**не переносятся**: по решению владельца от 14.12.2026 старые данные ГИП не
нужны, база разворачивается с нуля, СОД — единственный источник истины
(`ПОД` отдельным разделом отсутствует — по ПП № 87 он входит в `ПОС`),
поэтому data-миграция `c4e6a8b0d2f4` удалена, а вмороженный пресет сид-ревизии
`d0e1f2a3b4c5` приведён к словарю СОД (13 кодов ПД вместо 19; подразделов в нём
нет — он пишет плоские строки). Состав проекта приводится к СОД через **К0-a**
(`pull_sections`). К0-b — **образец** и в БД не пишется (§3.3: «образец, не
правда проекта»), поэтому перезаписи пресета pull'ом К0-b нет и по контракту
быть не может.

**Идемпотентность:** создаются только отсутствующие коды; существующие строки
**не обновляются**, поэтому ручные правки `name`/`order` переживают повторный
запуск (тест `test_rerun_keeps_manual_rename_and_order`). Вставка в миграции —
`ON CONFLICT (project_id, code) DO NOTHING`.

**Чистый старт (15.12.2026):** база `gip_assistant` пересоздана по решению
владельца; после `alembic upgrade head` таблица `project_sections` пуста
(`projects` = 0, `project_sections` = 0) — ревизия `d0e1f2a3b4c5` на пустой базе
no-op, legacy-кодов (`СХ`, `ИО`, `ТК`, `ЭС`, `ГС`, `ПОД`) в ней не появляется.
Разделы создаются пресетом СОД при `POST /api/projects` или сидом CLI; коды —
только из словаря СОД (инвариант проверяется тестом `test_sod_only_sections.py`).
Историческая справка: до пересоздания `d0e1f2a3b4c5` наполняла 25 существующих
проектов — 19 разделов пресета (набор того времени) + коды фактов, 476 строк;
эти данные не сохранялись.

**Чек-лист пересоздания БД (дополнено по аудиту безопасности, M-3):** помимо
сверки имени базы (`select current_database()`), `alembic upgrade head` и сида —
проверить **локальное хранилище файлов** (`backend/uploads/`, при S3 — бакет):
файлы прежней базы после пересоздания остаются на диске сиротами (в БД
`projects` = 0, ссылок нет). Найдено при аудите: `backend/uploads/945b07c5-…/`
(4 файла) — решение владельца «удалить как тестовый мусор» или «оставить как
фикстуру» **не принято**, поэтому каталог не тронут; перед следующей
деструктивной операцией решение нужно зафиксировать здесь.

**Шаг 5.1 (§5 плана):** миграция **ручная** (`alembic revision -m`, не autogenerate —
autogenerate тянет pre-existing дрейф типов, см. TASKS.md §4). `upgrade` — явное
создание 8 enum-типов + `CREATE` 7 новых таблиц и их индексов; `downgrade` — `DROP`
таблиц в обратном порядке + `DROP` типов. Ни одного `ALTER`/`DROP` по существующим
таблицам. Проверено: `upgrade head → downgrade -1 → upgrade head`, между шагами —
7 таблиц / 8 типов созданы и удалены.

**Правка по аудиту 08.12.2026:** таблица цепочки дополнена с 10 до 18 миграций (сверена с `down_revision` в файлах `backend/alembic/versions/`); порядок `686491cea3fd` / `de7ac71d9ae0` исправлен по фактической цепочке.

**Команды:**

    cd /d C:\Users\abelo\GIP-Assistant\gip-assistant\backend
    alembic current
    alembic upgrade head
    alembic downgrade -1
    alembic revision --autogenerate -m "описание"

**Правила:**

1. Alembic запускается **из `backend/`**, не из корня.
2. `alembic.ini` — в `backend/alembic.ini`.
3. Все миграции — с осмысленным сообщением.

---

## 6. Подключение к БД

**Локально (Docker Compose):**

- Хост: `localhost`
- Порт: `5555` (gip_db)
- БД: `gip_assistant`
- Пользователь: `gip`

**DATABASE_URL (`.env`):**

    DATABASE_URL=postgresql+asyncpg://gip:<пароль>@localhost:5555/gip_assistant

**Команды:**

    docker start gip_db
    docker exec -it gip_db psql -U gip -d gip_assistant -c "\dt"
    docker exec -it gip_db psql -U gip -d gip_assistant -c "\di"
    docker exec -it gip_db psql -U gip -d gip_assistant -c "\d+ tasks"

---

## 7. Автогенерация (MVP-2)

**План:** GitHub Actions обновляет `DATABASE.md` при изменении моделей.

**Триггер:** изменение `backend/src/adapters/db/models/**`.

**Инструмент:** `sqlacodegen`.

**Workflow:** `.github/workflows/sync-ai-context.yml`.

**Статус:** пока не реализовано. В MVP — вручную.

---

**Конец DATABASE.md.**
## 2.40. users.is_admin, projects.owner_user_id, revoked_tokens (шаг 6.1)

- `users.is_admin` — boolean NOT NULL DEFAULT false; первый `role='GIP'` получает true в миграции `e6a7b8c9d0e1`.
  **Deprecated с пакета R1.1** (миграция `a7b8c9d0e1f2`): источник истины привилегий —
  роль `ADMIN`; колонка остаётся в схеме, но ни `require_admin`, ни остальные проверки
  прав (`_project`, `require_admin_on_write`, журналы спайна/агента, смена владельца)
  её не читают (шаг R2.x); `bootstrap_admin` выставляет только роль. `is_admin` в
  ответах auth-роутов вычисляется из роли.
- `projects.owner_user_id` — UUID NULL, FK `users.id` ON DELETE RESTRICT, индекс `ix_projects_owner_user_id`; legacy-проекты назначаются первому админу.
  **Deprecated с пакета R1.2** (решение D2): источник истины — членство
  `project_members(role_in_project='gip')`; колонка пока продолжает писаться (П-1).
- `revoked_tokens` — `jti` UUID PK, `user_id` FK, `token_type`, `expires_at`, `revoked_at`, `reason`; индекс `ix_revoked_tokens_expires_at`. Ротация refresh — атомарный single-use.

## 2.41. organizations, project_members, organization_id (R1.2, миграция `b8c9d0e1f2a3`)

Пакет «модель ролей», подзадача R1.2. Решения владельца: D1 (1b —
`organizations` + FK у пользователей и проектов; в пакете только схема, без
UI-справочника) и D2 (2c — членство параллельно с `owner_user_id`).

### organizations

**Назначение:** организация (справочник, UI — вне этого пакета).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| name | VARCHAR(255) | NOT NULL | Название |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |

**Индексы:** `organizations_pkey` (PK).

**FK (обратные):** от `users.organization_id`, `projects.organization_id`
(оба `ON DELETE RESTRICT`: организацию с живыми пользователями или проектами
удалить нельзя — иначе они остались бы без области действия).

### project_members

**Назначение:** членство пользователя в проекте. Параллельно с
`projects.owner_user_id` (deprecated, см. §2.1): владелец пишется и в колонку,
и строкой `role_in_project='gip'` (правило П-1 пакета). Проверки доступа пока
не переведены на членство — это подзадача R3.1.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | NOT NULL, FK → projects.id ON DELETE CASCADE | Проект |
| user_id | UUID | NOT NULL, FK → users.id ON DELETE CASCADE | Пользователь |
| role_in_project | VARCHAR(20) | NOT NULL, default='observer' | `gip` / `group_lead` / `observer` |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Ограничения:**

- `uq_project_members_project_user` — `UNIQUE(project_id, user_id)`: пользователь
  в проекте ровно один раз;
- `uq_project_members_id_project` — технический `UNIQUE(id, project_id)` для
  составных FK следующих шагов (раздел и участник — из одного проекта);
- `uq_project_members_one_gip` — частичный `UNIQUE (project_id)
  WHERE role_in_project = 'gip'`: у проекта не более одного ГИПа;
- `ck_project_members_role_valid` — `CHECK (role_in_project IN ('gip',
  'group_lead', 'observer'))`.

**Индексы:** `project_members_pkey` (PK), `ix_project_members_user_id`,
`uq_project_members_project_user`, `uq_project_members_id_project`,
`uq_project_members_one_gip` (частичный UNIQUE).

**Backfill (M2).** Все проекты с `owner_user_id IS NOT NULL` получили строку
`('gip')`; счётчики пишутся в лог миграции, при расхождении
«владелец без членства» `upgrade` падает. Проекты без владельца членства не
получают — после R2.3 они доступны только `ADMIN`/`ORG_HEAD`.

**Инвариант П-1 вместо разового backfill (гейт перед R3.1).** Backfill M2 был
разовым, поэтому проект, созданный после него, получал только колонку — после
R3.1 (изоляция на членстве, правило П-3 «нет членства — нет доступа») такой
проект стал бы недоступен собственному владельцу. Теперь инвариант держится
кодом, а не миграцией:

> любой проект с `owner_user_id IS NOT NULL` имеет членство **этого же**
> пользователя с `role_in_project='gip'`.

Единственный путь записи владельца — доменный `ProjectService`
(`create_project`, `change_owner`), он пишет колонку и членство в одной
транзакции сессии запроса. Идемпотентность — `INSERT … ON CONFLICT
(project_id, user_id) DO UPDATE` (`ProjectMemberRepository.upsert`). Инвариант
проверяется тестом `test_owner_membership_invariant_holds`; **схема БД и данные
при этом не менялись — миграции гейта нет.**

**Смена владельца (П-1 + `uq_project_members_one_gip`).** Частичный UNIQUE
«один `gip` на проект» не ломает смену: прежнее членство `gip` **понижается до
`observer`** (не удаляется — членство это факт участия, а fail-closed после
R3.1 молча выкинул бы человека из проекта), затем пишется новый
`owner_user_id`, затем новый владелец получает `gip`. Порядок обязателен:
выдача `gip` до понижения прежнего отвергается индексом. `new_owner_id=None`
снимает владельца (прежний `gip` → `observer`).

**Откат M2.** `downgrade` удаляет `project_members`, обе колонки
`organization_id` и `organizations`. Данные членства теряются, но
`owner_user_id` миграцией не менялся — повторный `upgrade` восстановит
членства из владельцев.

**Колонки `section_codes` в членстве нет** (отличие от v2 плана): дисциплины
участника — join-таблица `project_member_sections` в подзадаче R1.4.

## 2.42. project_sections, project_member_sections (R1.3, миграция `c9d0e1f2a3b4`)

Пакет «модель ролей», подзадача R1.3. Решение §1.5/§2.2 плана: **раздел — сущность
проекта** (данные), а не константа кода в домене. 19 кодов ПП № 87 (набор того
времени) переехали из `domain/services/backlog_item_service.py`
(`SECTION_CODE_REGISTRY`) в `domain/value_objects/section_presets.py` и играли
роль **стартового набора** для сида (R1.5), а не источника истины; с шага Г1
этот модуль — зеркало пресетов СОД (ниже).
Сами данные проект получает сидом: миграция M3 чисто DDL, а ревизия
`d0e1f2a3b4c5` (R1.5) наполнила разделы существующих проектов и
`POST /api/projects` — новые проекты (подробности — подраздел «Сид разделов
проекта (R1.5)» выше).

**Коды строк — коды СОД (шаг Г1, контракт спайна ред. 2.5, §3.4, §8).**
`section_presets.py` больше не держит собственный набор: он **построчное
зеркало** справочников и пресетов СОД по паре «стадия × тип объекта» — строк в
снимке ПД 19/19/19/10, ПП 11/11/11/11, РД 10/11/11/2; кодов верхнего уровня в
`project_sections` — 13/13/13/10, 5/5/5/5 и 10/11/11/2 (подразделы ИОС — в
зеркале, но не в таблице до шага Г5).

**Старые коды не переносятся (решение владельца 14.12.2026).** Прежняя
data-миграция `c4e6a8b0d2f4` (`СХ→ПЗУ`, `ИО→ИОС`, `ТК→ТХ`, `ВК→ИОС2`+`ИОС3`,
журнал `alembic_section_code_map`) **удалена**: старые данные ГИП не нужны,
база разворачивается с нуля, архивов нет, СОД — единственный источник истины.
Таблицы `alembic_section_code_map` в новой базе нет; `upgrade head` даёт пустой
`project_sections` (проектов ещё нет), разделы появляются из пресета СОД через
`POST /api/projects` или сид CLI. Порядок после пересоздания базы — в
`_analysis`-worklog `gip_clean_start_sod_codes.md` (вне репозитория).

Строки подразделов (`ИОС1`…`ИОС6`) входят в **зеркало пресета** (19/11 строк,
наименования — из `section_presets.IOS_SUBSECTION_NAMES`, единственного
источника имён; гвард при импорте + тест `test_section_presets_mirror.py`), но в
`project_sections` пока **не пишутся**: в таблице нет `parent_code` (шаг Г5),
поэтому строки подразделов приходят в проект только снимком К0-a из СОД, где
наименования полные по ПП № 87 («Подраздел 5.1. Система электроснабжения» …

«Подраздел 5.6. Система газоснабжения»).

### project_sections

**Назначение:** справочник разделов проекта (форма — по образцу `Section` в СОД).
`code` — ключ стыковки со спайном (К1/К4/К5) и с СОД, поэтому он не
переименовывается при наличии ссылок (правило П-4 пакета).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | NOT NULL, FK → projects.id ON DELETE CASCADE | Проект-владелец |
| code | VARCHAR(50) | NOT NULL, `CHECK btrim(code) <> ''` | Код раздела; длина согласована с кодом факта (`tasks`/`cross_tasks`/`documents` — `VARCHAR(50)`), ревизия `e1f2a3b4c5d6` |
| name | VARCHAR(255) | NOT NULL, `CHECK btrim(name) <> ''` | Название |
| order | INTEGER | NOT NULL, default=0 | Порядок в составе |
| mirror_state | section_mirror_state | NOT NULL, default='active' | Состояние строки как **зеркала** состава СОД (контракт спайна ред. 2.1, §3.4, шаг Г5, миграция `f2c3d4e5f6a7`): `active` — код есть в снимке К0-a; `archived` — кода нет в снимке (строку не удаляем); `orphan_referenced` — кода нет, но факты ГИП на него ссылаются (блокирующая диагностика). Меняет только pull К0-a |
| origin | section_origin | nullable | enum `preset`/`manual`/`assigned` — **происхождение раздела** по данным СОД (контракт ред. 2.5, §3.2, миграция `8d4b2f7c1a90`): из предустановки / добавлен в СОД вручную / заведён заданием ГИП (§3.7). Диагностика, не права; пишет только pull К0-a. `NULL` — СОД происхождение ещё не сообщал (и известное значение тогда не стирается) |
| assigned_by_label | VARCHAR(255) | nullable | Инициатор задания ГИП — отображаемое имя, **не UUID** (§3.2, §3.7); заполнен только при `origin='assigned'`, у прочих значений `NULL` |
| assigned_at | TIMESTAMPTZ | nullable | Момент задания ГИП (§3.2, §3.7); заполнен только при `origin='assigned'` |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Ограничения:**

- `uq_project_sections_project_code` — `UNIQUE(project_id, code)`: код уникален
  **в проекте** (в другом проекте тот же код допустим);
- `uq_project_sections_id_project` — технический `UNIQUE(id, project_id)`: опора
  составных FK (`project_member_sections` — этот же шаг; факты — M4/R1.6);
- `ck_project_sections_code_not_blank`, `ck_project_sections_name_not_blank` —
  пустая строка вместо кода/названия запрещена.

**Индексы:** `project_sections_pkey` (PK), `ux`-индексы обоих UNIQUE,
`ix_project_sections_project_order` — `(project_id, order)`.

**Чего в таблице нет (сознательно):** `full_code` (в пакете не вводится: у
`projects` нет `base_code`), `folder_template` (в ГИП-Ассистенте нет папок),
`is_active` (как в СОД; деактивацию заменяет запрет удаления используемого
раздела — П-5).

**Защита от удаления/переименования используемого раздела (гейт TOCTOU).**
DDL не менялся: проверка «на `code` ссылаются факты» перенесена **внутрь**
DML-инструкции (правила П-4/П-5):

- удаление — `DELETE FROM project_sections ps WHERE ps.id = :id AND NOT EXISTS
  (…backlog_items…tasks…cross_tasks…documents…release_stages.section_codes…)
  RETURNING ps.id`;
- переименование — `UPDATE project_sections ps SET code = :code WHERE ps.id =
  :id AND NOT EXISTS (…) RETURNING id`.

Окно «проверили → записали» **внутри инструкции** закрыто: решение принимает
сам `DELETE`/`UPDATE`, отдельного `SELECT`-счётчика перед записью нет. Но
абсолютной гарантии это не даёт: PostgreSQL берёт снимок в начале команды,
поэтому факт, вставленный параллельной транзакцией и **закоммиченный после
начала инструкции**, условием `NOT EXISTS` не виден — удаление/переименование
пройдёт, а после обоих коммитов останется висячий `section_code`. Жёсткую
гарантию даст только составной FK `(project_id, section_code)` в фактах
(ревизия R1.6) либо блокировки (`FOR UPDATE` раздела + `FOR SHARE`-валидатор
кода на всех путях записи факта); до этого защита верна для **закоммиченных**
фактов, и это остаточное окно признано в `TASKS.md`. Метода `delete(section_id)`
в порте разделов нет намеренно: удаление без условия обходило бы П-5.

### project_member_sections

**Назначение:** связь участника проекта с дисциплинами (разделами) — **join-таблица**,
не массив кодов (§2.2 плана): только FK гарантирует, что код существует и что
участник и раздел — из одного проекта. DDL в M3; репозиторий и сервис выдачи —
подзадача R1.4 (реализованы: `SqlAlchemyProjectMemberSectionRepository`,
`ProjectMemberService`).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | NOT NULL, входит в оба составных FK | Проект (общий для участника и раздела) |
| project_member_id | UUID | NOT NULL, FK `(project_member_id, project_id)` → project_members(id, project_id) ON DELETE CASCADE | Участник |
| project_section_id | UUID | NOT NULL, FK `(project_section_id, project_id)` → project_sections(id, project_id) ON DELETE CASCADE | Раздел |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Когда выдан раздел |

**Ограничения:** `uq_project_member_sections_member_section` —
`UNIQUE(project_member_id, project_section_id)` (повторная выдача идемпотентна);
`fk_project_member_sections_member_id_project`,
`fk_project_member_sections_section_id_project` — составные FK (см. таблицу).

**Индексы:** `project_member_sections_pkey`, `ix_project_member_sections_section`
(запрос «кто отвечает за раздел X»), UNIQUE `uq_project_member_sections_member_section`.

### Дисциплины участника: поведение сервиса (R1.4)

Схема таблицы не менялась — подзадача R1.4 дала порт, репозиторий и доменный
сервис. Правила, которые обеспечивают целостность поверх FK:

| Правило | Где | Что происходит |
|---|---|---|
| Раздел **чужого** проекта | `ProjectMemberService.assign_sections`/`replace_sections` | `ProjectMemberSectionConflictError` → 409 (составной FK в БД — второй рубеж) |
| Повторная выдача дисциплины | `SqlAlchemyProjectMemberSectionRepository.link` | `INSERT … ON CONFLICT DO NOTHING` по `uq_project_member_sections_member_section` → `False`, дубля нет |
| Снятие дисциплины | `unlink` | `DELETE … RETURNING` → `False`, если связи не было (идемпотентно) |
| Удаление участника | `ON DELETE CASCADE` (`project_members`) | связи уходят вместе с членством |
| Удаление **свободного** раздела | `ProjectSectionService.delete_section` + `ON DELETE CASCADE` | раздел удаляется одним `DELETE … WHERE NOT EXISTS (ссылки)`; связи чистятся каскадом; раздел, на который ссылаются факты, не удаляется ни при каком чередовании (П-5 → 409) |
| `group_lead` без дисциплин | `ProjectMemberService.warnings` | запись разрешена, возвращается предупреждение `GROUP_LEAD_WITHOUT_SECTIONS_WARNING` (не отказ) |

### `section_code` в фактах — остаётся строкой

`backlog_items.section_code`, `tasks.section_code`/`to_section_code`,
`cross_tasks.from_section_code`/`to_section_code`, `documents.section_code`,
`release_stages.section_codes` (JSONB) в M3 **не меняются**: строковый код —
ключ стыковки со спайном, терять его нельзя (решение §2.3 плана). Составные FK
`(project_id, section_code)` → `project_sections(project_id, code)` ставятся
отдельной ревизией **M4** (подзадача R1.6) после заполнения разделов сидом
R1.5; до M4 защита от «висячих» кодов — доменное правило П-5 в
`ProjectSectionService` (`count_references` по шести местам, включая JSONB-массив
`release_stages.section_codes`).

**Откат M3.** `downgrade` удаляет `project_member_sections` и `project_sections`
(в обратном порядке). Разделы и связи теряются, но восстанавливаются
детерминированно повторным `upgrade` + сидом; ручные правки `name`/`order`
необратимы. Колонки `section_code` миграцией не затрагиваются.

**Проверка M3 на живой БД (10.12.2026):** `current` = `b8c9d0e1f2a3` →
`upgrade head` → `alembic check` = «No new upgrade operations detected» →
`downgrade -1` → `upgrade head` → `current` = `c9d0e1f2a3b4 (head)`.
На момент M3 у 25 существующих проектов разделов не было; `backlog_items.section_code`
(4 строки) не изменились.

**Проверка сида `d0e1f2a3b4c5` на живой БД (10.12.2026):** `current` =
`c9d0e1f2a3b4` → `upgrade head` (создано 476 разделов на 25 проектов) →
`alembic check` = «No new upgrade operations detected» → данные: проектов без
разделов 0, дублей `(project_id, code)` 0, «сирот» в `backlog_items` и
`release_stages.section_codes` 0, на проект 19 (20 у демо — код `СП` из фактов) →
`downgrade -1` (удалено 476, таблицы разделов пусты, факты целы) →
`upgrade head` → `current` = `d0e1f2a3b4c5 (head)`.


## 2.43. spine_assignment (пакет Г11, миграция `7c1d9e3a5b02`)

**Назначение:** замороженный факт одного задания сверху (§3.7): момент
решения (`assigned_at`) и тело сообщения пишутся **один раз** при создании
задания и переиспользуются при повторах. Причина: `assigned_at` входит в факт
и в `payload_hash` на стороне СОД, поэтому пересчёт момента на каждый вызов
давал тот же `external_id` с другим хешем → `409 idempotency_conflict`,
который человек читал как ложное «в СОД уже задано другое значение» (аудит
Г11, B1). Та же строка хранит **разобранный исход** ответа, поэтому повтор
гасится только `applied`/`duplicate`, а `2xx` с непонятным телом повтор не
гасит (аудит Г11, M2).

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK |
| external_id | VARCHAR(64) | да | UNIQUE; `gip-assign-<hex16>` (§1.2) |
| project_code | VARCHAR(50) | да | периметр задания |
| kind | enum `assignment_kind` | да | `object_type` / `section` |
| value | VARCHAR(255) | да | значение (для `section` — код ≤20) |
| name | VARCHAR(255) | нет | наименование раздела (только `section`) |
| reason | TEXT | да | основание задания (§3.7) |
| assigned_at | TIMESTAMPTZ | да | момент решения; часть факта и хеша |
| payload | JSONB | да | тело §3.7, замороженное при создании |
| payload_version | VARCHAR(50) | да | `<schema>.<hash12>` того же тела |
| outcome | enum `assignment_outcome` | нет | исход разбора: `applied`, `duplicate`, `value_already_set`, `idempotency_conflict`, `reason_required`, `rejected`, `forbidden`, `unauthorized`, `not_found`, `unavailable`, `unexpected_response`, `skipped`, `invalid_assignment`; `NULL` — ответа ещё не разбирали |
| http_status | SMALLINT | нет | HTTP-код последнего ответа СОД |
| created_at / updated_at | TIMESTAMPTZ | да | метки |

**Индексы:** `spine_assignment_pkey` (PK), `uq_spine_assignment_external_id`
(UNIQUE), `idx_spine_assignment_project` (`project_code`, `created_at`),
`idx_spine_assignment_outcome` (`outcome`).

**Ограничение:** проверка уникальности — по `external_id`; одновременные
два запроса с одним решением дают гонку вставки (побеждает последняя запись).
Практический сценарий — повторное нажатие человеком, а не параллельные
воркеры; отдельного ключа идемпотентности не заводится.

## 2.44. email_verification_tokens (задача 6.1a, миграция `b8d1c6a4e2f7`)

**Назначение:** одноразовые токены подтверждения email. Отдельная таблица, а
не колонки `users`: `UserRepository.save()` пишет доменного `User` через
`merge()`, и колонка-токен в `users` сбрасывалась бы в NULL любым сохранением
без токена — висящее подтверждение отменялось бы молча. Журнал выдач заодно
различает «протухла» и «уже использована».

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK, default=uuid4 |
| user_id | UUID | да | FK `users.id` CASCADE |
| token_hash | VARCHAR(64) | да | SHA-256 (hex) значения из письма; raw-токен в БД не хранится |
| expires_at | TIMESTAMPTZ | да | срок жизни (`EMAIL_VERIFICATION_TOKEN_TTL_HOURS`, по умолчанию 24 ч) |
| used_at | TIMESTAMPTZ | нет | момент погашения; NULL — токен ещё живой |
| created_at | TIMESTAMPTZ | да | выдача |

**Индексы:** `email_verification_tokens_pkey` (PK),
`uq_email_verification_tokens_token_hash` (UNIQUE — поиск при подтверждении),
`ix_email_verification_tokens_user_id` (перевыпуск/гашение по пользователю).

**Одноразовость:** погашение — один `UPDATE … WHERE token_hash = :h AND
used_at IS NULL AND expires_at > now RETURNING user_id`; повтор и просрочка
не проходят предикат, поэтому «второй раз» не зависит от честности кода
выше по стеку. Перевыпуск гасит прежние непогашенные токены
(`invalidate_pending`, параметр `keep_token_hash` — только что отправленная
ссылка остаётся живой; правка по аудиту M2). Покрыто интеграционным тестом на
реальном PostgreSQL: `backend/tests/test_email_verification_repository.py`.

**Уборка:** при каждой выдаче удаляются строки с `expires_at < now -
EMAIL_VERIFICATION_TOKEN_RETENTION_DAYS` (по умолчанию 30 суток) — живые
токены предикат не задевает.

## 2.45. verification_status += changed_silently (агент-валидатор, миграция `a7c1e9d4b2f8`)

**Что.** PG-тип `verification_status` (`goals.verification_status`) получает
пятое значение `changed_silently` — «изменено молча» (`DOMAIN.md` §4.4.1:
«есть изменение, но смежник **не** уведомил; это не "нет данных" и не
"не соответствует" — сигнал к остановке и выяснению»).

**Зачем.** До шага в перечислении было четыре значения, поэтому документированное
правило «изменено молча ≠ принято» было **невыразимо**: правка вводной меняла
`Premise.data` (доказательство), а `goals.verification_status` оставался
`confirmed` — вердикт залипал.

**Как.** `ALTER TYPE verification_status ADD VALUE IF NOT EXISTS 'changed_silently'`
в `autocommit_block()` (PostgreSQL не разрешает `ADD VALUE` в транзакции на части
версий). Шаг идемпотентен, существующие строки не меняются, индекс
`idx_goals_verification_status` не пересоздаётся.

**Данные.** Backfill не нужен: новые значения появляются только при пересмотре
вердикта правилом `verdict_staleness.verdict_after_evidence_change`
(`backend/src/domain/services/verdict_staleness.py`), которое вызывается из
`PremiseService.update()` / `.delete()`.

**Откат.** `downgrade()` переводит данные в старый набор статусов:
`UPDATE goals SET verification_status = 'requires_check' WHERE verification_status =
'changed_silently'` (правка по m-4 аудита `2026-12-15-gip-validator-agent.md`).
Значение PG-типа при этом не удаляется — PostgreSQL не поддерживает удаление
значения enum, возврат типа к четырём значениям возможен только пересозданием
типа (вне рамок шага, шаг additive). Но прежний код после отката не падает:
строк со статусом, которого он не знает, не остаётся (`LookupError` исключён).

## 2.46. section_executor_plans, section_executor_plan_history (ветка `feat/executors-planning`)

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

Миграция: `backend/alembic/versions/c7d3e5f9a1b2_section_executor_plans.py`
(revision `c7d3e5f9a1b2`, revises `e4b7c1a9d2f6`). Файл только в репозитории:
на dev базах накат отдельным шагом владельца (`alembic upgrade head` из
`backend/`), базы не пересоздаются.

### section_executor_plans

Распределение объёма работ раздела между своими силами и субподрядом.
Адресуется **парой** «этап договора + раздел»: у одного раздела в разных
этапах разные сроки и разный объём.

| Колонка | Тип | Смысл |
|---|---|---|
| `id` | uuid PK | — |
| `project_id` | uuid → `projects.id` ON DELETE CASCADE | проект-владелец |
| `release_stage_id` | uuid → `release_stages.id` ON DELETE CASCADE | этап договора (К2), задаёт срок |
| `project_section_id` | uuid → `project_sections.id` ON DELETE CASCADE | раздел |
| `section_code` | varchar(50) | копия кода раздела: ключ стыковки со СНО/СОД (П-4), переживает переименование строки |
| `norm_hours_volume` | numeric(10,2) | **снимок** объёма на момент решения (К4 `burnup[].total_norm_hours`) |
| `required_executors` | smallint NULL | **снимок** расчёта ГИПа на момент решения (аудит «почему спустили столько людей»); NULL — объём был, расчёт недоступен |
| `own_hours` | numeric(10,2), default 0 | часы своими силами |
| `subcontract_hours` | numeric(10,2), default 0 | часы на субподряд |
| `decided_by` | uuid → `users.id` NULL | автор решения |
| `decided_at` | timestamptz, default `now()` | время решения |
| `created_at`/`updated_at` | timestamptz | `TimestampMixin` |

Ограничения:

- `uq_section_executor_plans_stage_section` — одно решение на пару
  «этап + раздел» (повторная запись — обновление, а не вторая строка);
- `ck_section_executor_plans_within_volume` —
  `own_hours + subcontract_hours <= norm_hours_volume`: домен проверяет то же
  самое до записи (`409`), БД — последний рубеж, как у остальных инвариантов.
  **Формулировка точная:** рубеж сравнивает сумму со **снимком объёма этой же
  строки**, а не с объёмом К4 — запись мимо домена с завышенным
  `norm_hours_volume` его пройдёт; он ловит «сумма больше собственного снимка
  объёма». Проверено интеграционным тестом
  `backend/tests/test_section_executor_plan_check.py` (вставка мимо домена →
  `IntegrityError`), а не только рассуждением;
- `ck_section_executor_plans_hours_not_negative` — отрицательных часов не бывает;
- `ix_section_executor_plans_project_stage` — `(project_id, release_stage_id)`.

**Почему объём снимком.** Объём приходит из К4 и меняется от снимка к снимку, а
решение проверялось по конкретному объёму: без снимка история переставала бы
объяснять собственные числа.

### section_executor_plan_history

Append-only история решений — по образцу `task_status_history` (строка на
изменение; правка и удаление не предусмотрены).

| Колонка | Тип | Смысл |
|---|---|---|
| `id` | uuid PK | — |
| `plan_id` | uuid → `section_executor_plans.id` ON DELETE CASCADE | решение |
| `action` | varchar(20) + CHECK `IN ('created','updated')` | тип записи (строка, не PG-enum: перечень короткий и живёт в коде, как `project_members.role_in_project`) |
| `old_own_hours`/`old_subcontract_hours` | numeric(10,2) NULL | «было»; NULL у первой записи |
| `new_own_hours`/`new_subcontract_hours` | numeric(10,2) | «стало» |
| `norm_hours_volume` | numeric(10,2) | снимок объёма, по которому проверялось решение |
| `changed_by` | uuid → `users.id` NULL | кто |
| `changed_at` | timestamptz, default `now()` | когда |

Индекс: `ix_section_executor_plan_history_plan` — `(plan_id, changed_at)`.

### Связь с расчётом количества исполнителей

Таблицы хранят **результат** решения; сама формула
(`ceil(остаток объёма / (рабочие дни × 8 ч))`) считается на лету из К4 + К2 и
нигде не кешируется — см. `docs/context/API.md` §25. `required_executors` и
`norm_hours_volume` — снимки на момент решения, а не текущий расчёт.


## 2.47. llm_call_logs (G-B02, миграция `b7c1d2e3f4a5`, ветка `fix/mpi-wave0-gip`)

**Назначение:** append-only журнал вызовов LLM — одна строка на каждую попытку
`RuntimeLLMAdapter.generate` (успех, ошибка провайдера/настройки, отказ
светофора/предусловия, остановка/отмена). Хранятся только метаданные: сырые
prompt, ответ провайдера, API-ключи и текст ошибок **не хранятся**.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK, default uuid4 |
| correlation_id | VARCHAR(64) | да | id операции/попытки; не уникален (одна операция → N попыток) |
| purpose | VARCHAR(100) | да | назначение вызова; default `unspecified` (server_default) |
| project_id | UUID | нет | **без FK** осознанно: журнал переживает удаление проекта |
| task_id | UUID | нет | **без FK** осознанно: журнал переживает удаление задачи |
| provider | VARCHAR(50) | нет | `qwen` / `openai_compatible`; NULL, если до настроек не дошли |
| model | VARCHAR(100) | нет | имя модели из настроек; NULL — аналогично |
| classification | VARCHAR(20) | нет | `green`/`yellow`/`red` на момент вызова (строка); NULL — уровень не задан/неизвестен |
| prompt_version | VARCHAR(100) | нет | версия промпта вызывающего кода |
| skill_version | VARCHAR(100) | нет | версия скилла вызывающего кода |
| step | VARCHAR(100) | нет | шаг/этап вызывающего кода |
| input_tokens | INTEGER | нет | prompt_tokens из `usage`; NULL — провайдер не прислал/невалидно |
| output_tokens | INTEGER | нет | completion_tokens из `usage`; NULL — аналогично |
| total_tokens | INTEGER | нет | total_tokens из `usage`; если отсутствует, runtime выводит input+output при обоих известных |
| cost_est | NUMERIC(14,6) | нет | оценка стоимости по `LLM_PRICE_TABLE` (USD); NULL при `unknown` |
| cost_status | llm_call_cost_status | да | PG enum `known`/`unknown`; default `unknown`. `unknown` — нет цены или токенов (не 0 как факт) |
| latency_ms | INTEGER | да | длительность попытки, мс; default 0; CHECK `latency_ms >= 0` |
| status | llm_call_status | да | PG enum `success`/`error`/`denied`/`stopped` |
| policy | VARCHAR(64) | нет | имя применённой политики/стража (напр. `llm_data_security`, `llm_runtime`, `llm_request`) |
| reason_code | VARCHAR(64) | нет | машинный код исхода политики: `allowed_local`, `allowed_external_allowlisted`, `red_external_forbidden`, … |
| error_code | VARCHAR(64) | нет | машинный код технической ошибки/остановки: `network_error`, `http_error`, `invalid_response`, `timeout`, `cancelled`, `call_log_write_error`, … |
| created_at | TIMESTAMPTZ | да | server_default `now()` |

**CHECK:** `ck_llm_call_logs_latency_nonneg`: `latency_ms >= 0`.

**Индексы:**

- `llm_call_logs_pkey` (PK);
- `idx_llm_call_logs_project_created` — `(project_id, created_at)`;
- `idx_llm_call_logs_correlation` — `(correlation_id)`;
- `idx_llm_call_logs_created` — `(created_at)`.

**Примечания:**

- Поля-строки метки/коды обрезаются в runtime до длины колонки (`_clip`).
- Enum'ы — PG-типы, `create_type=False`, `values_callable` по `.value`; типы
  созданы идемпотентными DO-блоками миграции `b7c1d2e3f4a5`, `downgrade`
  удаляет индексы, таблицу и оба типа.
- Запись — отдельной короткоживущей сессией с собственным `commit`
  (`bootstrap.persist_llm_call_log`), append-only: переживает откат
  бизнес-транзакции вызывающего. Сбой записи на успешном вызове →
  `LLMProviderError(code='call_log_write_error')` (успех не отдаётся);
  на неуспешном — исходное исключение важнее.
- Отсутствие recorder допустимо только явным тестовым флагом
  `RuntimeLLMAdapter(..., allow_no_journal=True)`; без него вызов падает
  `call_log_not_configured` до обращения к провайдеру (bootstrap всегда
  передаёт `persist_llm_call_log` и `allow_no_journal=False`).
- Токены берутся из `usage` реального ответа провайдера (OpenAI-совместимый
  адаптер и Qwen): каждый фактически возвращённый токен записывается
  независимо от наличия тарифа; отсутствующие в `usage` поля — NULL.
  Стоимость считается отдельно, по таблице цен `LLM_PRICE_TABLE`: без
  тарифа/цены — `cost_est=NULL`, `cost_status='unknown'`, записанные токены
  не обнуляются.

---

## 2.48. MCP-безопасность: субъекты, токены, durable-журнал Tool (G-B03/G-B04)

Ревизия `c8d1e2f3a4b5` (down `b7c1d2e3f4a5`), ветка `fix/mpi-wave0-gip-mcp`; в интеграции
волны 0 `d9e0f1a2b3c4` (G-B05/G-B06) следует за ней (`down_revision = c8d1e2f3a4b5`).
Миграция только файлом; проверен offline-SQL (`alembic upgrade ... --sql`),
на реальной БД не применялась. Downgrade удаляет индексы, таблицы и PG-типы.

### mcp_service_subjects

Проектно-привязанный сервисный субъект MCP.

| Поле | Тип | Примечание |
|---|---|---|
| id | UUID PK | он же `sub` agent-токена |
| name | varchar(100) UNIQUE | имя для CLI/ревокации |
| project_id | UUID FK projects ON DELETE CASCADE | единственный разрешённый проект |
| organization_id | UUID FK organizations ON DELETE SET NULL | снимок организации проекта; при запросе сверяется с проектом |
| owner_user_id | UUID FK users ON DELETE RESTRICT | человек, чьи членство и полномочия проверяются |
| profile | varchar(50) | CHECK `profile IN ('agent_rfi')` |
| scopes | JSONB | выданные scopes (пересекаются с клеймами токена) |
| status | enum `mcp_subject_status` (`active`,`revoked`) | отзыв субъекта |
| revoked_at, revocation_reason | timestamptz / varchar(255) | причина/время отзыва |
| created_by_user_id | UUID FK users ON DELETE SET NULL | кто выпустил |
| created_at, updated_at | timestamptz | |

Индексы: `ix_mcp_service_subjects_project_id`, `ix_mcp_service_subjects_owner_user_id`.

### mcp_agent_tokens

Реестр agent-токенов по `jti`: `jti` UUID PK, `subject_id` FK
`mcp_service_subjects` ON DELETE CASCADE, `expires_at` timestamptz,
`revoked_at` timestamptz NULL, `issued_by_user_id` FK users ON DELETE SET NULL,
`created_at`. Индексы: `ix_mcp_agent_tokens_subject_id`,
`ix_mcp_agent_tokens_expires_at`. Сам JWT в БД не хранится.

### gateway_service_tokens

Реестр служебных токенов gateway→backend по `jti`: `jti` UUID PK,
`subject` varchar(100) (по умолчанию `gip-mcp-gateway`), `scopes` JSONB
(`gateway:proxy`, `audit:write`), `expires_at`, `revoked_at`,
`issued_by_user_id`, `created_at`. Индекс `ix_gateway_service_tokens_expires_at`.

### tool_call_logs

Append-only журнал вызовов MCP Tool. Пишет только backend-collector
(`POST /api/agent-gateway/tool-calls`, service-токен + `audit:write`).

| Поле | Тип | Примечание |
|---|---|---|
| id | UUID PK | |
| request_id | varchar(64) NOT NULL | request_id вызова Tool (он же `X-Request-Id`) |
| correlation_id | varchar(64) NULL | = request_id (совместимость с G-B02) |
| subject_id, token_jti | UUID NULL | субъект и `jti` agent-токена (без FK — журнал переживает удаление) |
| subject_name | varchar(100) NULL | |
| project_id | UUID NULL | привязанный проект субъекта (без FK) |
| profile | varchar(50) NULL | профиль из проверенного токена |
| tool | varchar(100) NOT NULL | имя Tool; неизвестное имя санитизируется |
| scopes | JSONB | снимок выданных scopes |
| required_scope | varchar(64) NULL | требуемый scope (для `include_log` — оба через запятую) |
| decision | enum `tool_call_decision` (`allowed`,`denied`) | решение политики |
| status | enum `tool_call_status` (`allowed`,`success`,`denied`,`error`) | итог |
| duration_ms | integer NOT NULL CHECK >= 0 | длительность |
| argument_bytes | integer NOT NULL CHECK >= 0 | объём канонического JSON аргументов |
| argument_hash | varchar(64) NULL | SHA-256 канонического JSON аргументов |
| argument_summary | JSONB NULL | только `{type,length,sha256}` по каждому аргументу; значения не хранятся |
| error_code | varchar(64) NULL | машинный код (`unknown_tool`, `project_not_bound`, `quota_exceeded`, `timeout`, `backend_403`, ...) |
| reason | varchar(255) NULL | машинная причина без текста ошибок/ПД |
| created_at | timestamptz NOT NULL DEFAULT now() | |

Индексы: `idx_tool_call_logs_project_created`, `idx_tool_call_logs_subject_created`,
`idx_tool_call_logs_tool_created`, `idx_tool_call_logs_correlation`,
`idx_tool_call_logs_created`. CHECK: `duration_ms >= 0`, `argument_bytes >= 0`.

### Перечисления

| Enum | Значения | Где |
|---|---|---|
| `mcp_subject_status` | active, revoked | `mcp_service_subjects.status` |
| `tool_call_decision` | allowed, denied | `tool_call_logs.decision` |
| `tool_call_status` | allowed, success, denied, error | `tool_call_logs.status` |

Отзыв субъекта/токена — обновление статуса/`revoked_at`; backend читает реестр
на каждом запросе, поэтому отзыв действует со следующего запроса.

---

## 2.49. G-B05/G-B06 (волна 0): `decision_journal`, `rfi_escalation_proposals`, след утверждения

Миграция `d9e0f1a2b3c4` (в интеграции волны 0 revises `c8d1e2f3a4b5`; линейная цепочка
`b7c1d2e3f4a5` → `c8d1e2f3a4b5` → `d9e0f1a2b3c4`, один head), обратима (downgrade проверен
на тестовой БД). На dev-базе не применялась.

**Таблица `decision_journal`** — единый append-only журнал решений/предложений:
`id` PK, `project_id` FK projects CASCADE, `action` String(50) (`propose_escalation`,
`confirm_escalation`, `reject_escalation`, `manual_escalation`, `reject_proposal`,
`approve_from_proposal`, `status_transition`), `entity_type` String(50) (`goal|decision|rfi|goal_proposal|
decision_proposal|rfi_proposal|rfi_escalation_proposal|management_decision`),
`entity_id` UUID (nullable, без FK — журнал переживает удаление объекта),
`proposal_id` UUID (nullable), `actor_user_id` FK users SET NULL, `actor_role`
String(30) (значение enum роли на момент действия), `reason` Text, `from_status`/
`to_status` String(50), `details` JSONB, `created_at`/`updated_at` timestamptz.
Индексы: `idx_decision_journal_project_created (project_id, created_at)`,
`idx_decision_journal_entity (entity_type, entity_id)`, `idx_decision_journal_proposal
(proposal_id)`, `idx_decision_journal_action (action)`. `created_at` пишется из Python
(микросекунды) — `now()` PostgreSQL одинаков для всей транзакции и терял бы порядок
истории переходов.

**Таблица `rfi_escalation_proposals`** — предложения эскалации просроченных RFI:
`id` PK, `project_id` FK projects CASCADE, `status` PG enum
`rfi_escalation_proposal_status` (`proposed`/`confirmed`/`rejected`, `create_type=False`),
`items` JSONB (список `{rfi_id, title, rfi_state, rfi_due_date, days_overdue, basis,
consequence, cause_type, cause_id}`), `created_by`/`decided_by` FK users SET NULL,
`decided_at` timestamptz, `reason` Text, `outcome` JSONB (`{escalated: [...],
escalated_count}` у confirmed), `created_at`/`updated_at`.
Индексы: `idx_rfi_escalation_proposals_project_created`, `idx_..._status`.

**Колонки следа «утверждено из предложения»** (nullable, у обычных сущностей NULL)
в `goals`, `decisions`, `tasks`: `source_proposal_id` UUID, `proposal_approved_by`
UUID FK users SET NULL, `proposal_approved_at` timestamptz.

**Поведение:** `RfiAgentService.run` только создаёт строку предложения и пишет
`AgentLog`/`decision_journal` — `tasks.rfi_state` не меняется; эскалацию применяет
`confirm` (ГИП/ADMIN) в одной транзакции запроса (откат при ошибке — `get_db_session`).

---

## 2.50. GIP-сторона К7: `agent_tool_audit` (миграция `b1c2d3e4f5a6`, волна 2.2; зафиксировано в волне 2.6)

**Статус:** миграция есть в репозитории (`backend/alembic/versions/b1c2d3e4f5a6_agent_tool_audit.py`,
`down_revision = e0b7c1d2a3f4`, голова цепочки), обратима (downgrade удаляет индексы и
таблицу). **К реальной БД не применялась** — `alembic upgrade head` в волнах 2.2–2.6 не
запускался; накат выполняет владелец при выкатке (порядок —
`docs/AGENT_BUILDER_INTEGRATION.md` §8).

**Таблица `agent_tool_audit`** — append-only журнал вызовов сервисных инструментов GIP
(`/api/agent-gateway/agent-tools/*`, контракт — `docs/AGENT_BUILDER_INTEGRATION.md` §4):
кто (`actor`, `token_jti`, `scope`), что (`tool`, `operation`, `entity_type`, `entity_id`),
проект (`project_id` FK `projects.id` CASCADE), `approval_id` (одобрение HITL СОД),
`idempotency_key_hash` (SHA-256 ключа, не сырой ключ), `request_hash`, `status`,
`error_code`, `details`/`response` JSONB (снимок ответа), `created_at`/`updated_at`.
Уникальный частичный индекс `uq_agent_tool_audit_idem (project_id, idempotency_key_hash)
WHERE idempotency_key_hash IS NOT NULL` — однократное выполнение пишущего вызова при
повторе `Idempotency-Key`; индекс `idx_agent_tool_audit_project_created (project_id,
created_at)`.

---

## 2.51. CDE-tracker: таблицы `cde_*` (change `cde-tracker`, миграция `c9e1a7b3d542`)

**Статус:** миграция в репозитории
(`backend/alembic/versions/c9e1a7b3d542_cde_tracker_tables.py`,
`down_revision = b1c2d3e4f5a6`), обратима (downgrade удаляет таблицы).
**К реальной БД не применялась** — накат выполняет владелец при выкатке.
Модели — `backend/src/adapters/db/models/cde.py`.

Все таблицы привязаны к проекту ГИП-Ассистента: `project_id` UUID, FK
`projects.id` `ON DELETE CASCADE` (кроме `cde_kits`, `cde_history_status`,
`cde_history_summary`, `cde_plan_kits`, где `project_id` входит в первичный
ключ). Префикс `cde_` — чтобы не пересекаться с существующими таблицами
(`documents` занято ГОСТ-документами).

### cde_sheets — листы/файлы РД (порт `documents` vitro-tracker)

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | BigInteger PK | без autoincrement (перенос id источника) |
| `project_id` | UUID FK → projects.id CASCADE | NOT NULL |
| `source` | String(20) | NOT NULL, default `vitrocad` |
| `leaf` | Text | NOT NULL, default `""` — имя файла/листа |
| `discipline`, `section`, `complex`, `status`, `revision`, `dir_ref`, `name`, `status_date`, `sheet_number`, `send_date` | Text | nullable |
| `vitro_guid` | String(100) | внешний GUID источника |
| `vitro_version` | Integer | версия источника |
| `workflow_id` | BigInteger | nullable |

Индексы: `idx_cde_sheets_project (project_id)`,
`idx_cde_sheets_project_complex (project_id, complex)`,
`idx_cde_sheets_discipline (discipline)`, `idx_cde_sheets_guid (vitro_guid)`.

### cde_kits — комплекты РД (порт `complexes`)

PK `(project_id, code)`; поля `code` String(200), `name` Text, `discipline` Text.

### cde_comments — замечания (порт `comments`)

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | BigInteger PK | без autoincrement |
| `project_id` | UUID FK → projects.id CASCADE | NOT NULL |
| `doc_id` | BigInteger | NOT NULL — ссылка на `cde_sheets.id` |
| `comment`, `status`, `author`, `created`, `fix_date` | Text | nullable |
| `category` | Text | nullable — одна из 4 категорий |
| `category_date`, `category_user`, `category_updated_at` | Text | nullable |
| `category_version` | Integer | NOT NULL, default 0 — optimistic lock |
| `vitro_group_num` | Float | nullable |
| `vitro_group_id` | String(100) | nullable |

Индексы: `idx_cde_comments_project (project_id)`, `idx_cde_comments_doc (doc_id)`,
`idx_cde_comments_status (status)`, `idx_cde_comments_category (category)`.
Смена категории (`PATCH /api/cde/projects/{id}/comments/{comment_id}/category`)
идёт с проверкой `category_version` (конфликт → 409).

### cde_history_status — снимки статусов замечаний

PK `(project_id, snapshot_date String(32), comment_id BigInteger)`; поля
`status` Text, `complex` Text; индекс `idx_cde_history_status_complex (project_id, complex)`.

### cde_history_summary — снимки сводки по комплектам

PK `(project_id, snapshot_date String(32), complex String(200))`; поля
`total`, `closed`, `completed`, `annulled`, `active` Integer, `percent` Float.
Задача 2.4: «Закрыто» (`closed`) и «Выполнено» (`completed`) считаются
раздельно.

### cde_plan_kits — ведомость комплектов плана выдачи

PK `(project_id, code String(200))`; поля `name`, `discipline`, `section`,
`plan_status`, `due_date`, `due_comment`, `updated_at`, `updated_by` (Text,
nullable).

### cde_plan_drawings — ведомость чертежей плана выдачи

`id` BigInteger PK (autoincrement), `project_id` UUID FK CASCADE,
`kit_code`, `sheet_no`, `title`, `discipline`, `section`, `planned_date`,
`source`, `source_file`, `uploaded_at`, `uploaded_by` (Text), `qty` Integer.
Индекс `idx_cde_plan_drawings_kit (project_id, kit_code)`.

### cde_plan_upload_log — журнал загрузок ведомостей плана

`id` BigInteger PK (autoincrement), `project_id` UUID FK CASCADE,
`uploaded_at` timestamptz NOT NULL `server_default=now()`, `uploaded_by`
String(200), `filename` Text, `kind` String(50) (`kits`/`drawings`), `rows`
Integer, `status` String(30) NOT NULL default `OK`, `message` Text.
Индекс `idx_cde_plan_upload_log_project (project_id)`.

### cde_sync_log — журнал синхронизаций

`id` BigInteger PK (autoincrement), `project_id` UUID FK CASCADE,
`started_at` timestamptz NOT NULL `server_default=now()`, `finished_at`
timestamptz, `source` String(30) default `vitrocad`, `mode` String(20) default
`incremental`, `status` String(20) default `OK`, `created`/`updated`/`errors`
Integer default 0, `changed` bool default false, `insecure_tls` bool default
false, `message` Text. Индекс `idx_cde_sync_log_started (project_id, started_at)`.

### cde_ui_exclusions — правило исключения листов (порт `ui_exclusions`)

`id` BigInteger PK (autoincrement), `project_id` UUID FK CASCADE, `kind`
String(50), `value` String(100), `created_at` timestamptz NOT NULL
`server_default=now()`, `created_by` String(200). Уникальное ограничение
`uq_cde_ui_exclusions_project (project_id, kind, value)`.
