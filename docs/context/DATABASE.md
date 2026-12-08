# DATABASE.md — схема базы данных

> **Назначение:** описание всех таблиц, полей, связей и индексов.
> **Автогенерация:** в MVP-2 файл обновляется автоматически через
> `sqlacodegen` + GitHub Actions. Пока — вручную.

**Версия:** 1.8
**Обновлено:** 08.12.2026 (волна 1 Гигиены: enum-конвенция `.value` + `values_callable`, метки 4 PG-enum типов переименованы в lowercase, миграция `b7c1e9a4d3f8`)
**СУБД:** PostgreSQL 15+
**ORM:** SQLAlchemy 2.0 async
**Текущая миграция:** `b7c1e9a4d3f8`

---

## 1. Обзор

**Всего таблиц:** 28 (6.14a добавляет `llm_settings`).

| Группа | Таблицы |
|--------|---------|
| Проекты и задачи | projects, tasks, cross_tasks, task_status_history |
| Вводные и цели | premises, goals, goal_premises |
| Решения | decisions, decision_goals, decision_premises, **norms, decision_links, decision_norms** |
| Пользователи | users, executors |
| Импорт | import_logs |
| Универсальные сущности | entity_types, entities |
| LLM | llm_settings |
| Служебные | alembic_version |

**Всего индексов:** 49 (18 PK + 3 UNIQUE + 28 дополнительных).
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
| stage | VARCHAR(10) | NOT NULL, default='PD' | Стадия (EP/PP/PD/RD) |
| client | VARCHAR(300) | nullable | Заказчик |
| contract_number | VARCHAR(100) | nullable | № договора |
| data_security_level | data_security_level | NOT NULL, default='green' | enum green/yellow/red (светофор для LLM) |
| created_at | TIMESTAMPTZ | NOT NULL, default=now() | Создано |
| updated_at | TIMESTAMPTZ | NOT NULL, default=now() | Обновлено |

**Индексы:** `projects_pkey` (PK).

**FK (обратные):** от `tasks`, `cross_tasks`, `entity_types`, `entities`, `import_logs`.

### 2.2. tasks

**Назначение:** задачи проекта (участвуют в матрице смежников).

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id (CASCADE), NOT NULL | Проект |
| title | VARCHAR(500) | NOT NULL | Название |
| description | TEXT | nullable | Описание |
| status | VARCHAR(20) | NOT NULL, default='NOT_STARTED' | Статус |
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
| status | VARCHAR(20) | NOT NULL, default='NOT_STARTED' | Статус |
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
| password_hash | VARCHAR(255) | nullable | Argon2-хеш (NULL — вход по паролю недоступен) |
| telegram_id | BIGINT | UNIQUE, nullable | Telegram ID |
| role | VARCHAR(10) | NOT NULL, default='DESIGNER' | GIP / DESIGNER / OBSERVER |
| is_active | BOOLEAN | NOT NULL, default=true | Активен |
| created_at | TIMESTAMPTZ | NOT NULL | Создано |

**Индексы:** `users_pkey` (PK); `uq_users_email` — частичный уникальный
(`UNIQUE (email) WHERE email IS NOT NULL`, миграция `b3f7c1d94a20`, волна 2).
`password_hash` хранит только Argon2-хеш; пароль в БД и логах не хранится.

### 2.7. import_logs

**Назначение:** логи импорта Excel.

| Поле | Тип | Ограничения | Описание |
|------|-----|-------------|----------|
| id | UUID | PK, default=uuid4 | ID |
| project_id | UUID | FK → projects.id, NOT NULL | Проект |
| filename | VARCHAR(500) | nullable | Имя файла |
| rows_imported | INT | NOT NULL, default=0 | Строк импортировано |
| rows_failed | INT | NOT NULL, default=0 | Строк с ошибками |
| status | VARCHAR(20) | NOT NULL, default='SUCCESS' | SUCCESS / PARTIAL / FAILED |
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

**Текущая версия:** `4a2e7c9f1b63` (add agent_logs, 08.12.2026).

### 2.25. agent_logs

**Назначение:** журнал действий агентов (6.12e; RULES.md §12.5.5, DOMAIN.md §9.2):
кто (агент/пользователь), что, где, с каким результатом и на основе каких данных.

| Поле | Тип | Обяз. | Комментарий |
|---|---|---|---|
| id | UUID | да | PK, `uuid4` в приложении |
| agent_name | str(100) | да | `rfi_agent` (имя агента) |
| actor_user_id | UUID | нет | FK → `users.id` (SET NULL); пользователь, запустивший агента вручную |
| project_id | UUID | нет | FK → `projects.id` (CASCADE); проект-периметр агента |
| action | str(100) | да | `run` / `list_overdue` / `escalate_rfi` / `notify` (gateway, шаг 4.3) |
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

---

## 3. Enum'ы (значения)

**Конвенция (волна 1 Гигиены, M2):**

- Каждая `sa.Enum`-колонка объявляется с `values_callable=lambda e: [x.value for x in e]` —
  в PostgreSQL попадает **значение** члена enum (`plan`), а не его имя (`PLAN`).
- Репозитории пишут `domain.field.value`, читают `EnumClass(model.field)` — обе стороны
  работают с `.value`, поэтому литерал-строка против enum-колонки считается дефектом.
- Строковые колонки-«псевдоenum» (`tasks.status`, `cross_tasks.status`, `import_logs.status`,
  `users.role`, `executors.type`, `documents.lifecycle_status`, `projects.stage`) — это
  `String`, они по-прежнему хранят значения в UPPER_CASE (`NOT_STARTED`, `DESIGNER`, `DRAFT`);
  конвенция `.value` на них не распространяется.

| Enum | Значения | Где используется |
|------|----------|------------------|
| StageType | EP, PP, PD, RD | projects.stage |
| TaskStatus | NOT_STARTED, IN_PROGRESS, REVIEW, REWORK, DONE, CANCELLED | tasks.status |
| CrossTaskStatus | NOT_STARTED, IN_PROGRESS, WAITING_INFO, DONE, OVERDUE | cross_tasks.status |
| ExecutorType | STAFF, CONTRACTOR | executors.type |
| UserRole | GIP, DESIGNER, OBSERVER | users.role |
| ImportStatus | SUCCESS, PARTIAL, FAILED | import_logs.status |
| PremiseCategory | contract, tz, customer_requirement, source_data, norm, npa, bureaucracy, internal | premises.category |
| GoalState | plan, in_progress, achieved, cancelled | goals.state |
| DecisionState | plan, in_progress, accepted, cancelled, replaced | decisions.state |
| ActionState | plan, in_progress, done, overdue, cancelled | actions.state |
| NormType | gost, snip, npa, xml_schema, other | norms.norm_type |
| ChangeStatus | added, removed, changed, unchanged | changes.status |
| DecisionLinkType | sequential, parallel, nested | decision_links.link_type |
| ProjectStandardType | deadline, composition, format | project_standards.type |
| RevisionDecisionType | accepted, accepted_with_frame, remark, rejected, moved, deadline | revision_decisions.decision |
| VerificationStatus | confirmed, not_confirmed, requires_check, no_data | goals.verification_status |
| XMLDocumentStatus | DRAFT, GENERATED, VALIDATED, INVALID, EXPORTED | xml_documents (план) |
| DocumentKind | ПД, РД | домен (value_objects/document.py) |
| DocPartType | ТЧ, ГЧ | домен (value_objects/document.py) |
| LifecycleStatus | DRAFT, IN_REVIEW, NORMOCONTROL, APPROVED, ARCHIVED, ANNULLED, REPLACED | домен (value_objects/document.py) |
| DocumentLinkType | appendix, reference, replaces, version_of | домен (value_objects/document.py) |
| RfiState | open, sent, answered, registered, closed, escalated | tasks.rfi_state |
| LLMProvider | qwen, openai_compatible | llm_settings.provider |
| DataSecurityLevel | green, yellow, red | projects.data_security_level |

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

**Голова:** `4a2e7c9f1b63`.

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