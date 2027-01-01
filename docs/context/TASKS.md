# TASKS.md — статус проекта

> **Назначение:** что сделано / в работе / дальше. Обновляется перед каждым
> новым чатом с ИИ. Помогает понять статус проекта без пересказа.
>
> **Главный документ проекта — `DOMAIN.md`.** TASKS.md — статус.
> Если противоречие между TASKS.md и DOMAIN.md — верен DOMAIN.md.

**Версия:** 2.43
**Обновлено:** 01.01.2027 (ветка `feat/cde-tracker`: этапы 1–8 change `cde-tracker` — CDE-tracker: ядро, источники и синхронизация, API, SPA-раздел, аналитика, план выдачи, экспорт Excel/PDF, документация `API.md` / `DATABASE.md` / `CDE_TRACKER_GUIDE.md`; подробно — §5 «Журнал», запись 01.01.2027)
**Автор:** ГИП, руководитель разработки

---

## Легенда

| Символ | Значение |
|--------|----------|
| ✅ | Сделано |
| 🔄 | В работе |
| ⏳ | Запланировано |
| 🚫 | Заблокировано |
| ❌ | Отменено |

---

## 1. Что сделано (Done)

### Этап 0. Подготовка (сентябрь–октябрь 2026)

- ✅ Регистрация ИП на УСН 6%.
- ✅ ОКВЭД: 62.01, 62.02, 62.09, 63.11.
- ✅ ЭЦП через ФНС.
- ✅ Домен gip-assistant.ru куплен.
- ✅ Customer Development (12+ интервью с ГИПами).
- ✅ Конкурентный анализ.
- ⏳ Товарный знак — в процессе.

### Этап 1. Прототип (октябрь 2026) — ЗАКРЫТ

**Backend:**

- ✅ FastAPI + SQLAlchemy 2.0 async + PostgreSQL 15 + Alembic.
- ✅ 8 таблиц: projects, tasks, cross_tasks, task_status_history,
  executors, users, import_logs, alembic_version.
- ✅ Миграции: f9f9bed0be0f (initial 7 tables), 272f011cf740 (to_section_code).
- ✅ Гексагональная архитектура (domain / application / adapters).
- ✅ 16+ эндпоинтов.
- ✅ Универсальный Excel-парсер (merged cells, автопоиск шапки, serial-даты).
- ✅ 39 тестов pytest.

**Frontend:**

- ✅ React 18 + Vite + TypeScript + shadcn/ui + Tailwind.
- ✅ TanStack Query + React Router + Axios.
- ✅ Импорт Excel.
- ✅ TaskList (500+ задач, фильтры, inline).
- ✅ Матрица смежников (10×10, 14 ячеек, цвета, смена статуса).
- ✅ Страница задач пары.

**Bot:**

- ✅ aiogram 3.x.
- ✅ @gip_assistant_ru_bot.
- ✅ Команды /start, /help, /link, /status.
- ✅ Код ежедневной сводки (не запущен в проде).

**Инфра:**

- ✅ Docker Compose (gip_db на 5555).
- ✅ Nginx-конфиг (черновик).
- ✅ Монорепо: backend/, frontend/, website/, docker/, docs/.

### Уровень 1 (MVP): Универсальные сущности — backend (октябрь 2026) — ЗАКРЫТ

- ✅ Домен: EntityType, Entity.
- ✅ SQLAlchemy-модели: EntityTypeModel, EntityModel (TimestampMixin).
- ✅ Миграция 78ada0d52056 (entity_types + entities + GIN-индекс).
- ✅ DTO: EntityTypeSchema, FieldDefinition, EntityTypeCreate/Read/Update,
  EntityCreate/Read/Update (с AliasChoices для schema).
- ✅ Порты репозиториев (EntityTypeRepository, EntityRepository).
- ✅ Репозитории (SqlAlchemy*) — save через merge.
- ✅ Сервисы: EntityTypeService, EntityService.
- ✅ API: 10 эндпоинтов.
- ✅ DI: EntityTypeServiceDep, EntityServiceDep.
- ✅ 26 unit-тестов pytest.
- ✅ **Итого в проекте: 65 тестов pytest**.

### AI-контекст и документация (октябрь 2026)

- ✅ Дорожная карта 6.4 — в архиве.
- ✅ ТЗ 4.4 — в архиве.
- ✅ `docs/context/CONTEXT.md` — создан (**v2.0** после сессии 6.0).
- ✅ `docs/context/ARCHITECTURE.md` — создан.
- ✅ `docs/context/DATABASE.md` — создан.
- ✅ `docs/context/API.md` — создан.
- ✅ `docs/context/RULES.md` — создан.
- ✅ `docs/context/TASKS.md` — создан (этот файл, v2.0).
- ✅ `docs/README.md` — карта документации (25.10.2026, заменила `docs/context/README.md`).
- ✅ `AGENTS.md` — создан (в корне).
- ✅ GigaCode — установлен и протестирован.
- ✅ **`docs/context/DOMAIN.md` v1.0** — создан в сессии 6.0.

  **GigaCode:**
  - ✅ Плагин установлен в PyCharm.
  - ✅ Project Context → `docs/context/` подключён.
  - ✅ `AGENTS.md` подключён через Rules (apply: always, mode: all).
  - ✅ Auto-Approve — пусто (безопасно).
  - ✅ Протестирован на 5 сценариях.
  - ✅ Вывод: GigaCode заменяет 80% запланированного самописного агента.

### Уровень 1 (MVP): UI конструктора типов — ЗАКРЫТ (12.10.2026)

- ✅ entityApi.ts.
- ✅ useEntityTypes.ts, useEntities.ts.
- ✅ EntityTypeCard.tsx, FieldEditor.tsx, FieldList.tsx.
- ✅ EntityTypesPage.tsx, EntityTypeConstructorPage.tsx.
- ✅ DynamicField.tsx, DynamicTable.tsx, EntitiesPage.tsx.
- ✅ textarea.tsx (shadcn/ui).
- ✅ Интеграция в ProjectPage.tsx.
- ✅ Роутинг в App.tsx (4 маршрута).
- ✅ TypeScript — без ошибок.

### Сессия 5.4a (Frontend API-клиенты и хуки для ГОСТ-документов) — ЗАКРЫТ (16.10.2026)

- ✅ documentEnums.ts — 4 enum-типа.
- ✅ 4 API-клиента: documentTypesApi, documentsApi, documentVersionsApi, documentLinksApi.
- ✅ 4 хуковых файла: useDocumentTypes, useDocuments, useDocumentVersions, useDocumentLinks.
- ✅ TypeScript — без ошибок.
- ✅ **Итого: 22 хука, 5 API-клиентов.**

### Сессия 5.4b-1 (DocumentsPage + DocumentCard) — ЗАКРЫТ (16.10.2026)

- ✅ DocumentCard.tsx.
- ✅ DocumentsPage.tsx (фильтр по lifecycle_status, grid, empty/error/loading).
- ✅ TypeScript — без ошибок.

### Сессия 5.4b-2 (DocumentConstructorPage — форма) — ЗАКРЫТ (16.10.2026)

- ✅ DocumentConstructorPage.tsx (3 карточки).
- ✅ Два payload: create / update (PATCH).
- ✅ Sentinel "__none__".
- ✅ TypeScript — без ошибок.

### Сессия 5.4b-3 (роутинг + секция «Документы» в ProjectPage) — ЗАКРЫТ (16.10.2026)

- ✅ App.tsx — 3 маршрута документов.
- ✅ ProjectPage.tsx — секция «Документы».
- ✅ TypeScript — без ошибок.

### Сессия 5.4c (DocumentVersionsPage + VersionCard + VersionForm) — ЗАКРЫТ (16.10.2026)

- ✅ VersionCard.tsx, VersionForm.tsx, DocumentVersionsPage.tsx.
- ✅ TypeScript — без ошибок.

### Сессия 5.4d (DocumentLinksPage + LinkCard + LinkForm) — ЗАКРЫТ (16.10.2026)

- ✅ LinkCard.tsx, LinkForm.tsx, DocumentLinksPage.tsx.
- ✅ TypeScript — без ошибок.

### Сессия 5.4e (роутинг версий/связей + кнопки на форме) — ЗАКРЫТ (16.10.2026)

- ✅ App.tsx — 2 маршрута (versions, links).
- ✅ DocumentConstructorPage.tsx — кнопки «Версии»/«Связи».
- ✅ TypeScript — без ошибок.
- ✅ **Итого: 5 маршрутов документов, 9 UI-файлов.**

### Уровень 1.5 (ГОСТ-хранение) — ЗАКРЫТ (14–15.10.2026)

**Сессия 5.1 (домен + модели):**
- ✅ Домен: Document, DocumentVersion, DocumentLink, DocumentType.
- ✅ VO: 4 Enum.
- ✅ SQLAlchemy-модели: 4 таблицы.
- ✅ Миграция c719d9b4537e + сиды document_types.
- ✅ Обновление DATABASE.md.

**Сессия 5.2a (порты):**
- ✅ 4 порта репозиториев.
- ✅ Итого портов: 11.

**Сессия 5.2b (DTO):**
- ✅ 4 DTO-файла: 13 Pydantic-классов.

**Сессия 5.2c-1 (репозитории):**
- ✅ 4 SQLAlchemy-репозитория.
- ✅ Enum-маппинг.
- ✅ set_current: два UPDATE в одной транзакции.
- ✅ Итого репозиториев: 11.

**Сессия 5.2c-2 (smoke-тесты маппинга):**
- ✅ 8 smoke-тестов: test_document_mapping.py.
- ✅ Итого тестов pytest: 73.

**Сессия 5.2d (сервисы):**
- ✅ 4 сервиса: DocumentType, Document, DocumentVersion, DocumentLink.
- ✅ Валидации: уникальность кода, existence checks, self-link, same project.
- ✅ Итого сервисов: 8.

**Сессия 5.2e-1 (DI):**
- ✅ 2 __init__.py + dependencies.py.

**Сессия 5.2e-2 (роуты):**
- ✅ 4 роутера: 22 эндпоинта.
- ✅ Порядок: /by-code ПЕРЕД /{id}.
- ✅ Роуты через ServiceDep.

**Сессия 5.2e-3 (регистрация):**
- ✅ Регистрация в main.py.
- ✅ API.md: +22 эндпоинта.
- ✅ Итого эндпоинтов: 39.

**Сессия 5.2f-1 (unit-тесты сервисов, часть 1):**
- ✅ test_document_type_service.py (10 тестов).
- ✅ test_document_service.py (13 тестов).
- ✅ Итого тестов pytest: 96.

**Сессия 5.2f-2 (unit-тесты сервисов, часть 2):**
- ✅ test_document_version_service.py (15 тестов).
- ✅ test_document_link_service.py (11 тестов).
- ✅ Итого тестов pytest: 122.

### Сессия 6.0 (Пересборка ядра продукта) — ЗАКРЫТ (16.10.2026)

- ✅ **`docs/context/DOMAIN.md` v1.0** — онтология ядра.
- ✅ Формула: `вводные + логика = структура управления проектом и методы управления`.
- ✅ Вводные предпосылки: договор, ТЗ, требования Заказчика, ИД, нормы, НПА, гос. бюрократия, внутренние ресурсы.
- ✅ Логика управления: Goal → Decision → Task → Action.
- ✅ Task — группа действий (не уровень между Decision и Action).
- ✅ Постановка задачи и закрытие — тоже Action.
- ✅ RFI — особый Task (причина — нехватка ИД, результат — Document, пополняющий вводные).
- ✅ Norm — внешний норматив, отдельная сущность.
- ✅ Агенты: сроков, RFI, связей, норм, XML. Сотрудники с ролью.
- ✅ LLM — мозг, пассивный. Агенты — руки, активные.
- ✅ Отменены: «6 шаблонов документов», «Реестры» в UI, «вкладки как папки».
- ✅ Ветка `feat/entity-type-templates-domain` — в паузе.

### Сессия 6.1 (уточнение онтологии) — ЗАКРЫТ (16.10.2026)

- ✅ Второй столп: «Система знает вводные → предлагает → ГИП утверждает».
- ✅ Формула ядра: трёхэлементная (вводные + логика + механизм вывода).
- ✅ Механизм вывода двухуровневый: правила (вехи 1–5) + LLM (веха 6).
- ✅ ГИП — редактор, не «кнопка ок».
- ✅ Осторожность предложений: вехи 1–5 — только явное из вводных.
- ✅ DOMAIN.md обновлён до v1.1.
- ✅ HANDOFF.md обновлён.

### Веха 1 — ЗАКРЫТА (17.10.2026)

**Backend (1a–1d):**

- ✅ Домен, модели, миграция.
- ✅ DTO, порты, репозитории.
- ✅ Сервисы + 4 правила вывода.
- ✅ DI + 12 эндпоинтов + 17 тестов роутов.
- ✅ 187 тестов pytest.

**UI (1f):**

- ✅ Загрузка исходников (drop zone → файл → БД).
- ✅ Канвас (React Flow): вводные, цели, связи.
- ✅ Удаление: связей, целей, вводных (с подтверждением).
- ✅ Правила вывода из вводных:
  - Правило 1 (договор) — `date` / `data['deadline']`.
  - Правило 2 (ТЗ) — `name` + `LLM TODO`.
  - Правило 3 (требование) — `name`.
  - Правило 4 (ИД) — `valid_until < today`.
- ✅ 187 тестов backend (зелёные).
- ✅ Frontend build успешен.

---

### 6.8b — ЗАКРЫТ (18.10.2026)

**6.8b-1 (GoalValidatorService):**
- ✅ `GoalValidatorService` — правила 1–6 (§6.1.1).
- ✅ `ValidationResult` / `ValidationEvidence` DTO.
- ✅ `Premise.data_field(name)` хелпер.
- ✅ `PremiseDataField` перенесён в `domain/value_objects/premise_data.py`.
- ✅ 8 тестов. Фикс Rule 4/5 (порядок) + 1 тест.
- ✅ Коммиты: `130c334`, `fe894d0`.

**6.8b-2 (SimilarityMatrixService):**
- ✅ 10 связей (§6.2.1).
- ✅ Поиск разделов: (B) `data["sections"]`, (C) строковые значения `data`.
- ✅ 10 тестов.
- ✅ Коммит: `21880b7`.

**6.8b-3 (ProposalProtocolService + рефактор валидатора):**
- ✅ `GoalValidatorService` → ABC-порт (`domain/ports/goal_validator.py`).
- ✅ `RuleBasedGoalValidator` — реализация.
- ✅ Спека §6.3.1: unanimous / majority / split.
- ✅ `ProposalProtocolService` — свод (§6.3.1).
- ✅ `ProtocolSummary` DTO.
- ✅ 7 тестов.
- ✅ Коммиты: `964579d`, `411932f`.

**Итог:** 219 passed, ruff чисто.

### Волна 1 — Гигиена (M1 + M2) — ЗАКРЫТА (08.12.2026)

- ✅ **M1:** `PremiseDataField` — `@dataclass(frozen=True, slots=True)` (`domain/value_objects/premise_data.py`), Pydantic из `domain/` убран (0 совпадений).
- ✅ **M2:** `values_callable` в 6 колонках (`goals.state`, `decisions.state`, `premises.category`, `actions.state`, `norms.norm_type`, `changes.status`); литерал `"contract"` в `rule_based_goal_validator` заменён на `PremiseCategory.CONTRACT`.
- ✅ Миграция `b7c1e9a4d3f8` — lowercase-метки 4 PG-enum типов; `action_state` / `change_status` уже были lowercase.
- ✅ 520 passed; OpenAPI без изменений. Остаток M2 `decision_links.link_type` закрыт отдельной задачей 08.12.2026 (миграция `d1f3a7c95e42`).

---

### Волна 3 — Слой S3 (M4) + админка LLM (M5) — ЗАКРЫТА (08.12.2026)

- ✅ **M4:** порт `domain/ports/storage_port.py`; адаптеры `adapters/storage/`
  (`local`, `s3` на boto3 + `asyncio.to_thread`), фабрика `build_storage`;
  `STORAGE_BACKEND` в settings/.env.example; `Container.storage_port`.
- ✅ **M4:** миграция `c5a7e2f18d34` — `document_versions.file_path → s3_key`
  (обратима, данные не теряются). Загрузка версии — multipart, ключ/размер/SHA-256
  считает сервер; скачивание — `GET /api/document-versions/{id}/download`
  (`StreamingResponse`). Скрипт переноса — `backend/scripts/migrate_files_to_s3.py`
  (вручную, не вызывается из Alembic/старта).
- ✅ **M5:** `Container.llm_provider` → `RuntimeLLMAdapter` с тремя loader-колбэками;
  7 роутов `/api/admin/llm/*` под `get_current_user`; `AdminLLMPage` +
  `adminLlmApi.ts` + `useAdminLlm.ts`; Bearer-интерсептор в `client.ts`.
- ✅ Тесты: 547 → 591 passed (storage 16, версии 15, админка LLM 13).
  ruff: 193 → 192 (новых замечаний нет).

---

### Зеркало К0: стадия из снимка и признаки задания (`object_type_source`, `origin`) — ЗАКРЫТ (15.12.2026)

Ветка `feat/section-scope-send` (от `main` `901706b`). Контракт спайна ред. 2.5:
§3.1 (снимок и `object_type_source`), §3.2 (`origin`, `assigned_by_label`,
`assigned_at`), §3.4 (СОД побеждает), §8 строки Г4/Г5. Закрыты два известных
дефекта зеркала (запись журнала §5 от 15.12.2026).

- ✅ **Дефект 1 — стадия из снимка применяется.** `pull_sections` (К0-a) пишет
  `project_stage` снимка в `projects.stage` (`PP`/`PD`/`RD`); legacy `P`
  нормализуется в `PD` на границе чтения, как и раньше. Неизвестная стадия
  (в т.ч. исключённая `ЭП`/`EP`) отклоняет снимок **целиком до записи** —
  исход `rejected` (422), не `500` и не подмена на `PD`. Применение стадии
  видно в диагностике применения («стадия проекта применена из снимка СОД:
  PD → RD»), в логе и в ответе роута (`stage`, `stage_changed`).
- ✅ **Дефект 2 — признаки задания разбираются и сохраняются.**
  `object_type_source` (`sod`/`gip`) → `projects.object_type_source`;
  `origin` (`preset`/`manual`/`assigned`) и `assigned_by_label`/`assigned_at`
  → `project_sections`. В перечень `SectionOrigin` добавлено значение
  `assigned`: до этого снимок с разделом, заведённым заданием ГИП, был бы
  отвергнут как «неизвестное значение». «Не сообщили» (`null`/нет поля)
  известные признаки не стирает; `origin` не `assigned` обнуляет спутники
  (снятие признака при ручной правке в СОД, §3.7).
- ✅ **§3.4 соблюдён:** локальная правка стадии, признака типа объекта и
  признаков раздела перекрывается следующим pull (тесты на перекрытие).
- ✅ **Миграция** `8d4b2f7c1a90` (additive, обратимая): два PG-типа
  (`object_type_source`, `section_origin`) + 4 nullable-колонки. Данные не
  заполняются: `NULL` = «СОД признак ещё не сообщал».
- ✅ **Тесты:** +17 в `backend/tests/test_spine_k0_stage_and_traits.py`;
  правки существующих: `test_spine_mirror.py` (стадия теперь применяется —
  тест проверяет оба значения; в тесте возврата из архива `origin` задан
  явно, чтобы счётчик `updated` проверял именно архив),
  `test_spine_k0_routes.py` (в ответе `object_type_source`/`stage`, UUID нет),
  `spine_test_utils.k0_sections_body` (+`object_type_source`).

### Долг №2: рассинхрон «тип поля ↔ перечисление» — ЗАКРЫТ (12.12.2026)

Ветка `fix/gip-enum-mismatch` (от `main` `d3fe7c8`). Четыре колонки были
`VARCHAR`, хотя домен и DTO уже типизированы перечислениями; неизвестное
значение из БД доезжало до Pydantic-валидации схемы ответа и давало `500`
вместо внятного отказа.

- ✅ **Тип колонки = перечисление.** `tasks.status` → `Enum(TaskStatus,
  name="task_status", create_type=False)`, `projects.stage` →
  `Enum(StageType, name="stage_type", …)`, `cross_tasks.status` →
  `Enum(CrossTaskStatus, name="cross_task_status", …)`,
  `import_logs.status` → `Enum(ImportStatus, name="import_status", …)` —
  по правилу `AGENTS.md` (`values_callable`, `create_type=False`).
  Длины, `NOT NULL`, индексы (`idx_tasks_status`) и контракт API не менялись
  (`StrEnum` и раньше сериализовался в `.value`).
- ✅ **Миграция** `848492512dbf` (голова `8d4b2f7c1a90` → `848492512dbf`):
  `CREATE TYPE` ×4 + `ALTER COLUMN … USING <col>::text::<type>`.
  `USING` без подстановок: строка вне перечня валит миграцию громко, а не
  правится молча (решение Д2). Проверено `upgrade` → `downgrade -1` →
  `upgrade head` → `alembic check` («No new upgrade operations»); данные
  round-trip проверены на живой БД (`IN_PROGRESS`/`WAITING_INFO`/`PARTIAL`/`RD`
  сохраняются при откате в `VARCHAR` и возврате), после проверки строки
  удалены — база снова пуста, как и была.
- ✅ **Неизвестное значение — отказ, а не `500`.** На чтении: новый
  `enum_from_db` + `UnknownEnumValueError(DomainDataError)` (по образцу
  `stage_from_db`) в `task_mapping`, `cross_task_repo`, `import_log_repo`;
  обработчик в `adapters/api/errors.py` отдаёт `409` с `reason=
  unknown_enum_value` и безопасным текстом (значение чистится
  `safe_stage_code`, полный текст — только в лог). `projects.stage`
  по-прежнему `UnknownStageError` → `409 unknown_stage`. На записи:
  неизвестное значение в теле запроса отвергает валидация DTO — `422`.
- ✅ **Тесты:** `backend/tests/test_enum_mismatch.py` — **26** (метаданные
  четырёх колонок; отказ по каждому из четырёх полей; `409` + `reason` по
  каждому; `422` на трёх писабельных полях). Правка фикстур:
  `test_task_rfi_mapping.py` — двум `TaskModel` добавлен обязательный
  `status="NOT_STARTED"` (конструировались без `NOT NULL`-колонки).
  `pytest backend/tests/ -q` — **1647 passed**, 0 failed; `ruff check backend/` —
  23 ошибки (baseline до правки 23, дельта 0 — pre-existing долг вне пакета).
- ℹ️ `users.role`, `executors.type`, `documents.lifecycle_status`,
  `release_stages.stage` остались `VARCHAR` — вне долга №2.
- ✅ **Правки по вердикту аудита пакета «долг №2»** (`docs/audit/2026-12-15-gip-enum-mismatch.md`,
  CHANGES REQUIRED: B-1, M-1…M-3, m-1…m-4, i-1…i-5), ветка `fix/gip-enum-mismatch`:
  - **B-1:** `matrix_service._aggregate_status` больше не возвращает
    `CrossTaskStatus.REWORK` (такого члена нет — было `500` на задаче на
    доработке). `TaskStatus.REWORK` агрегируется как незавершённая задача:
    `IN_PROGRESS`, при просроченном сроке — `OVERDUE` (просрочка проверяется
    раньше, порядок проверок прежний). Докстрока переписана. Два теста:
    полнота отображения всех `TaskStatus` и приоритет просрочки. i-4: сравнения
    с литералами `"DONE"`/`"REWORK"` → члены `TaskStatus`.
  - **M-3 (решение владельца):** единая политика терпимого чтения —
    `enums.status_from_db` → `(status, status_raw)` для `tasks.status`,
    `cross_tasks.status`, `import_logs.status` (как `stage_raw` у
    `projects.stage`); применено во всех потребителях (список/карточка, сводка
    матрицы, просрочка, отчётная строка ячейки), защитный тест на каждом
    (`backend/tests/test_status_tolerance.py`). Запись строки с нераспознанным
    статусом — `enums.status_for_write` → `409 unknown_enum_value` со строкой и
    значением. Фильтр `?status=` такие строки не показывает, общий список —
    показывает.
  - **M-3, миграция:** шаг 0 в `848492512dbf` — `DROP NOT NULL` → нормализация
    (`cross_tasks.status` `REWORK` → `IN_PROGRESS`, остальное нераспознанное →
    `NULL`) → `CREATE TYPE` → `USING`. Числа до/после на dev-базе
    `gip_assistant` (15.12.2026): `tasks` 0/0, `projects` 0/0, `cross_tasks` 0/0,
    `import_logs` 0/0; логика проверена на живой БД в откатанной транзакции
    (`REWORK`→`IN_PROGRESS`, `GARBAGE`→`NULL`). `upgrade` → `downgrade` →
    `upgrade head`, голова одна — `848492512dbf`.
  - **SC (scope creep), перечислено явно** (аудит повторной проверки, §5.3):
    кроме правок по вердикту пакет содержал и содержит —
    1. **Починку латентного `500`** роута `GET /api/cross-tasks/{id}/tasks`:
       `CrossTaskTaskRead` собирался без обязательного `is_complex`, ответ
       падал валидацией схемы (`fix(tasks): is_complex в CrossTaskTaskRead`);
    2. **Новый фильтр `?status=`** в `GET /api/tasks` (и в списке задач
       проекта) — третья часть политики M-3: строка с нераспознанным статусом
       в фильтр не попадает, но в общем списке видна;
    3. **Правки пяти файлов фронта** из-за nullable-статуса: `matrixApi.ts`,
       `tasksApi.ts`, `matrix/MatrixCell.tsx`, `TaskList.tsx`,
       `CrossTaskTasksPage.tsx` — `status` в типах `T | null`, показ
       «Неизвестный статус (<код>)» вместо пустой клетки; фронт-тестов в
       проекте нет, покрытие — `tsc --noEmit` + `npm run build`.
  - **M-1:** `DATABASE.md:39` «Текущая миграция» → `848492512dbf`.
    **M-2:** тест-привязка `_COLUMNS` миграции ↔ доменные перечисления ↔ имя
    типа колонки (рассинхрон ломает прогон, а не рантайм).
  - **MINOR/INFO:** m-1 (один блок версий в шапке `DATABASE.md`), m-2
    (`unknown_enum_value` в `API.md`), m-3 (`reason` в fallback-ветке
    обработчика `409`), m-4 (стиль ruff в новой миграции), i-3 (операционный
    рецепт в `DATABASE.md`), i-5 (члены перечислений в тестах вместо строк).
  - **Прогоны (после правок второго вердикта):** `pytest backend/tests/ -q` —
    **1673 passed**, 0 failed (1670 до этого шага + 3 теста шага 0 миграции);
    `ruff check backend/` — 23 ошибки (baseline 23, дельта 0); `alembic heads` —
    одна голова; frontend `tsc --noEmit` + `npm run build` — зелёные.
  - **Правки по ВТОРОМУ вердикту аудита** (CHANGES REQUIRED: N-1; MAJOR N-2;
    MINOR/INFO N-3…N-8), ветка `fix/gip-enum-mismatch`:
    - **N-1 (BLOCKER):** в `848492512dbf` блоки переставлены —
      `_drop_not_null()` → `_normalize_values()` → `CREATE TYPE` → `USING`.
      Прежний порядок делал `UPDATE ... SET col = NULL` на ещё `NOT NULL`
      колонке: PostgreSQL проверяет `NOT NULL` на каждой обновляемой строке,
      миграция падала бы `NotNullViolationError` на первой строке вне перечня
      (на пустых таблицах невидимо).
    - **N-2 (MAJOR):** новый `backend/tests/test_migration_step0.py` (маркер
      `requires_db`): в откатываемой транзакции на scratch-схеме проигрывается
      весь новый порядок на `NOT NULL`-таблице с тремя строками-мусором
      (`REWORK`→`IN_PROGRESS`, `GARBAGE`→`NULL`, валидное — без изменений);
      отдельный тест требует падения `NOT NULL` на прежнем порядке; третий —
      детерминированная привязка порядка в исходнике `upgrade()`.
    - **N-3:** испорченный комментарий `(\x1bnums.status_for_write)` (лишний
      ESC-символ и потерянная `e`) → `` (`enums.status_for_write`) `` в
      `models/import_log.py:35` и `models/task.py:70`.
    - **N-4:** шапка `DATABASE.md:25` «Обновлено: 12.12.2026» → 15.12.2026.
    - **N-5:** `enums.status_from_db` больше не гасит маркер: значение целиком
      из управляющих/bidi-символов даёт `status_raw=UNSAFE_VALUE_MARKER` (`?`),
      а не `null`; `NULL` в колонке по-прежнему даёт `(None, None)`.
    - **N-6:** в читающих DTO (`TaskRead`, `CrossTaskTaskRead`, `CrossTaskRead`,
      `ImportLogRead`, `RfiRead`) у `status`/`status_raw` убрано `= None`:
      поле обязано присутствовать, значение может быть `null`.
    - **N-7:** мёртвые `# noqa: S608` в миграции убраны, безопасность
      подстановки объяснена комментарием (метки — константы модуля; правило в
      конфигурации ruff не включено, каталог `alembic/versions` исключён).
    - **N-8:** в `DATABASE.md` зафиксировано: `NOT NULL` снят осознанно,
      инвариант «статус не `NULL`» держит код, не БД.
    - **Синхронизация доков:** `DATABASE.md:1080-1099` — описание порядка и
      операционный рецепт (добавлен шаг 0а `DROP NOT NULL` перед обнулением).

### Фронтенд-редизайн по ТЗ/Спеке фронтенда — шаги 1–8 (18.12.2026, ветка `feat/frontend-design-system`) — НА ПРИЁМКЕ

Реализация — 31 коммит, диапазон `9debf3d..af31b3c` (базис `main@9debf3d`);
документация шага 8 — коммит `docs(frontend): ТЗ и Спека 1.0, UX_GUIDE, стек и синхронизация контекста (шаг 8 Спеки)`.
Пуш и мерж в `main` **не выполнялись**.

| ✅ | Сделано | Где |
|---|---|---|
| ✅ | Шаг 1–2: токены СОД, Tailwind 3.4, Geist, `lang="ru"`/title, словарь ролей | `frontend/src/index.css`, `tailwind.config.js`, `index.html`, `src/main.tsx`, `src/api/authDictionary.ts`; `18cbc0e`, `5a1320f` |
| ✅ | Шаг 3: примитивы под v3.4 + skeleton/toast/dropdown-menu/popover/tooltip/tabs/sheet/form, `cn` → `@/lib/utils` | `frontend/src/components/ui/*`; `053f841`, `19dff15`, `bebd50b` |
| ✅ | Шаг 4: оболочка — хедер 48px, лента разделов, skip-link, live-регион, 404, провайдеры | `Layout.tsx`, `ProjectSectionNav.tsx`, `App.tsx`, `NotFoundPage.tsx`; `cc17630`, `37c948c` |
| ✅ | Шаг 5: ядро экранов (проекты, хаб, вводные, цели, задачи/действия, RFI) — статусы, состояния, RHF+zod, подтверждения, тосты, ролевой гейт | `fc2c31a`, `b7a35b2`, `cdcb6ea`, `b4bd368`, `0488f45`, `838acb1`; ревью — `frontend-step5-review.md`, исправления `3e8fc02`, `3d5ab32`, `2b68440`, `ce1d8b1` |
| ✅ | Шаг 6: документы/ревизии, решения, нормы/результаты/стандарты, матрица/импорт/исходники, сущности, релиз-этап/спайн, админка/вход, канвас/таймлайн | `ec472d8`, `069eb43`, `9e6e4d1`, `b375821`, `1458307`, `9425fde`, `806008d`, `1214d73`, `16e5207`, `f3fbd92` |
| ✅ | Шаг 7: демо-маршруты за `VITE_ENABLE_DEMO_ROUTES` (по умолчанию off) | `App.tsx`, `frontend/.env.example`; `af31b3c` |
| ✅ | Шаг 8: документация — ТЗ 1.0, Спека 1.0, `UX_GUIDE.md`, версии стека, синхронизация `TASKS`/`CONTEXT`/`README`, дополнение отчёта | `docs/*`, `AGENTS.md`; коммит шага 8 |
| ✅ | Проверки на `af31b3c` (перепроверено 18.12.2026): `npm run build` — успешно, `npm test` — 10/10, `npm run lint` — 0 ошибок / 12 предупреждений; греп-гейт §3.2.2 — совпадения только в трёх демо-страницах | `frontend/`, worklog `frontend-step8-worklog.md` |
| ⏳ | Открытые пункты: ленивые маршруты/бюджет чанка (Спека §8.1; чанк 1 720 КБ), `shadcn`/`cn` в зависимостях (Р-12), тёмная тема (В-6) | `docs/specs/FRONTEND_SPEC_ред1.0.md` §1.5, §8.1 |
| ⏳ | Приёмка пакета (вердикт по диапазону `9debf3d..` после шага 8), затем пуш/мерж — владелец | — |



---

- ✅ **Волна 2.6 (25.12.2026, `feat/agent-builder-integration`):** общие фикстуры К7 `backend/tests/fixtures/k7/` (19 JSON + `manifest.json` SHA-256, копия `agent_builder/contracts/k7/` СОД) и `test_agent_builder_k7_contract.py` (16, негативная самопроверка); сквозной сценарий `test_agent_builder_contract_flow.py` (3: графы → запуск с `context`/`actor_external_id` → события `after_seq` → `resume approve` → `succeeded`, без прямых вызовов СОД из фронтенда); страж `test_agent_builder_secret_guard.py` (бандл `frontend/dist/assets` + ответы BFF, self-check); `docs/AGENT_BUILDER_INTEGRATION.md` §8 (выкатка/откат/smoke), README, `CONTEXT.md` (17), `DATABASE.md` (`b1c2d3e4f5a6`, к БД не применялась); tasks.md 7.1–7.8 → `[x]`, 44/44, `openspec validate` — valid. Проверки: pytest 277 passed / 2 skipped (skip — env-значения стража; с канарейкой 5 passed), `npm test` 159 + 54, Playwright 1 passed, `npm run build` OK, ruff OK. Пуш не выполнялся.
- ✅ **Фиксы по финальному ревью этапа 2 (25.12.2026, `feat/agent-builder-integration`):** (F-1 BLOCKER) `graph` — целое число сквозным образом: DTO `AgentBuilderRunCreateRequest.graph: int | None` (ge=1, `bool` отвергается), порт `AgentBuilderRunRequest.graph: int | None` + `to_dict()` приводит пару `graph/version` к `int`; фронтенд `AgentRunLauncher`/`agentBuilderAdapter.createRun` шлют номер графа числом (устаревшая строка `"9"` из DTO приводится Pydantic к `9`, нечисловая → 422 BFF); контрактный тест на оба селектора (типы/форма как в фикстуре СОД К7), flow-тест BFF→мок СОД для пары `graph+version`, e2e-мок и Vitest исправлены на число. (F-2 MAJOR) `Idempotency-Key` редактора мемоизируется в `agentBuilderAdapter` по отпечатку действия `(projectId, graph, version, канонический input)`: повтор после таймаута/ошибки и двойной клик — тот же ключ (одновременный вызов — один POST), изменённый запрос — новый ключ, успешный ответ (201/повторный 200) закрывает действие. MINOR/INFO из ревью оставлены принятыми наблюдениями, не менялись. Документация: `docs/AGENT_BUILDER_INTEGRATION.md` (типы селектора, идемпотентность редактора).

- ✅ **Приёмочный аудит этапа 2 (`gip-agent-builder-integration`, дата аудита 26.12.2026, внешний аудитор) — APPROVE, приёмка:** 0 BLOCKER, 0 MAJOR, 2 MINOR (F-1, F-2), 6 INFO (F-3…F-6); обязательных исправлений до приёмки нет. Протокол сохранён побайтово: [`docs/audit/2026-12-26-gip-agent-builder-integration.md`](audit/2026-12-26-gip-agent-builder-integration.md) (SHA-256 копии = SHA-256 исходника). Диапазоны: СОД `5be607d..deeab40` (`feat/agent-builder-k7`, 14 коммитов), ГИП `f0cf254..08be2be` (`feat/agent-builder-integration`, 15 коммитов); OpenSpec change `gip-agent-builder-integration`. Пуш на момент аудита: `origin/feat/agent-builder-integration = 08be2be`, `origin/feat/agent-builder-k7 = deeab40`; merge в main, деплой и миграции прода не выполнялись. Принятые находки F-1…F-6 — в бэклог (подробно — §5 «Журнал», запись 26.12.2026); код не менялся.
- ✅ **Необязательные находки аудита этапа 2 закрыты (26.12.2026, `feat/agent-builder-integration` + СОД `feat/agent-builder-k7`):** F-1 — `GraphEditor.tsx` 803 → 780 строк (новый `src/canvas/flowView.ts`, 93 строки), tarball перепакован (sha256 `573288CF…A59`, 67 917 байт, идентичен в обоих vendor), lock/integrity обновлены в обоих репо; F-2 — спека ГИП синхронизирована (`GET templates/` — только глобальные встроенные шаблоны; шаблоны своей компании вне объёма v1), К7 §3/§3.1 + журнал (ред. 1.3); F-3 — К7 §5.1 фиксирует фактический порядок `POST runs/` (разбор тела/схема → хеш/идемпотентность); F-6а — gateway при `IntegrityError` гонки `Idempotency-Key` откатывает SAVEPOINT, перечитывает запись и отвечает replay (тесты create/update/другое тело → 409). Коммиты: ГИП `c5ff43a`, `2aee4d6`, `ba8443c` + docs; СОД `8296dbb` + docs. F-4, F-5, F-6б–з остаются в бэклоге (принятые наблюдения). Подробно — §5 «Журнал», запись 26.12.2026.

- ✅ **Лента разделов проекта без горизонтального скролла, памятка «Как создать агента: 5 шагов», инструкция и раздел о независимости/синхронизации (26.12.2026, ветка `fix/project-tabs-overflow`):** `ProjectSectionNav.tsx` — подписи «Упр. решения»/«Задачи», контейнер `flex flex-wrap gap-0.5` без `overflow-x-auto overflow-y-hidden`, пункты `h-7 px-2 text-[13px]`, удалены `ref`/`scrollIntoView`; активная подсветка и скрытие «Агенты» при `availability===false` сохранены. `AgentBuilderGuide.tsx` — сворачиваемая памятка (нативный `<details open>`, 5 шагов + фраза про общее хранилище СОД) в `AgentWorkspacePage`. Документы: `docs/AGENT_BUILDER_GUIDE.md`, `docs/AGENT_BUILDER_INTEGRATION.md` §10, `docs/UX_GUIDE.md` §5.3, `CONTEXT.md` (2.25). Тесты: `project-section-nav.test.tsx` (3) + `workspace.test.tsx` (+1); `npm test` — `node --test` 159 + Vitest 65 (8 файлов); `npm run test:e2e` — 1 passed (в существующем сценарии проверки ленты в Chromium: 1280 px — 1 строка, 900 px — перенос, без горизонтального скролла); `lint` 0 errors / 13 warnings, `build` OK. Подробно — §5 «Журнал». Прод не трогался.
- ✅ **Синхронизация `docs/AGENT_BUILDER_GUIDE.md` и `docs/AGENT_BUILDER_INTEGRATION.md` с моделью компании (27.12.2026, `main`):** модель для всех ИИ и графов — из настроек компании СОД (`/ai/settings/`, `CompanyAISettings`), Cloud.ru `GigaChat/GigaChat-4-708B-A41` через `openai_compatible` (ключ Cloud.ru задан в настройках компании), `base_url` `https://foundation-models.api.cloud.ru/v1`, резервная — `GigaChat-2-Max`; модель в узле графа/шаблоне/политике должности (primary/fallback) игнорируется; в `LLMCallLog` провайдер `openai-compatible`, модель ответа `GigaChat-4-708B-A41B:4.0.17.11`; тарифы — 10 пилотных нулевых записей в `AI_LLM_PRICE_TABLE` (в т.ч. `openai-compatible/GigaChat/GigaChat-4-708B-A41` и `…/GigaChat-4-708B-A41B:4.0.17.11`), `cost_unknown` при лимите стоимости — только в контуре координатора `SkillRun`; лимиты должности 150.00 / 1800 с / 3 (`parallel_tasks` рантаймом не применяется), действует более строгий из лимитов графа и должности; выдачи — 304 = 300 active + 4 pending (260 пилотных активных v2; старые 6 навыков и 44 выдачи сохранены: 40 active + 4 pending); пилот ≠ экспертная аттестация. Коммит `docs(agent-builder): синхронизировать гайд и интеграцию с моделью компании Cloud.ru GigaChat-4 и тарифами (27.12.2026)`, пуш в `origin/main` — обычный (без force), хеш — в отчёте оркестратору; код/миграции/фронтенд/прод не менялись.
- ✅ **CDE-tracker (change `cde-tracker`, ветка `feat/cde-tracker`, этапы 1–8, 01.01.2027):** порт vitro-tracker в ГИП-Ассистент (решения Q1–Q6, `b6f3af0`, коммиты `046ea2c..73c825f`, 12 коммитов). **Ядро и БД:** `vitro_core` без Streamlit (`sheets`, `text_utils`, `time_utils`, `workdays`, `disciplines`, `xlsx_builder`, `pdf_builder`, `plan_core`, `kit_status_export`), `DataCatalogService` — единый источник активных замечаний (`holder`, бакеты, `category_flag`), «Закрыто»/«Выполнено» раздельно; 10 таблиц `cde_*` (миграция `c9e1a7b3d542`, `project_id` FK → `projects.id` CASCADE, к реальной БД не применялась). **Источники и синхронизация:** `VitroSharePointAdapter` (прежние подключения Витрокада, read-only), `StreamCadAdapter` (контракт СОД, contract-тесты на JSON-моках), `CdeSyncService` (инкрементально/полно), APScheduler (`CDE_SYNC_ENABLED`/`CDE_SYNC_CRON`/`CDE_SYNC_PROJECT_IDS`), ручной запуск из «Управления», журнал `cde_sync_log`; импорт `data/vitro.db` (этап 3.4). **API `/api/cde/*`** (24 маршрута под `AUTH_GUARDED`+`ROLE_GUARD`, `OBSERVER` — только чтение): `meta`, синхронизация и журнал, реестр замечаний (каскадные фильтры, поиск с гомоглифами, серверные пагинация/сортировка), справочники, аналитика (сводка 5 секций, динамика, авторы, сроки), категории с optimistic lock (409), план выдачи (обзор, листы, выгрузка, шаблоны, загрузка ведомостей, сроки, очистка, журнал загрузок, «Обновить статусы»), экспорт (замечания, сводка, аналитика — Excel/PDF; форматированный XLSX `xlsx_builder`; ошибки генерации → 400 без traceback). **Frontend:** раздел `/projects/:id/cde` (7 вкладок, фильтр-бар, URL-состояние, сортировка и виртуализация реестра на `@tanstack/react-table`, кнопки экспорта Excel/PDF на вкладках и «Форматированный отчёт» в шапке, вкладка «План выдачи», 409 категории → тост и перечитывание, наблюдатель read-only). **Документация:** `docs/context/API.md` (раздел «CDE-tracker»), `docs/context/DATABASE.md` §2.51, `docs/CDE_TRACKER_GUIDE.md`, `docs/README.md`, `CONTEXT.md` 2.27, `openspec/changes/cde-tracker/tasks.md` (закрыты 1–3, 4.1–4.4, 5, 6.1–6.2, 7, 8). **Проверки:** pytest 398 passed / 4 skipped (CDE + сторожевые/матрица ролей), ruff по изменённым файлам 0; frontend `tsc -b`/`npm run build` OK, `lint` 0 ошибок (16 предупреждений), `node --test` 179, Vitest 74. **Открыто:** этап 9 «Миграция и отсечка» (9.1 пилот/чек-лист, 9.2 остановка Windows Task Scheduler на проде, 9.3 `StreamCadAdapter` при доступном API СОД, 9.4 Streamlit read-only и архивация change); e2e-замер 68k и e2e двух сессий не запускались; миграция к БД не применялась; пуш и мерж в `main` не выполнялись.

## 2. В работе (In Progress)

**18.12.2026 — фронтенд-редизайн (ветка `feat/frontend-design-system`, head `af31b3c`): шаги 1–8 Спеки закрыты, пакет НА ПРИЁМКЕ.** Реализовано (шаги 1–7) и задокументировано (шаг 8: ТЗ/Спека 1.0, `UX_GUIDE.md`, стек, синхронизация контекста). Пуш и мерж в `main` не выполнялись. Открыто: ленивые маршруты/бюджет чанка, `shadcn`/`cn` в `package.json`, тёмная тема. Ждёт приёмочного вердикта и решения владельца о пуше/мерже.

**15.12.2026 — пакет Г9 (`section_scope` в К2: область этапа уходит в СОД), ветка
`feat/section-scope-send` — сделано в коде.**

- ✅ **Отправка области (П5, §5.2.1, §8 Г9).** `ReleaseStage.section_codes`
  впервые уходит в СОД полем `section_scope: string[]` — кодами без
  наименований; схема К2 переименована `k2-frame-v1` → **`k2-stage-v1`** (имя
  контракта ред. 2.5, согласовано с пакетом С4), путь
  `/projects/{code}/release-stage/sync/` и scope `release-stage:sync` прежние.
- ✅ **Правила груза:** `[]` **не отправляется никогда** (поля нет); «все
  разделы» = поле отсутствует (`null` тоже не отправляем); непустой список
  уходит как есть с дедупликацией и `trim`; дефект «все коды пусты» → `400` до
  сети (молча расширять область до «всех разделов» нельзя).
- ✅ **Разбор `409` (§5.2.1, §7.1).** Причин у одного кода несколько, и тексты
  разные: `state_conflict` + `details.unknown_section_codes` → `409` с
  человеческим текстом «СОД не нашёл в составе разделы из области этапа —
  обновите состав (К0-a) и повторите отправку» и полным списком кодов;
  `details.reason="external_id_object_mismatch"` → `409` с честным «идентификатор
  занят другой записью, состав тут не поможет»; `state_conflict` без
  распознанного `reason` → общий честный текст «причина не детализирована».
  **не** очередь и **не** «сбой сети». Остальные `409` (в первую очередь
  `idempotency_conflict`, §5.5), `422`, `403`, `404` — прежнее поведение.
- ✅ **Груз К2 полон по §5.2:** обязательные поля (включая `status` —
  `plan`/`in_progress`/`accepted`/`closed`/`cancelled`) и плановые границы;
  фактическая рамка (`actual_start_date`/`actual_end_date`) — необязательными
  полями. Без `status` приёмная сторона отвечала `422 payload_rejected` на любой
  К2 (аудит Г9, M3).
- ✅ **UI:** карточка «Область этапа» на странице этапа (`SectionScopeCard`) —
  область показана как ограничение, пустая область объяснена как «все разделы,
  поле не отправляется»; отказ по К2 выводится сообщением СОД (список кодов уже
  в тексте, второй раз не дописывается) в отдельном предупреждении, а не
  «ошибкой запроса» и не в канале успеха.
- ✅ **Файлы:** новый `backend/src/domain/value_objects/release_stage_scope.py`,
  правки `domain/services/spine_sync_service.py`, `domain/value_objects/spine.py`
  (`K2PushResult` += `outcome`/`message`/`unknown_section_codes`),
  `application/dto/management_decision.py` (`SpineSyncResult`), 
  `adapters/api/routes/spine.py`, `frontend/src/api/releaseStageApi.ts`,
  `frontend/src/pages/ReleaseStagePage.tsx`,
  `frontend/src/components/ManagementDecisionPanel.tsx`.
- ✅ **Тесты:** +17 (пакет Г9 — +14: 11 сервисных в
  `backend/tests/test_release_stage_section_scope.py` (`[]` не уходит;
  `null`/отсутствие; список с дедупликацией; состав груза §5.2 со `status`;
  три причины `409` разными текстами; `idempotency_conflict`/`422` — прежнее
  поведение) и 3 роут-кейса в `backend/tests/test_release_stage_scope_route.py`,
  плюс +3 кейса второго пути К2 там же — по вердикту аудита Г9). Существующие
  тесты не удалялись и не ослаблялись.
- ⏳ **Не входило (следующий пакет):** Г10 — разбор отчёта о покрытии в К3
  (`coverage_applied`, `section_scope` эхо, `section_coverage[]`,
  `uncovered_sections[]`, `out_of_scope_waves`).

**15.12.2026 — пакет Г11 (задание сверху в СОД), ветка `feat/assignment-send` — сделано в коде.**

- ✅ Исходящий поток ГИП → СОД по §3.7: `SpineAssignmentService`, схема
  `k6-assignment-v1`, путь `/projects/{code}/assignments/sync/`, scope
  `project:assign`, `external_id` = `gip-assign-<hex16>`, один объект за вызов.
- ✅ Роут `POST /api/spine/projects/{project_code}/assignments` + миграция
  `f3c4d5e6a7b8` (`spine_contract += 'K6'`).
- ✅ Разбор ответов: `applied`/`duplicate` — успех, `409 value_already_set` —
  расхождение (не сбой), `422`/`403`/`404`/`503` — человеческим текстом.
- ✅ UI: панель «Задать в СОД (исключение)» на странице проекта.
- ✅ **Правки по вердикту аудита Г11 (14.12.2026, тот же пакет, отдельный
  коммит):** момент решения и груз фиксируются один раз (spine_assignment,
  ревизия `7c1d9e3a5b02`) — повтор без изменения намерения даёт `duplicate`, а
  не `409`; два вида `409` различаются (`value_already_set`/
  `idempotency_conflict`) и объясняются человеку по-разному; повтор гасится
  только доказанным `applied`/`duplicate` (тихий успех на непонятном `2xx`n  исключён). Подробности — журнал §5, запись 15.12.2026 (правки по аудиту).
- ✅ `npm run build` прогнан 15.12.2026 после правок фронтенда — зелёный
  (`tsc -b` + `vite build`, 2968 модулей).

**13.12.2026 — стадии ПП/ПД/РД (контракт ред. 2.3), сторона ГИП — сделано в коде.**

- ✅ **Перечень стадий** `StageType`: `EP` удалён, `PP` = «Предпроектная
  проработка», перечень `PP`/`PD`/`RD` один-к-одному со СОД. Подробности —
  журнал §5, запись 13.12.2026.
- ✅ **ПП-пресет** `PP_PRESET_5` (5 кодов: `ПЗ`, `ПЗУ`, `АР`, `КР`, `ИОС`) и
  `preset_for_stage()` по трём стадиям; локальная копия зеркала (решение Д4).
- ✅ **Терпимое чтение стадии** (решение Д2): неизвестное значение из БД —
  409 с фактическим значением и объектом, не 500 и не подмена на `PD`.
- ✅ **Legacy `P` от СОД** принимается как `PD` на границе чтения (К0-a
  `project_stage`, К0-b `stage`); в БД не пишется, в СОД не отправляется.
- ✅ **Применение стадии к проекту — сделано 15.12.2026** (было дефектом §5 п. 4
  передачи: `project_stage` из К0-a только разбирался). Стадия из снимка
  применяется к `projects.stage`; неизвестная по-прежнему отклоняет снимок
  целиком. Подробности — §1, запись «Зеркало К0: стадия из снимка и признаки
  задания» и журнал §5, запись 15.12.2026.
- ✅ **Фронтенд обновлён в этом же пакете (было описано неверно, правка по
  вердикту аудита Г12, M2):** изменены `frontend/src/api/releaseStageApi.ts`
  (`"PP" | "PD" | "RD"`), `frontend/src/api/spineDictionary.ts`
  (`STAGE_TYPE_LABELS` — без `EP`, метка `PP` = «Предпроектная проработка»),
  `frontend/src/pages/ProjectPage.tsx`, `frontend/src/pages/ProjectsPage.tsx`.
  `EP` в `frontend/src` не осталось (`git grep 'EP' -- frontend/src` — пусто).
- ⚠️ **`npm run build` после сужения union-типа `StageType` НЕ проверялся.**
  Заявление «сборка зелёная (фронтенд не менялся)» относилось к прошлому шагу
  и к этому пакету не относится. Прогон `npm run build` — следующий шаг, до
  приёмки фронтенда (M2/M4 аудита Г12).

**11.12.2026 — контракт спайна ред. 2.1, сторона ГИП: Г4/Г5 сделаны, Г1/Г2 — сделаны 15.12.2026, Г3 — отменён.**

- ✅ **Г4** `projects.object_type` (зеркало СОД), **Г5** `pull_sections`/`pull_presets`.
  Подробности — журнал §5.
- ✅ **Г1 сделан 15.12.2026 (уточнено по вердикту аудита 15.12.2026):** пресеты
  `section_presets.py` — **построчное зеркало** пресетов СОД по паре
  `(stage, object_type)`, как снимок К0-b: ПП — **11 строк** (5 кодов + 6
  подразделов ИОС), ПД нелинейного типа — **19** (13 кодов + 6 подразделов),
  ПД линейного — 10, РД — 10/11/2; точка входа `preset_for(stage, object_type)`.
  Кодов верхнего уровня вне словаря СОД в пресетах нет, строки подразделов
  выводятся из справочника подразделов СОД — инвариант §3.3.1 проверяется при
  импорте (по родителю для подразделов) и тестом
  `test_section_presets_mirror.py`. В `project_sections` пишутся 13/5 строк
  верхнего уровня: колонки `parent_code` в таблице нет до шага Г5, строки
  подразделов приходят снимком К0-a. Подробности — журнал §5, записи 15.12.2026.
- ✅ **Г2 сделан 15.12.2026:** локальная правка пресета запрещена — гвард
  `_assert_presets_are_sod_subsets()` (RuntimeError при коде вне справочника
  стадии, неплотном порядке, дублях, а также при редактированном наименовании
  подраздела, его пропуске или чужом `parent_code`), неизменяемые
  `MappingProxyType`/кортежи, удалено утверждение о совпадении кодов. Прежний
  `PD_PRESET_19` (19 кодов с legacy-обозначениями) заменён набором СОД;
  константы переименованы в `PD_PRESET_NONLINEAR_19` / `PP_PRESET_11`, чтобы не
  путать их с legacy-набором того же размера.
- ❌ **Г3 (перенос кодов `project_sections` в данных) — отменён** решением
  владельца 14.12.2026: «старые данные ГИП не интересуют, СОД — источник
  истины, составы проекта и комплектов РД не должны отличаться», «никаких
  архивов не делай, базу новую накатывай, нужных данных для сохранения там
  нет». Ревизия `c4e6a8b0d2f4` **удалена**, база `gip_assistant` пересоздана,
  перенос не выполнялся; таблицы журнала `alembic_section_code_map` не
  существует, и **вопрос владельцу открытым не является** — он закрыт тем же
  решением (`ЭОМ`/`ПОД`/`ЭС`/`ОВ`/`СС`/`ГС` просто отсутствуют в чистом
  старте, `ПОД` входит в `ПОС`). Цифры ранее заявленного отчёта В10 (26
  проектов, 75 переименований, 26 разделений) относятся к **отменённому** шагу
  и приведены только как история — в базе их следов нет (журнал §5, запись
  «чистый старт по СОД»). Для чужой копии, где ревизия успела накатиться, —
  рецепт штампа в `DATABASE.md` («Если в `alembic_version` стоит удалённая
  ревизия `c4e6a8b0d2f4`»).
- ✅ **HTTP-триггер К0 сделан 12.12.2026:** `POST /api/spine/pull/k0-sections`
  (ГИП/`ADMIN` + членство в проекте) и `POST /api/spine/pull/k0-presets`
  (ГИП/`ADMIN`: глобальный образец СОД, проекта для проверки членства нет).
  Подробности — журнал §5, запись 12.12.2026.

**10.12.2026 — шаг R3.1 «слой авторизации» (вторая итерация) — долг записи закрыт целиком.**

- ✅ Гейт `ROLE_GUARD` объявлен ещё у 10 роутеров: goals, entity-types/entities,
  results, rfis, actions/cross-tasks, projects, import (Excel), agents, matrix,
  tasks. Итого **20 из 23** роутеров под `AUTH_GUARDED`.
- ✅ Долг записи `OBSERVER`: 31 → **0** кейсов; `BASELINE_MUTATION_DEBT = 0`,
  `OBSERVER_MUTATION_DEBT` пуст, все 31 `xfail(strict=True)` сняты.
- ✅ Полный прогон: **1356 passed, 0 xfailed** (+41 passed, −31 xfailed;
  6 ERROR в `test_storage_adapters.py` — песочница, baseline).
- ⏳ Вне матрицы остались три роутера со своими гейтами (document_types,
  release_stages, spine) — их переезд на операции + вытеснение
  `users.is_admin` это R2.x; `enforce_ownership` по существу не менялся.

**15.12.2026 — шаг 6.1a «Email-подтверждение» — код готов, приёмка не проводилась.**
- Ветка `feat/email-confirmation` (от `main` 4878626); 2 коммита: данные
  (модель + миграция `b8d1c6a4e2f7`, `alembic check` без дрейфа, downgrade
  обратим) и код (порт `EmailPort` + SMTP-адаптер, `EmailVerificationService`,
  роуты `verify-email`/`resend-verification`, `email_verified` в ответах auth).
- Токен: SHA-256 в БД, TTL 24 ч (`EMAIL_VERIFICATION_TOKEN_TTL_HOURS`),
  одноразовость — атомарный `UPDATE … RETURNING`; в ответах и логах значения нет.
- Новый порт заведён потому, что почтового адаптера в проекте не было (уведомления
  шли только в Telegram); SMTP-настройки — только из `.env`, `.env` не менялся.
- Тесты: `backend/tests/test_auth_email_verification.py` (валидный/протухший/
  повторный/чужой токен, анти-оракул перевыпуска, отсутствие токена в логах,
  поведение неподтверждённого при входе).
- ⏳ Открыто: ограничения для неподтверждённых (решение владельца), SMTP на стенде.

**09.12.2026 — шаг 6.1 «Полный Auth» — код готов, идёт аудит/приёмка.**

- ✅ Миграция `e6a7b8c9d0e1`: `users.is_admin`, `projects.owner_user_id`, `revoked_tokens`.
- ✅ 20 роутеров (117 операций) + `agents`/`release_stages`/`spine` под JWT/owner; `/api/ai/ping` защищён.
- ✅ Refresh/logout (15 мин/30 дней, атомарная ротация), `require_admin`, изоляция, UI логина.
- ✅ Cross-project ссылки закрыты (goal/document/action/norm/project_standard); `bootstrap_admin.py`.
- ⏳ Осталось: аудит кода, `npm run build` в обычной консоли, ручной smoke.

**09.12.2026 — веха 5, шаг 5.3: контракты вверх К3/К4/К5 (PULL) + API + UI релиз-этапа — код готов, приёмка в работе.**

- ✅ **Направление — PULL** (решение владельца 09.12.2026): `SpineSyncService.pull_k3|pull_k4|pull_k5` через `SpinePort` (GET, схемы `k3-sets-v1`/`k4-speed-v1`/`k5-presentations-v1`, пути PROVISIONAL до спеки Ф3.2). Push-ingest, `SpineIngestTokenDep`, `SPINE_INGEST_TOKEN` **не вводились**; `SPINE_CONTRACTS` не менялся.
- ✅ **Модели и миграция `d5f6a7b8c9d0`** (`down_revision=c3d4e5f6a7b8`): `stage_progress` (append-only снимки К3/К4), `presentation_outcomes` (К5, `remarks` как есть), `backlog_item_rfi_links`; enum `increment_status`/`presentation_outcome_status`; additive `decision_state.proposed`. Up/down/up и `alembic check` — чисто.
- ✅ **Идемпотентность и журнал:** ключ `source + external_id + payload_version` (версия считается **на факт** — `schema + hash(fact)`), `add_if_absent` (ON CONFLICT DO NOTHING), откат/смешение версий → 422 без частичного применения; **критерий журнала (уточнён 09.12.2026):** pull — одна строка на HTTP-вызов (`to_sod`, по строке на попытку) + одна строка применения (`from_sod`); ingest — одна строка на сообщение (не реализуется). Направление проставляется явно. К5: `rejected` → `Decision(presentation, proposed)` со ссылкой на протокол, `blocking/major` → `Task`, `minor` — только факт; факты не редактируются.
- ✅ **API:** `POST /api/spine/pull/k3|k4|k5` (JWT+GIP, 503 при недоступности СОД), чтение: `GET /api/release-stages`, `/{id}/overview` (привязка к элементам через `ExternalIdLink`, агрегация «последний/худший»), `GET /api/management-decisions`, `POST /api/backlog-items/{id}/rfi-links` (GIP), `GET /api/spine/health`.
- ✅ **UI («НЕТ UI — НЕТ ФИЧИ»):** `ReleaseStagePage` (карточка, сводка К4, burn-up recharts, вехи, элементы со статусами К3 и RFI-SLA, исходы К5 read-only), панель «Решения» (5 статусов), health-панель; `releaseStageApi.ts` + хуки TanStack Query, словарь `spineDictionary.ts`, роут в `App.tsx`, секция «Релиз-этапы» в `ProjectPage`.
- ✅ **Косметики 5.2 (отдельный коммит):** jitter ≤ `BACKOFF_MAX`, фиксированный `detail` без токена для всех кодов, `claim_due` в `try/except`.
- ✅ **Seed:** `backend/scripts/seed_release_stage_demo.py` (идемпотентный демо-этап).
- ✅ **Тесты:** 748 → **810 passed** (+57), 0 failed; `ruff check backend/` — 184 (дельта 0); `npm run build` — зелёный.
- ⏳ **Дальше:** аудит 5.3, демо на тестовом контуре СОД, согласование PROVISIONAL путей/схем с СОД (Ф3.2/Ф3.3).

**09.12.2026 — веха 5, шаг 5.2: спайн-клиент, К1/К2 вниз, решения со следом — код готов, приёмка в работе.**

- ✅ **Спайн-клиент:** `SpinePort` (транспорт, stdlib), `SpineCallService` (журнал `spine_call_log` на каждую попытку, включая `SKIPPED`), `adapters/spine/client.py` (httpx, Bearer из `.env`, scopes-префлайт, ретраи с экспоненциальной задержкой и лимитом, маскирование токена). `PROVISIONAL`: пути/scopes К1/К2 вниз (`k1-backlog-v1`, `k2-frame-v1`) до Ф3-спеки СОД.
- ✅ **Очередь:** `spine_outbox` (4 статуса, дедуп `call_key`, scoped-supersede по режиму/решению, `in_flight`, `reset_dead`, `registry_updates`), `SpineOutboxService.process_due` с backoff; статусы решения/плана догоняются после доставки.
- ✅ **К1:** вниз `push_backlog_items(mode="all"|"trace")` (стабильные `external_id`, два ключа идемпотентности, повтор без дублей, supersede, 409 при другом `payload_hash`); вверх `pull_k1_base_structures` + `ingest_k1_base_structures` (реестр `ExternalIdLink`, идемпотентно).
- ✅ **К2:** `push_release_stage_calendar` — рамка и вехи со стабильными `spine_external_id`; кандидат цели — только утверждённый ГИПом (проверка `UserRole.GIP`); неизменная рамка → `SKIPPED` (по `last_ok`).
- ✅ **Решения со следом:** `ManagementDecision`/`ImplementationPlan`/`ImplementationPlanItem`, 5 статусов, валидация «решение без следа вниз не передаётся», ручные `implemented/verified`, частичный успех К1/K2.
- ✅ **Enum Decision:** `decision_type` (decision/presentation/retrospective) + additive-колонка `decisions.decision_type` (default `decision`), без переименования существующих значений.
- ✅ **Миграция `c3d4e5f6a7b8`** (`down_revision=8f3c1a7d2b64`): 4 таблицы, 5 типов, 3 additive-колонки, частичный `uq_external_id_links_idempotency`; `upgrade → downgrade → upgrade`, `alembic check` — чисто.
- ✅ **Эндпоинты:** `POST /api/release-stages/{id}/sync`, `POST /api/management-decisions/{id}/approve|send`, `PATCH /api/management-decisions/{id}`, `GET /api/spine/call-log`, `POST /api/spine/outbox/flush`; ГИП-only на границе.
- ✅ **Тесты:** +49 (46 новых + 3 долгов 5.1); `pytest backend/tests -q` — см. журнал §5.
- ⏳ **Дальше:** шаг 5.3 закрыт 09.12.2026 (pull К3/К4/К5 + UI релиз-этапа) — см. запись выше.

**09.12.2026 — веха 5, шаг 5.1: модели состава работ + реестр ExternalId + каркас журнала спайна — код готов, приёмка в работе.**

- ✅ **Домен:** 8 новых enum'ов (`ReleaseStageStatus`, `MilestoneType`, `BacklogItemState`, `ExternalIdObjectType`, `ExternalIdSource`, `SpineContract`, `SpineDirection`, `SpineCallStatus`), 5 сущностей (`ReleaseStage`, `ReleaseStageMilestone`, `BacklogItem` + `GranularityIssue`, `ExternalIdLink`, `SpineCallLog`), 4 новых порта (`ReleaseStageRepository`, `BacklogItemRepository`, `ExternalIdLinkRepository`, `SpineCallLogRepository`).
- ✅ **БД:** миграция `97e9e6e85214` (ручная, `down_revision="4a2e7c9f1b63"`): 7 таблиц (`release_stages`, `release_stage_results`, `release_stage_milestones`, `backlog_items`, `backlog_item_premises`, `external_id_links`, `spine_call_log`) + 8 PG-enum типов; индексы — в `__table_args__` (включая частичный `uq_external_id_links_active WHERE is_active` и 2 GIN).
- ✅ **Репозитории:** `SqlAlchemyReleaseStageRepository`, `SqlAlchemyBacklogItemRepository`, `SqlAlchemyExternalIdLinkRepository` (идемпотентность: `get_or_none` → игнор активной пары, `IntegrityError` на гонке → перечитать), `SqlAlchemySpineCallLogRepository`.
- ✅ **Приложение:** DTO `application/dto/spine.py` (`ExternalIdLinkRead` без `object_id` — внутренние UUID не сериализуются как идентификаторы обмена), `BacklogItemService` (`create_from_premise` по `actual=True`, `create_from_decision` строго `ACCEPTED`) + чистая `validate_granularity` (DOMAIN §3.8). Эндпоинтов/UI нет — см. §3.
- ✅ **Тесты:** 672 → **687 passed** (+15: `test_spine_models.py` 6, `test_backlog_item_service.py` 5, `test_external_id_link_repository.py` 4), 0 failed. `ruff check backend/` — **184** (дельта 0). Миграция: `upgrade head → downgrade -1 → upgrade head` — ОК (между шагами 7 таблиц/8 типов создаются и удаляются).
- ✅ **`alembic check` на момент шага 5.1 был не чист — только pre-existing дрейф (§4):** после шага 5.1 остаются только 3 документированных расхождения (`project_standards.value`, `result_goals.created_at`, `standard_goals.created_at`); новых таблиц/типов в отчёте `check` нет. Проверено контрольным прогоном на ревизии `4a2e7c9f1b63` — те же 3 записи присутствуют без миграции 5.1. **Закрыто 09.12.2026 шагом `fix/type-drift` (миграция `8f3c1a7d2b64`), сейчас `alembic check` чистый.**
- ⏳ **Дальше:** шаг 5.2 (контракты К1–К5, идемпотентность обмена, очередь ретраев) и 5.3 (UI релиз-этапа) — точка входа `BacklogItemService` появится там.

**09.12.2026 — веха 4, шаг 4.3: `gip-mcp-gateway` (6.12f) — код готов, приёмка в работе.**

- ✅ **Backend-поверхность:** новая внутренняя поверхность `/api/agent-gateway/*` (4 эндпоинта, только проксирование в `RfiService`/`RfiAgentService`/`AgentLogService`), сервисный токен gateway (JWT HS256 `issue_gateway_token`/`verify_gateway_token`, `GATEWAY_TOKEN_SECRET`), DI `get_gateway_principal` + `require_gateway_scope` (401/403), тонкий `AgentLogService.record` вместо правки `RfiService`/`RfiAgentService`. `ACTION_NOTIFY` — только на уровне gateway-профиля.
- ✅ **Gateway:** пакет `gip-mcp-gateway/` (FastMCP, `mcp==1.30.0`), три Tool (`read_rfi_remarks`, `create_rfi`, `send_notification`), профиль `agent_rfi`, JSON-лог вызова с маскированием секретов, `/healthz`, MCP на `/mcp` под `GATEWAY_AGENT_TOKEN`.
- ✅ **Инфраструктура:** `gip-mcp-gateway/Dockerfile` (python:3.12-slim, user 10001, без БД-драйверов), compose-сервис `gateway` + сеть `agent_net` (`internal: true`, host-порт не публикуется), `.env.example` (3 плейсхолдера + профиль), CI — установка `gip-mcp-gateway` рядом с `backend[dev]`.
- ✅ **Тесты:** установлены `gip-mcp-gateway` + `mcp==1.30.0`; полный прогон — **672 passed** (639 baseline + 15 роутов `/api/agent-gateway/*` + 18 gateway-тестов), 0 failed.
- ✅ **Рантайм-проверка MCP:** живой Streamable HTTP на `/mcp` (MCP-клиент → `initialize` → `list_tools` = ровно 3 Tool), `/healthz` 200, 401 на `/mcp` без/с неверным токеном; сквозной smoke gateway→backend: `read_rfi_remarks` вернул просрочку проекта, `send_notification` записал `AgentLog` (`action="notify"`), 403 `scope required: agentlog:write` для токена с `rfi:read` без побочных записей.
- ⏳ **Ожидает:** `docker compose up -d --build gateway` → health, egress, uid/read-only (в сессии docker не запускался; конфигурация проверена только разбором YAML).
- ℹ️ Инфраструктурное исключение из «НЕТ UI — НЕТ ФИЧИ» — см. §3.

**08.12.2026 — веха 4, шаг 4.2: агент RFI (6.12e) закрыт, 4.3 (`gip-mcp-gateway`) — следующий.**

- ✅ Агент RFI: `RfiAgentService` (`list_overdue`, `run`/эскалация, журнал), единственная мутация — эскалация RFI через существующий `RfiService`; границы автономии — константа `ALLOWED_ACTIONS = {list_overdue, escalate_rfi}`.
- ✅ `AgentLog`: домен `AgentLogEntry`, таблица `agent_logs` (миграция `4a2e7c9f1b63`), порт `AgentLogRepository`, репозиторий, DTO.
- ✅ 3 эндпоинта под `get_current_user`: `POST /api/agents/rfi/run`, `GET /api/agents/rfi/overdue`, `GET /api/agents/rfi/log`.
- ✅ UI: секция «Агент RFI» (`RfiAgentPanel`) на странице RFI — кнопка запуска, список просрочек, журнал.
- ⏳ Дальше: шаг 4.3 — `gip-mcp-gateway` (MCP-протокол, фиксированный набор Tools, AgentLog из gateway).
- ℹ️ Планировщик/cron не вводились: запуск агента — только вручную (автоматизация — решение владельца после вехи 6, §3).

**08.12.2026 — Волна 2 Гигиены: каркас Auth (M3) закрыт.**

- ✅ M3 (каркас): `users.password_hash`, частичный уникальный индекс `uq_users_email` (миграция `b3f7c1d94a20`); порты `PasswordHasherPort` / `TokenServicePort`; адаптеры `Argon2PasswordHasher` / `JoseTokenService`; `get_current_user` (HTTPBearer) в DI; 3 роута `/api/auth/register|login|me`; fail-fast `JWT_SECRET` в prod. Закрыт и m4 (орфанный `user_repo` подключён через `get_user_repo`/`UserRepoDep`).
- ⏳ Осталось до вехи 6 (вне каркаса): UI логина, перевод существующих 119 эндпоинтов на `get_current_user`, изоляция данных по `user_id`, refresh-токены, роли/permissions, подтверждение email, сброс пароля.
- ℹ️ Все существующие эндпоинты публичны; защищён только `GET /api/auth/me` (инвариант ТЗ 8.0 §2.6 — публичный контур не открывается до полного Auth).

**На 27.10.2026 — Веха 4 (RFI): 6.12a–6.12d, 6.14a–b закрыты; в работе — 6.14c–d.**

- ✅ 6.11b — ЗАКРЫТ (22.10.2026).
  - 3 новые сущности: Norm, DecisionLink, DecisionNorm.
  - 3 новые таблицы: norms, decision_links, decision_norms.
  - 2 новых enum'а: NormType (5), DecisionLinkType (3).
  - 3 новых порта, 3 новых репозитория, 2 DTO-файла.
  - Миграция: `c52a3c176d47`.
  - 12 smoke-тестов.
  - **Итого в проекте: 310 тестов pytest.**
- ✅ 6.11c — ЗАКРЫТ (22.10.2026).
  - 5 сервисов: DecisionService, NormService, DecisionLinkService, DecisionNormService, DecisionProposalService.
  - Домен: DecisionProposal entity (эфемерная). DTO: DecisionProposal.
  - Порт: NormRepository.get_by_code (уникальность code в проекте).
  - DI: 4 repo-getter'а + 5 service-getter'ов.
  - 56 unit-тестов.
  - **Итого в проекте: 366 тестов pytest.**
- ✅ 6.11d — ЗАКРЫТ (22.10.2026).
  - 4 роутера: decisions (7), norms (5), decision_links (5), decision_norms (4).
  - 21 новый эндпоинт: ValueError → 400, IntegrityError → 409, not found → 404.
  - DTO: DecisionProposalApprove (без state — по образцу GoalProposalApprove).
  - Регистрация в main.py + routes/__init__.py.
  - 26 тестов роутов (httpx.AsyncClient + ASGITransport).
  - **Итого в проекте: 392 теста pytest.**
- ✅ **6.11e** — UI вехи 3 (22.10.2026).
  - 4 API-клиента: decisionApi, normApi, decisionLinkApi, decisionNormApi.
  - 3 хука: useDecisions (7), useNorms (5), useDecisionLinks (5).
  - 7 компонентов: DecisionCard, DecisionForm, DecisionProposalList, NormCard, NormForm, DecisionLinkCard, DecisionLinkForm.
  - 3 страницы: DecisionsPage, NormsPage, DecisionLinkPage.
  - Роутинг: App.tsx (3 маршрута), ProjectPage.tsx (секция «Решения»).
  - `npm run build` зелёный.
- **Веха 3 закрыта: 6.11a → 6.11b → 6.11c → 6.11d → 6.11e.**
- ✅ **6.12d** — UI RFI (25.10.2026).
  - 6 новых файлов: `rfiApi.ts` (8 методов), `useRfis.ts` (8 хуков), `RfiCard`, `RfiForm`, `RfiProposalList`, `RfiPage`.
  - 2 изменённых: `App.tsx` (маршрут `projects/:id/rfis`), `ProjectPage.tsx` (секция «RFI»).
  - Локальное скрытие обработанных предложений + «Обновить»; `onError` у всех мутаций.
  - `npm run build` / `npm run lint` — зелёные; pytest — 450 passed.
- ✅ **6.14a** — слой данных LLM (27.10.2026).
  - Домен: `LLMSettings`, `LLMProvider` (2), `DataSecurityLevel` (3).
  - Порты: `LLMProviderPort`, `SecretCipherPort`, `LLMSettingsRepository`.
  - БД: `llm_settings` (BYTEA-ключ + last4, JSONB, partial unique index), `projects.data_security_level`.
  - Миграция: `65999c8dbf97` (идемпотентные `CREATE TYPE`).
  - Адаптеры/сервисы: `FernetCipher`, `SqlAlchemyLLMSettingsRepository`, `LLMSettingsService`.
  - Тесты: +31; **итого 481 passed**.
- ✅ **6.14b** — LLM-адаптеры (27.10.2026).
  - `QwenAdapter` — адаптер для Qwen через OpenAI-совместимый API.
  - `OpenAICompatibleAdapter` — универсальный адаптер для OpenAI-совместимых провайдеров.
  - `RuntimeLLMAdapter` — роутер провайдеров (TTL 60s, светофор по `project.data_security_level`).
  - Порт `LLMProviderPort`: добавлен `LLMProviderError`, метод `aclose()`.
  - +39 тестов (qwen 13, openai 13, runtime 13).
  - **Итого в проекте: 520 тестов pytest.**
  - Следующий шаг — 6.14c (DTO, DI, роуты, тесты роутов).

## 3. Дальше (Next)

- ✅ **Кросс-origin refresh** — ветка `feat/auth-hardening` (от `e492ce6`,
  решение владельца 16.12.2026): `SameSite=none` + `Secure` — рабочий режим,
  а не только отказ на старте; `refresh`/`logout` проверяют `Origin` против
  `CORS_ORIGINS` (403 на чужой, fail-closed без заголовков); CORS-проводка —
  `adapters/api/cors.py` (credentials, явные origin'ы); разные сайты при
  `SameSite != none` по-прежнему валят старт. Тесты —
  `test_auth_cross_origin.py`.
- ✅ **Вход по коду вместо токена в URL** — та же ветка: письмо несёт код из
  6 цифр, `POST /api/auth/verify-email` принимает `{email, code}` телом,
  старый путь по ссылке удалён; в БД HMAC-хеш кода, лимит попыток
  `EMAIL_VERIFICATION_MAX_ATTEMPTS` (миграция `d1e2f3a4b5c6`), экран
  `/verify-email` во фронте. Записка — `_analysis/gip_auth_hardening.md`.

- ✅ **Email-подтверждение** (6.1a) — ветка `feat/email-confirmation`: поля
  `users.email_verified_at` + таблица `email_verification_tokens` (миграция
  `b8d1c6a4e2f7`), письмо через новый порт `EmailPort` (SMTP-адаптер),
  `POST /api/auth/verify-email` и `POST /api/auth/resend-verification`,
  `email_verified` в ответах auth. Вход неподтверждённых не блокируется
  (минимально-инвазивное решение, обоснование — API.md §10 и записка
  `_analysis/gip_email_confirmation.md`). Правки по вердикту аудита 15.12.2026
  (ветка `feat/email-confirmation-fixes`): кулдаун повторной выдачи (M1),
  гашение прежней ссылки только после успешной отправки (M2), автотест
  одноразовости на реальном SQL (M3), блок почты в `.env.example` и отказ от
  дефолта `localhost` (M4), требование к UI по токену в URL (M5, вопрос
  владельцу — в записке). Остаётся открытым: решение владельца
  об ограничениях для неподтверждённых и настройка SMTP в `.env` стенда.
- ⏳ **Самостоятельный сброс пароля** — до снятия инварианта публичного контура.
- ✅ **Refresh в httpOnly-cookie** — ветка `feat/refresh-httponly` (от `57da81c`):
  refresh выдаётся только `Set-Cookie` (HttpOnly; Secure по окружению
  `AUTH_REFRESH_COOKIE_SECURE`, авто при `APP_ENV=prod`; SameSite по
  топологии; `Path=/api/auth`; `Max-Age` = `JWT_REFRESH_EXPIRE_DAYS`),
  `/api/auth/refresh` читает cookie (тела нет) и ротирует токен,
  `/api/auth/logout` гасит cookie **и** запись в `revoked_tokens`,
  `refresh_token` удалён из всех JSON-ответов (`AccessTokenRead`),
  фронт не хранит refresh в JS (`withCredentials: true`, `credentials`-CORS
  с явным origin). Записка: `_analysis/gip_refresh_httponly.md` (что нужно
  на стенде: SameSite/домены, если фронт и API окажутся на разных хостах).
  Закрывает остаточный XSS-риск localStorage.
- ⏳ **Telegram-бот**: сервисный механизм (JWT scope `telegram:bot`, привязка к проекту) — после пилота; в 6.1 команды к БД отключены.
- ⏳ **Сброс пароля на пилоте** — вручную администратором.

**6.12d (UI RFI) — ЗАКРЫТА и проверена вручную (27.10.2026).**
- Создание RFI из формы работает (причина — Goal, срок, состояние).
- Карточка RFI отображает бейдж, причину, срок, связи.
- Тестовый проект: `5abc7792-0bdf-4ee9-8c96-4320d16978b2`.

### Ось времени (план-график)

- ✅ Ось времени — план-график: `GET /api/projects/{id}/timeline` (плоские
  строки: задача, начало/окончание, статус, признак просрочки; фильтры
  `date_from`/`date_to`, предел `limit`) и страница `/projects/{id}/timeline`.
- ✅ Просрочки — красным: признак считает домен (`timeline_service`), закрытые
  (`DONE`/`CANCELLED`) просроченными не считаются; полоса рисуется красным.
- 📌 Критический путь — **недоступен**: у `Task` нет связей «предшественник →
  последователь», эндпоинт отвечает `critical_path.available=false` + `reason`,
  страница показывает это подписью, произвольная подсветка не рисуется. Жирная
  полоса включается автоматически, когда зависимости появятся в модели.
- ✅ Тесты: `backend/tests/test_timeline_service.py` (9),
  `backend/tests/test_timeline_routes.py` (8), `frontend/tests/timeline-layout.test.ts`
  (10, `npm run test` → `node --test`, без новых зависимостей). Кейсы: без
  просрочек / с просрочкой / критический путь недоступен / пустой проект.
- ✅ Детали и ограничения — журнал §5, запись 13.12.2026; записка
  `_analysis/gip_timeline.md`.

### Веха 1 — агенты

- ✅ **Агент-валидатор (проверка на доказанность)** — ядро закрыто в 6.8a–6.8d
  (правила 1–9 спеки §6.1.1, `POST /api/goals/{goal_id}/validate`,
  `evidence`/`missing`/`contradictions`, UI). 16.12.2026 ветка
  `feat/validator-agent` закрыла недостающее звено: пятый статус
  `changed_silently` и пересмотр вердикта при изменении доказательства
  в вводной. См. §5, запись 16.12.2026.
- ✅ **RFI-предложение (когда данных нет)** — закрыто 17.12.2026, ветка
  `feat/rfi-suggestion`: правило `goal_без_данных` читает сохранённый вердикт
  валидатора `verification_status = no_data` (второй валидатор не заводился) и
  возвращает предложение создать RFI с причиной-целью; создаётся только
  подтверждением человеком. См. §5, запись 17.12.2026.

### Веха 1 (6.8) — по подсессиям

- ✅ **6.8a** — модель БД (миграция `verification_status` + `PremiseDataField`), DTO, порты/репозитории.
- ✅ **6.8b** — сервисы (валидатор + матрица + протокол). Коммиты `130c334`, `fe894d0`, `21880b7`, `964579d`, `411932f`.
- ✅ **6.8c** — DI + эндпоинты + тесты роутов.
- ✅ **6.8d** — UI (страницы, карточки, статус, владелец, матрица, протокол).
- ✅ **6.8f** — Result + ProjectStandard + result_goals + standard_goals + миграция + DTO + порты + репозитории.
- ✅ **6.8g** — сервисы Result + ProjectStandard (CRUD + валидации + 15 тестов).
- ✅ **6.8i** — эндпоинты Result + ProjectStandard + тесты роутов.
- ✅ **6.8j-1** — UI Result + ProjectStandard (страницы, карточки, формы, панели связей).
- ✅ **6.8j-2** — UI Revisions (страница, карточки, форма, diff-панель).

### Веха 2 — ЗАКРЫТА (20.10.2026)

- ✅ **6.10a** — модель `Action` + миграция `f9eba6941cdf`. Коммит `953b558`.
- ✅ **6.10b** — `Task.is_complex`. Коммит `f5a527d`.
- ✅ **6.10c** — `ActionService` + `TaskService` + 10 тестов. Коммит `07ea2c3`.
- ✅ **6.10d** — эндпоинты `Action` (6 штук) + DI + 7 тестов. Коммит `ddnf57c`.
- ✅ **6.10e** — UI `Action` (ActionsPage, ActionCard, ActionForm) + интеграция в ProjectPage. Коммит `4b1a50d`.
- ✅ 288 passed, frontend build зелёный.

### Веха 2 — Action + Task-адаптация

- ✅ 6.10a–6.10e — ЗАКРЫТО.
- ✅ 288 passed.

### Веха 3 — Decision + Norm + DecisionLink

- ✅ **6.11a** — модель Decision + миграция + DTO + порты + репозитории (22.10.2026).
  - Домен: `Decision` entity, `DecisionState` enum (5 значений).
  - Модели: `DecisionModel`, `DecisionGoalModel`, `DecisionPremiseModel`.
  - Таблицы: `decisions`, `decision_goals`, `decision_premises`.
  - Колонка: `tasks.decision_id` (FK SET NULL).
  - Порт: `DecisionRepository`.
  - Репозиторий: `SqlAlchemyDecisionRepository` (с _fetch_goal/premise_ids).
  - DTO: `DecisionBase`, `DecisionCreate`, `DecisionUpdate`, `DecisionRead`.
  - Миграция: `8aad8fd713f0`.
  - Тесты: 10 smoke-тестов (mapping, M:N, task.decision_id).
  - **Итого в проекте: 298 тестов pytest.**
- ✅ **6.11b** — модель Norm + DecisionLink + DecisionNorm + миграция + DTO + порты + репозитории (22.10.2026).
  - Домен: `Norm` entity, `DecisionLink` entity, `NormType` (5 значений), `DecisionLinkType` (3 значения).
  - Модели: `NormModel`, `DecisionLinkModel`, `DecisionNormModel`.
  - Таблицы: `norms`, `decision_links`, `decision_norms`.
  - Порты: `NormRepository`, `DecisionLinkRepository`, `DecisionNormRepository`.
  - Репозитории: `SqlAlchemyNormRepository`, `SqlAlchemyDecisionLinkRepository`, `SqlAlchemyDecisionNormRepository`.
  - DTO: `NormBase/Create/Update/Read`, `DecisionLinkBase/Create/Read`.
  - Миграция: `c52a3c176d47`.
  - Тесты: 12 smoke-тестов (mapping, enums, link/unlink, idempotency).
  - **Итого в проекте: 310 тестов pytest.**
- ✅ **6.11c** — сервисы вехи 3 (22.10.2026).
  - Сервисы: `DecisionService` (CRUD + валидации), `NormService` (code уникален в проекте), `DecisionLinkService` (self-link/дубль/проект → ValueError), `DecisionNormService` (link/unlink, идемпотентно), `DecisionProposalService` (2 правила: goal_без_решения, срок_из_вводных; без дедупликации).
  - Домен: `DecisionProposal` entity (эфемерная, uuid5-ids для UI).
  - DTO: `DecisionProposal`.
  - Порт: `NormRepository.get_by_code` (+ реализация).
  - DI: 4 repo-getter'а + 5 service-getter'ов (dependencies.py).
  - Экспорт 4 репозиториев 6.11a/b в repositories/__init__.py.
  - Тесты: 56 unit-тестов (5 файлов).
  - **Итого в проекте: 366 тестов pytest.**
- ✅ **6.11d** — эндпоинты + DI (22.10.2026).
  - 4 роутера: decisions (7), norms (5), decision_links (5), decision_norms (4).
  - 21 эндпоинт: CRUD + proposals/from-proposal + link/unlink.
  - 26 тестов роутов.
  - **Итого в проекте: 392 теста pytest.**
- ✅ **6.11e** — UI вехи 3 (22.10.2026).
  - 4 API-клиента, 3 хука, 7 компонентов, 3 страницы, роутинг.
  - `npm run build` зелёный.
- **Веха 3 закрыта: 6.11a → 6.11b → 6.11c → 6.11d → 6.11e.**

### Веха 3 — первые агенты

- ⏳ Агент сроков.
- ⏳ Агент RFI.

### Веха 4 — LLM + MinIO + Auth

- ⏳ Qwen 2.5 7B локально.
- ⏳ MinIO (хранилище).
- ⏳ Auth (JWT + Argon2).

> XML-модуль снят с вехи 4 (правка по аудиту 08.12.2026): XML-выгрузка документов по ГОСТ — сторона СОД (решение №11 ТЗ 8.0, ТЗ 8.0 §3.4); Ассистент принимает статусы готовности выгрузки по К6.

### Затем

- ⏳ Деплой на VPS.
  - 🔒 Инвариант (правка по аудиту 08.12.2026): публичный контур не открывается до ввода Auth (JWT + Argon2) — деплой держится во внутреннем периметре (API.md §10, MASTER_SPEC_8_0 §2.6).
- ⏳ Лендинг + комплаенс 152-ФЗ + пилот.

### LLM (Qwen 2.5 7B)

- ⏳ Развёртывание на VPS (16 GB RAM).
- ⏳ Подключение к агентам.
- ⏳ Распознавание структуры в тексте.

### Затем

- ⏳ MinIO (хранилище документов).
- ⏳ Auth (JWT + Argon2) + Telegram-сводка + деплой на VPS (инвариант: без Auth — только внутренний периметр).
- ⏳ Лендинг + комплаенс 152-ФЗ + пилот.

### 6.14 — Админка LLM (4 подсессии)

**6.14 — Админка LLM** (веха 4, после 6.12d, до 6.12e). 4 подсессии:
- **6.14a** — domain (`LLMSettings`), порт `LLMProviderPort`, модель `llm_settings` (с `api_key_encrypted` + `api_key_last4`), миграция, репо, сервис. +поле `Project.data_security_level`.
- **6.14b** — адаптеры: `QwenAdapter`, `OpenAICompatibleAdapter`, `RuntimeLLMAdapter` (TTL 60s, светофор по `project.data_security_level`).
- **6.14c** — DTO, DI, роуты (`/api/admin/llm/status|switch|providers|settings`), тесты.
- **6.14d** — UI (`AdminLLMPage`), `adminLlmApi.ts`, `useAdminLlm.ts`.

### 6.13 — Дельта-подсессии (расширение вехи 1)

**6.13a** — парсинг PDF/DOCX + поле `text_content` в `DocumentVersion`.
**6.13b** — `PremiseService.link_document()` (связывание Document ↔ Premise).
**6.13c** — валидация в GUI (кнопка «Подтвердить» в `PremiseCard`).
**6.13d** — доработка `RevisionDiffPanel`.

Ссылка: `docs/context/MASTER_PIPELINE.md §3, §4`.

**Порядок:** 6.12d → 6.14a–d → 6.13a–d → 6.12e → 6.12f.

### 6.12e / 6.12f — агент RFI + gip-mcp-gateway

**6.12e** — агент RFI (автономные действия: `list_overdue`, эскалация, лог). ✅ ЗАКРЫТ 08.12.2026 (шаг 4.2).
**6.12f** — `gip-mcp-gateway` (отдельный сервис, FastAPI-контейнер, MCP-протокол, Tools для агента RFI). 🔄 шаг 4.3 — код готов 09.12.2026, приёмка в работе (установка пакета + docker-проверки).

Ссылка: `ARCHITECTURE.md §7.6`, `RULES.md §12.5`, `docs/context/MASTER_PIPELINE.md §2 (шаг 6)`.

**Порядок:** 6.12e → 6.12f.

**Автозапуск агентов (планировщик/cron) и напоминания в Telegram** — не входят
в 6.12e: агент запускается только вручную (`POST /api/agents/rfi/run`).
Автоматизация — решение владельца после вехи 6 (план §1.2, ограничения; `gip-assistant_full_plan.md` §6).

**Исключение из «НЕТ UI — НЕТ ФИЧИ» (шаг 4.3 / 6.12f).**

> Шаг 4.3 «gip-mcp-gateway (6.12f)» — инфраструктурный. Пользовательского UI нет по
> замыслу: шлюз потребляется агентом-контейнером по MCP, а не человеком. Приёмка
> заменена на: health-эндпоинт, smoke-сценарий агента через gateway, тесты и проверку
> egress. Пользовательская ценность появится в шаге, который подключает агента к gateway
> (веха 6) — там UI-требование восстановится.

Ссылка: `docs/tasks/4.3_plan.md` §6; `docs/context/TASKS.md` §5 (журнал 09.12.2026).

**Исключение из «НЕТ UI — НЕТ ФИЧИ» (шаг 5.1 / веха 5).**

> Шаг 5.1 «Модели состава работ + реестр ExternalId» — модельный (инфраструктурный).
> Пользовательского UI нет по замыслу: слой данных для контрактов К1–К5 и страницы
> релиз-этапа, которые делаются в 5.2/5.3 (веха 5, пакеты 7.1/7.2 спеки 8.0).
> Приёмка заменена на: миграция up/down/up, тесты маппинга и persist, идемпотентность
> `external_id_links`, валидатор «вводная → элемент». UI-требование восстанавливается
> в 5.2/5.3 (страница релиз-этапа, health-панель спайна).

Ссылка: `docs/tasks/5.1_plan.md` §8; `docs/context/TASKS.md` §5 (журнал 09.12.2026).

### Очередь после вехи 3 (доработка вехи 1)

Новые требования, зафиксированные в Дорожной карте 7.0
(§5.1.12–5.1.16). Реализуются **после** вехи 3 (Decision + Norm +
DecisionLink), не смешиваются с 6.11a–e.

| § | Что | Где описано |
|---|-----|-------------|
| 5.1.12 | Дашборд ГИПа (первый экран, «что горит») | Дорожная карта §5.1.12 |
| 5.1.13 | Скелет из договора (парсер → предложение структуры) | Дорожная карта §5.1.13 |
| 5.1.14 | Отчёты и недельный план (PDF/DOCX) | DOMAIN.md §2.7 + Дорожная карта §5.1.14 |
| 5.1.15 | Экспорт в MS Project XML | Дорожная карта §5.1.15 |
| 5.1.16 | Поиск по документам (полнотекстовый) | Дорожная карта §5.1.16 |
| 6.15   | Проверка гранулярности томов (валидатор для Goal/Decision) | DOMAIN.md §3.8 |

**Почему отдельно:** это сквозной пласт (UI + парсер + экспорт +
поиск), не часть модели Decision/Norm/DecisionLink. Смешивание
раздувает веху 3 и ломает ритм «одна подсессия — один коммит».

**Когда:** после 6.11e (UI вехи 3), до вехи 4 (RFI).

---

## 4. Блокеры (Blockers)

- ⚠️ **[К1, аудит 15.12.2026 — I3] Перенос элемента состава на другой этап
  не доходит до СОД (известное ограничение, задача не закрыта).**
  `release_stage_external_id` есть только в конверте К1, а не в элементе
  (`spine_sync_service.py::_element_payload`), поэтому при смене **только**
  этапа ГИП отправляет «все элементы не изменены» → `SKIPPED` без HTTP, и
  в СОД остаётся прежняя связь «элемент ↔ этап». Починить на стороне ГИП
  нельзя: приёмник отвечает `duplicate` на элемент с тем же хешем и не
  обновляет этап, значит этап обязан войти в **факт элемента** (§7.1) или
  нужен отдельный вызов привязки — это решение владельца в ревизии 2.7
  контракта (вопрос 4 отчёта `sod-project/docs/audit/2026-12-15-k1-backlog-sync.md`).
  До решения связь «состав ↔ этап» в СОД может устаревать тихо.
- ⚠️ **[К1, аудит B2] Предел `formulation`: ГИП 1000, приёмник СОД 500.**
  ГИП не сужается (уже введённые данные стали бы неотправляемыми), но
  отправка теперь предупреждает человека в `diagnostics`, какие элементы
  приёмник отклонит и что с этим делать. Закрывается приведением приёмника
  к 1000 (ревизия 2.7, миграция на стороне СОД — вне этого репозитория).

- ⚠️ **6.1: последовательный прогон** — `pytest-xdist` нет, `--parallel 4` невыполним; прогон `pytest backend/tests -q` (как в 5.2).
- ⚠️ **6.1: access-токен не проверяется по `revoked_tokens`** — logout ревокирует только refresh; остаточное окно access TTL 15 мин.
- ⚠️ **6.1: multi-tab refresh — известное ограничение (уточнено аудитом 15.12.2026, F-2).** Single-flight только в пределах вкладки; межвкладочной синхронизации (BroadcastChannel) нет — `TASKS.md` §3. Следствие после перехода refresh в httpOnly-cookie: два одновременных bootstrap-refresh (вторая вкладка после F5) гоняются за **одну** cookie — выигравший ротирует её, проигравший получает 401 и **молча показывает «гость»**, хотя сессия жива в соседней вкладке; получить новый refresh проигравшая вкладка не может (JS его не видит) — только перелогин. Серверный фикс: окно идемпотентности на `rotated_to` (повтор погашенного `jti` в течение 30–60 с возвращает тот же результат ротации вместо 401) — требует схемы БД, поэтому не входит в объём до мержа.
- ⚠️ **6.1: массовый `ruff --fix`** включён в коммит 6.1 (127 файлов, формат/импорты/аннотации); логика не менялась, регресс `application/dto/revision.py` найден и откачен. Вынос в отдельный `chore(ruff)` — после приёмки.

**На 22.10.2026 — блокеров нет.**

**Известные ограничения (не блокеры):**

- ✅ **`alembic check` чистый — pre-existing дрейф типов закрыт (09.12.2026, `fix/type-drift`, миграция `8f3c1a7d2b64`):** сверка по `information_schema.columns` подтвердила: `project_standards.value` в БД `json` (в модели `JSONB`) → `ALTER … TYPE jsonb USING value::jsonb` (default `'{}'::json` → `'{}'::jsonb`); `result_goals.created_at` и `standard_goals.created_at` в БД уже `timestamp with time zone` — исправлены только объявления моделей (`DateTime(timezone=True)`), в миграцию не включались. `alembic check` → «No new upgrade operations detected».
- ✅ **Долги follow-up аудита 5.1 закрыты (09.12.2026, шаг 5.2):** (а) `ExternalIdLinkRepository._is_same_link` сверяет `payload_hash` — тот же `idempotency_key` при другом теле payload даёт `ExternalIdLinkConflictError` (не «тихий повтор»); (б) `supersede` проверяет `object_id` активной ссылки — переназначение `external_id` другому объекту отклоняется доменным конфликтом без деактивации; (в) `deactivate(link_id) -> bool` (rowcount > 0): порт, адаптер, тесты. +3 теста в `test_external_id_link_repository.py`.
- ✅ **`ExternalIdLink` — семантика идемпотентности и supersede (09.12.2026, follow-up аудита 5.1):** порт: `save`/`get_or_none`/`list_by_object`/`deactivate`/`supersede`. `save` сверяет `idempotency_key` (`external_id + payload_version`) и `(object_type, object_id)` с активной парой: совпадение — идемпотентный повтор (возврат существующей записи), расхождение — доменная `ExternalIdLinkConflictError` («требуется явная деактивация (supersede)»). Замена версии payload — только явной операцией `deactivate`/`supersede`; контур обмена (шаг 5.2) обязан вызывать её осознанно.
- ✅ **Агент RFI (6.12e, закрыто 08.12.2026, шаг 4.2):** `RfiAgentService` (`list_overdue`, `run` — эскалация просроченных, журнал), единственная мутация — эскалация RFI через `RfiService.escalate`; границы автономии — константа `ALLOWED_ACTIONS = {list_overdue, escalate_rfi}` (расширение — только решением владельца); `AgentLog` (`agent_logs`, миграция `4a2e7c9f1b63`); 3 эндпоинта `/api/agents/rfi/*` под `get_current_user`; UI-секция `RfiAgentPanel`. Идемпотентность — по фактическому состоянию RFI (повторный запуск не эскалирует `escalated`).
- ⚠️ **UI агента RFI требует Bearer-токен (шаг 4.2, 08.12.2026):** 3 эндпоинта защищены `get_current_user` (требование шага), а UI логина появится только в вехе 6. До этого секция «Агент RFI» в браузере получит 401, пока в `localStorage` нет валидного `gip_token` (как временная форма входа в `AdminLLMPage`). Не блокер: smoke-проверка — через Swagger/токен.
- ⚠️ **Планировщика у агента RFI нет (шаг 4.2):** запуск только ручной (`POST /api/agents/rfi/run`). Автозапуск/cron и Telegram-напоминания — решение владельца после вехи 6 (`TASKS.md` §3, план §6).
- ⚠️ **PROVISIONAL: пути/scopes К1/К2 вниз (шаг 5.2).** `SPINE_CONTRACTS_K1_K5.md`
  фиксирует К1/К2 вниз как «планируемое (Ф3.1)». В коде используются временные
  константы `k1-backlog-v1`/`k2-frame-v1` и пути
  `…/backlog/sync/`, `…/release-stage/sync/`, scopes
  `K1→backlog:sync`, `K2→release-stage:sync`. **До прод-интеграции СОД
  определяет пути/scopes; `SPINE_CONTRACTS_K1_K5.md` правит только владелец.**
- ⚠️ **PROVISIONAL: пути/схемы К3/К4/К5 (pull, шаг 5.3).** Схемы
  `k3-sets-v1`/`k4-speed-v1`/`k5-presentations-v1`; GET-пути
  `/projects/{code}/increments/`, `/speed/`, `/presentations/` — временные
  до спеки Ф3.2/Ф3.3 СОД. Направление — **pull** (решение владельца
  09.12.2026); push-ingest и входящий ApiToken не вводились.
- ⚠️ **Циклы (Wave) К3 не моделируются (шаг 5.3):** `stage_progress`
  принимает `increments`; статусы циклов — после фиксации payload Ф3.2.
- ⚠️ **Демо-данные (шаг 5.3):** эндпоинтов создания `ReleaseStage`/
  `BacklogItem` нет; демо — `backend/scripts/seed_release_stage_demo.py`.
- ⚠️ **К1 вверх — сервисный уровень (шаг 5.2):** `ingest_k1_base_structures`
  регистрирует `ExternalIdLink` только для существующих `task`/`backlog_item`/
  `rfi`/`decision` (через `ExternalStructureResolverPort`). Приём 4A–4D
  (проекты/спецификации/ВОР) и HTTP-триггер `/api/spine/ingest/k1` появятся
  вместе с потоком импорта/линковки 4A–4D; `deliverable`/`increment` —
  `unsupported` (сущностей нет).
- ⚠️ **Прогон тестов последовательный (шаг 5.2):** `pytest backend/tests -q`;
  `pytest-xdist` в проекте нет, новых зависимостей не добавляли (отступление
  от `--parallel 4` зафиксировано в плане §7/№15).
- ✅ **Baseline ruff — 184 (проверено на `main` аудитом 5.2):** после шага 5.2
  и правок по аудиту — 184 (дельта 0, новых замечаний нет; I001 в
  `routes/__init__.py` исправлен).
- ✅ **`alembic check` чистый (09.12.2026, шаг 5.2):** миграция
  `c3d4e5f6a7b8`, голова БД обновлена; существующие значения enum не
  переименовывались.
- ℹ️ **Gateway-тесты требуют установленного пакета (шаг 4.3):** `backend/tests/test_gateway_healthz.py`, `test_gateway_tools.py`, `test_gateway_scope.py` импортируют `gip_mcp_gateway` (и `mcp==1.30.0`); без `pip install -e "gip-mcp-gateway"` падают на `ModuleNotFoundError` при сборке. Пакет установлен в dev-venv и в CI (строка в `.github/workflows/ci.yml`); skip/xfail не ставились.
- ⚠️ **Docker-проверки шага 4.3 локально не выполнялись:** `docker compose up -d --build gateway`, `/healthz`, smoke MCP-клиентом, egress (`agent_net internal: true`), `uid=10001`/read-only FS — за координатором (в сессии docker запрещён). Проверен только YAML-разбор compose.
- ✅ **Рантайм подтверждён (шаг 4.3):** установлены `gip-mcp-gateway` + `mcp==1.30.0`; Streamable HTTP реально доступен по `/mcp` (`FastMCP.streamable_http_app()` смонтирован в `/`), `FastMCP.list_tools()` и `mcp.session_manager.run()` (lifespan) работают — подтверждено живым MCP-клиентом (`initialize` + `list_tools` = 3 Tool), smoke через backend и тестами.
- ⚠️ **Долг 4.3 (а): проект в периметре gateway не проверяется.** Сервисный JWT несёт только scope (`rfi:read`/`rfi:write`/`agentlog:read`/`agentlog:write`), привязки к проекту нет: `project_id` в `GET /api/agent-gateway/agent-log` опционален (журнал по всем проектам), `POST /api/agent-gateway/*` принимает любой проект. ARCHITECTURE §7.6 п.2 и RULES §12.5.4 требуют проверку «какой проект». Сейчас допустимо (один агент, ручной запуск), но станет блокером при 2+ проектах/агентах. План: клейм `projects: [uuid…]` (или env-allowlist) + проверка в `require_gateway_scope`/роутах + обязательный `project_id` в agent-log. Аудит 4.3, «важно».
- ⚠️ **Долг 4.3 (б): JSON-лог отказа для несуществующего Tool.** MCP SDK отклоняет неизвестный Tool до `run_tool_call`, поэтому в JSON-лог попадают только отказ по профилю и ошибки backend (403 и т.п.). Критерий «лог пишет отказ» покрыт частично; тест `test_unknown_tool_rejected_without_backend` дёргает `run_tool_call` напрямую, а не живой MCP-путь. План: ASGI-middleware/обработчик ошибок поверх `/mcp` + тест на живом пути. Аудит 4.3, «важно».
- ⚠️ **`agent_logs.evidence` — JSONB без схемы (шаг 4.2):** состав (`rfi_due_date`, `previous_state`, `new_state`, `checked`, `escalated`, `failed`) фиксируется сервисом, а не БД; при расширении набора полей — согласовать формат с UI/аудитом.
- ⚠️ **`GET /api/agents/rfi/log` — `project_id` опционален (шаг 4.2):** без него журнал отдаётся по всем проектам (`limit` ≤ 200). Если появится многопроектный доступ по ролям — фильтр по проекту станет обязательным (веха 6, изоляция по `user_id`).
- ⚠️ **`GET /api/agents/rfi/overdue` не валидирует существование проекта (шаг 4.2):** как `GET /projects/{id}/rfis` — неизвестный проект даёт пустой список, а не 404.
- ⚠️ **Ветка `feat/entity-type-templates-domain`** — в паузе. Не мержить, не удалять. Решение — после пересборки дорожной карты.
- ⚠️ **GigaCode может «перебирать варианты»** — давать явные команды.
- ⚠️ **GigaCode Agent не имеет whitelist** — Auto-Approve пусто.
- ✅ **B027 (закрыто 08.12.2026, шаг 4.1):** `TaskRepository.get_by_pair` в порте объявлен `@abstractmethod` (`backend/src/domain/ports/repositories.py`); реализация `SqlAlchemyTaskRepository` не менялась.
- ⚠️ **GitHub Actions** для авто-генерации DATABASE.md / API.md — не настроены.
- ⚠️ **ESLint в frontend** — не настроен (только tsc).
- ✅ **TestGoalPremiseIdsIntegration (закрыто 08.12.2026, шаг 4.1):** fixture в `test_goals_routes.py` больше не использует `session.begin()` → COMMIT на exit; изоляция — `try/finally: await session.rollback()` (семантика как в остальных fixture).
- ✅ **Двойная конвенция enum (закрыто 08.12.2026, волна 1 — M2):** все `sa.Enum`-колонки объявлены с `values_callable`, PG-метки приведены к `.value` миграцией `b7c1e9a4d3f8`. Остаток `decision_links.link_type` закрыт отдельной задачей 08.12.2026: `values_callable` в модели + миграция `d1f3a7c95e42` (`SEQUENTIAL`→`sequential`, `PARALLEL`→`parallel`, `NESTED`→`nested`). Итого 13 из 13 enum-колонок по конвенции.
- ✅ **N+1 в TaskRepository (закрыто 08.12.2026, шаг 4.1):** `get_by_project` / `get_by_pair` / `get_overdue` / `get_upcoming` / `bulk_save` грузят premise_ids одним запросом (`fetch_premise_ids_batch`, `WHERE documents.rfi_id IN (...)`), сборка в памяти. Общая логика вынесена в `adapters/db/repositories/task_mapping.py` (`to_domain`, `fetch_premise_ids`, `fetch_premise_ids_batch`); `SqlAlchemyRfiRepository` больше не принимает `SqlAlchemyTaskRepository` и не использует его private-члены, его списки тоже батчевые. Тесты: 604 → 616 passed.
- ⚠️ **6.11a: `decision_id` в домене Task и маппинге TaskRepository** —
  отклонение от спеки `spec_week_3.md §2.1` (там связь Decision → Task
  только через FK в БД, домен Task про Decision не знает). Причина:
  smoke-тест `test_tasks_decision_id` требует доменного поля.
  Решение в 6.11e: либо узаконить (Task зависит от Decision в домене),
  либо откатить (убрать из домена и маппинга, оставить только FK в БД).
- ⚠️ **API.md не полон:** до 6.11d не включал эндпоинты Actions, Results,
  ProjectStandards, Revisions (сессии 6.10d, 6.8i). В 6.11d добавлены 21
  эндпоинт вехи 3 (итого 60 + системные). Полная сверка с фактическими
  роутерами — отдельная задача.
- ⚠️ **Pre-existing дрейф типов (до 6.12a):** `project_standards.value`
  (JSON → JSONB), `result_goals.created_at` / `standard_goals.created_at`
  (TIMESTAMP → DateTime). `alembic check` подтверждает. Миграция 6.12a
  не трогала. При `alembic revision --autogenerate` в 6.12b–e — **вручную
  вычищать** этот дрейф из генерата. Отдельная задача «fix pre-existing
  type drift» — после вехи 4. **Закрыто 09.12.2026** шагом `fix/type-drift`
  (миграция `8f3c1a7d2b64`; `alembic check` чистый).
- ⚠️ **Циклические FK `actions ↔ documents` (6.12a, осознанный риск спеки §2.3):**
  `actions.result_document_id` + `documents.trigger_action_id` порождают
  SAWarning «unresolvable cycles». Autogenerate **не сравнивает** FK этих
  таблиц. При изменении FK `actions` / `documents` — **явная миграция**
  (`op.create_foreign_key` / `op.drop_constraint`), не autogenerate.
- ⚠️ **Безопасность агентов (новое, 24.10.2026):** архитектурный паттерн
  «Agent Gateway + gip-mcp-gateway + песочница + сетевые политики»
  зафиксирован в `ARCHITECTURE.md §7.6`, `DOMAIN.md §9.2.1`,
  `RULES.md §12.5`. Реализация — в вехе 4 (агент RFI).
  До реализации — агенты работают в режиме «только чтение через
  существующий API», без прямого доступа к БД и без сторонних MCP.
- ✅ **DATABASE.md — pre-existing дубли (закрыто ранее, проверено 08.12.2026, шаг 4.1):** §2.17/§2.18/§2.19 (document_types, documents, document_versions) и второй `## 3.` в файле отсутствуют — заголовки идут 2.1…2.24 без повторов, `## 3.` один. Правок не потребовалось.
- ⚠️ **LLM-ключи (6.14, Б1):** `api_key` — **шифрование** (Fernet, ключ `LLM_ENCRYPTION_KEY` в `.env`). В БД — `api_key_encrypted` (ciphertext), `api_key_last4` (для UI). Plaintext — только в памяти `RuntimeLLMAdapter`. `.env` — не коммитить.
- ⚠️ **Светофор (6.14, В2):** `Project.data_security_level` (enum `green`/`yellow`/`red`). `RuntimeLLMAdapter.generate(prompt, system_prompt, project_id)` — читает уровень; если `red` — `ValueError`. Regex — **не** используется.
- ⚠️ **Порядок (6.14, В3):** 6.12d → 6.14a–d → 6.12e. 6.14 — **вне** вехи 3, но **в** вехе 4 (после UI RFI, до агента RFI).
- ⚠️ **6.13a–d / 6.12f — очередь после вехи 4:** дельта-подсессии (парсинг PDF/DOCX, связывание Document↔Premise, валидация, RevisionDiffPanel) + `gip-mcp-gateway`. См. `docs/context/MASTER_PIPELINE.md`. Не начинать до закрытия 6.12d и 6.14a–d.
- ✅ **`RfiRead.description` (закрыто 08.12.2026, шаг 4.1):** поле `description: str | None` добавлено в `application/dto/rfi.py`; текст обоснования (rationale предложения) возвращается в `GET /rfis/{id}` и в списке, у старых RFI — `null`. OpenAPI: единственное изменение — это поле в схеме `RfiRead`.
- ✅ **Серверная дедупликация RFI-предложений (закрыто 08.12.2026, шаг 4.1):** `RfiProposalService` после правил отбрасывает `create`-предложения, если по той же причине (`rfi_cause_decision_id`) уже есть открытый RFI (`rfi_state` не в `closed`/`registered`), и `escalate`-предложения для уже эскалированного RFI. Без поля `processed_at` и без миграции — обработанность выводится из фактического состояния RFI. UI-скрытие в `RfiProposalList` осталось, но серверный ответ уже не содержит обработанных предложений.
- ✅ **`API.md` — раздел RFI (закрыто 08.12.2026, правка по аудиту):** добавлен раздел 14 «RFI» — 8 эндпоинтов 6.12c, модель данных, состояния `RfiState`, ошибки.
- ✅ **Спека §11 vs backend 6.12c (закрыто 08.12.2026, шаг 4.1, решение владельца):** выбран вариант (а) — `spec_week_4.md` §11 приведён к §7: при эскалации выполняется только переход `rfi_state = escalated`, Action «Эскалировать» не создаётся. Поведение эндпоинта не менялось; создание Action через `ActionService` не вводилось.
- ⚠️ **`TaskRepository.bulk_save` — refresh в цикле (аудит шага 4.1, 08.12.2026):** после `save` каждый ряд обновляется отдельным `await refresh(model)` — остаточный N+1 (не по `premise_ids`, те грузятся батчем). Формулировка «N+1 в TaskRepository закрыт» относится к `premise_ids`. Исправить одним `select(TaskModel).where(TaskModel.id.in_(...))` — следующий шаг / после вехи 4.
- ⚠️ **`POST /projects/{id}/rfis/from-proposal` неидемпотентен (аудит шага 4.1, 08.12.2026):** повторное утверждение предложения создаёт второй открытый RFI по той же причине — серверная дедупликация работает только в выдаче предложений, контракт эндпоинта шагом 4.1 не менялся. Кандидат решения: 409 при уже существующем открытом RFI той же причины — согласовать с владельцем и оформить смену контракта отдельным шагом.
- ⚠️ **`Rfi.rfi_state` в TS non-null, DTO nullable (6.12d, m1):** у RFI-ряда значение всегда есть; fallback (ветка `null` → лейбл по умолчанию) — при расширении DTO.
- ⚠️ **`RfiForm` `useEffect` по `initialData` сбрасывает dirty-флаги (6.12d, m3):** после инвалидации `["rfis"]` открытая форма может потерять несохранённый ввод. Чинить при следующей правке формы.
- ⚠️ **`RfiPage` без `projectId` (6.12d, m5):** хуки disabled → `rfisLoading=true` навсегда вместо заглушки. Недостижимо: маршрут всегда с `:id`.
- ⚠️ **`RfiPage` create-ветка `if (!title) return` (6.12d, m6):** молчаливый no-op вместо ошибки (из формы недостижимо). Заменить при рефакторинге.
- ⚠️ **`handledProposals` не сбрасывается при смене `projectId` (6.12d, m7):** коллизий нет (ключи содержат UUID). Сброс — если появится смена проекта внутри страницы.
- ✅ **ПД-пресет ГИП приведён к справочнику СОД (закрыто 15.12.2026, пакет Г1+Г3):**
  прежний `PD_PRESET_19` (`backend/src/domain/value_objects/section_presets.py`)
  держал коды вне словаря СОД (`СХ`, `ИО`, `ЭС`, `ЭОМ`, `ОВ`, `ВК`, `СС`, `ГС`,
  `ТК`, `ПОД`) и не содержал кодов СОД (`ПЗУ`, `ИОС`, `ТХ`, `ТБЭ`, `ПО`, `ТКР`,
  `ЗС`) — совпадали 9 из 19. Теперь пресет — **зеркало** пресетов СОД по паре
  «стадия × тип объекта» (ПД 13/13/13/10, РД 10/11/11/2, ПП 5/5/5/5), ПП-пресет
  стал подмножеством ПД-пресета. Основание: контракт спайна
  ред. 2.5 §3.3.1/§8 Г1/Г2 и решение владельца В10.
  **↩ Уточнение 15.12.2026:** перенос кодов действующих проектов
  data-миграцией `c4e6a8b0d2f4` отменён — ревизия удалена, база пересоздана
  (журнал §5, запись «чистый старт по СОД»).
- ✅ **Судьба кодов `ЭОМ`, `ПОД`, `ЭС`, `ОВ`, `СС`, `ГС` — решена владельцем
  14.12.2026 (вопрос снят):** «старые данные ГИП не интересуют, СОД — источник
  истины, составы проекта и комплектов РД не должны отличаться»; `ПОД` по
  ПП № 87 входит в `ПОС` (отдельного раздела нет); архивы не вводятся, база
  пересоздаётся. Переносить 159 legacy-строк не нужно: чистый старт их не
  содержит (проверяется тестом `test_sod_only_sections.py`).

## 5. Журнал (Changelog)

### 01.01.2027 — 2.2 CDE-tracker: миграции с нуля и откат проверены (ветка `feat/cde-tracker`)

- ✅ **Dev-БД:** миграция `c9e1a7b3d542` применена (до этого отметка стояла на `c4e6a9d2f8b1` из ветки `feat/management-methods-p2`; переведена на общего предка `c7d3e5f9a1b2` и накачены 7 миграций); `alembic current` → `c9e1a7b3d542 (head)`, 10 таблиц `cde_*`; бэкап — `tmp/gip_assistant_before_cde_20270101.dump`.
- ✅ **Временная БД (цикл проверки 2.2):** `upgrade head` с нуля → `c9e1a7b3d542`; `downgrade c9e1a7b3d542 → b1c2d3e4f5a6` (таблицы, индексы и последовательности `cde_*` сняты полностью); повторный `upgrade head`; `downgrade base` → только `alembic_version`, enum-типов нет; `upgrade head` с base → `c9e1a7b3d542`; `alembic check` — без дрейфа. Временная БД удалена.
- ✅ **Исправлены downgrade старых миграций** (блокировали откат): `c719d9b4537e` — `DELETE FROM document_types` после `drop_table`; `d357e719c8bf` — лишний `drop_index('idx_tasks_to_section')` (индекс принадлежит `272f011cf740`); `f9eba6941cdf` и `686491cea3fd` — не снимались enum-типы `action_state`, `goal_state`, `premise_category`.
- ℹ️ **Дрейф на dev-БД:** `alembic check` показывает только объекты незамерженной ветки `feat/management-methods-p2` (`raci_assignments`, `root_cause_nodes`, `corrective_actions`, `tasks.priority` — таблицы пустые); на чистой БД дрейфа нет. Вопрос их удаления — за владельцем.

### 01.01.2027 — этап 9 CDE-tracker: готовность к переключению (ветка `feat/cde-tracker`)

- ✅ **9.2 (код).** Флаг `CDE_SYNC_FULL_ON_START` был объявлен в настройках, но не использовался: при старте APScheduler теперь ставит разовую полную синхронизацию (`cde_sync_start_full`, `_run_once(mode="full")`) — догонка после перезапуска вместо внешнего планировщика. Тесты: полная задача ставится только при `CDE_SYNC_FULL_ON_START=true`.
- ✅ **9.3 (сверка).** Новый домен `backend/src/domain/services/cde_source_compare.py` (`compare_snapshots`, `report_lines`: счётчики листов/уникальных листов/замечаний/комплектов, контрольные листы `sheet_key` по `unique_vitro_sheets`, id замечаний) и скрипт `backend/scripts/compare_cde_sources.py` (параллельно опрашивает Витрокад и СОД по настройкам, `--json`, `--limit`, коды возврата 0/1/2). Тесты `backend/tests/test_cde_source_compare.py` (6).
- ✅ **Рунбук.** `openspec/changes/cde-tracker/cutover-runbook.md` — пошаговые действия владельца по 9.1–9.4 (миграция и env, проверка старта и `cde_sync_log`, остановка Windows Task Scheduler, недельное наблюдение, сверка источников и переключение `CDE_SOURCE=streamcad`, откаты, Streamlit read-only и `openspec archive`); `tasks.md` — аннотации 9.2–9.4 и отметка о созданном PR #18.
- ✅ **Проверки.** pytest 406 passed / 4 skipped (CDE + сторожевые/матрица ролей), ruff по изменённым файлам 0.
- ➖ **Не выполнено (нужен прод/СОД/владелец).** 9.1 пилот и подпись чек-листа; 9.2 переключение на проде и недельное наблюдение; 9.3 включение `StreamCadAdapter` при доступном API данных СОД и сверка на живом API; 9.4 Streamlit read-only, закрытие входа и `openspec archive cde-tracker`.

### 01.01.2027 — CDE-tracker: этапы 1–8 change `cde-tracker` и документация (ветка `feat/cde-tracker`)

- ✅ **Что сделано.** Ветка `feat/cde-tracker` (12 коммитов `b6f3af0..73c825f`): перенесено ядро vitro-tracker (`vitro_core`, без Streamlit) и `DataCatalogService`; 10 таблиц `cde_*` (миграция `c9e1a7b3d542`, `project_id` → `projects.id`, к реальной БД не применялась); адаптеры источников `VitroSharePointAdapter` (прежние подключения Витрокада) и `StreamCadAdapter` (контракт СОД), APScheduler + ручная синхронизация + журнал `cde_sync_log`; API `/api/cde/*` — 24 маршрута (реестр с фильтрами, поиском и серверной сортировкой, справочники, аналитика, категории с optimistic lock → 409, план выдачи комплектов — шаблоны/загрузка/сроки/выгрузка/«Обновить статусы», экспорт Excel/PDF и форматированный XLSX); SPA-раздел `/projects/:id/cde` (7 вкладок, фильтр-бар, URL-состояние, виртуализация и сортировка реестра, кнопки экспорта, конфликт версий — тост и перечитывание, наблюдатель read-only). Закрыты задачи 1–3, 4.1–4.4, 5, 6.1–6.2, 7, 8 в `openspec/changes/cde-tracker/tasks.md`.
- ✅ **Документация (этап 9.4, док. часть).** `docs/context/API.md` — раздел «CDE-tracker» (маршруты, фильтры, ошибки, окружение, фронтенд); `docs/context/DATABASE.md` — §2.51 (таблицы `cde_*`, индексы, миграция `c9e1a7b3d542`); новый справочник пользователя `docs/CDE_TRACKER_GUIDE.md` (ссылка в `docs/README.md`); `CONTEXT.md` 2.27, `TASKS.md` 2.43.
- ✅ **Проверки.** pytest 398 passed / 4 skipped (CDE + сторожевые/матрица ролей), ruff по изменённым файлам 0; frontend `tsc -b` и `npm run build` успешно, `lint` 0 ошибок (16 предупреждений), `node --test` 179, Vitest 74.
- ➖ **Не выполнено / не проверено.** Этап 9: пилот и подписанный чек-лист (9.1), остановка Windows Task Scheduler на проде (9.2), включение `StreamCadAdapter` при доступном API СОД (9.3), перевод Streamlit в read-only и архивация change (9.4, эксплуатационная часть). E2e-замер отклика на 68k и e2e двух сессий не запускались (нет стенда/сценария). Миграция `c9e1a7b3d542` к dev/prod БД не применялась; пуш и мерж в `main` не выполнялись.

### 28.12.2026 — S3-хвосты на проде: тик СОД, cron экспорта, проверка ГИП, ключи (`main`)

- ✅ **Тик СОД `s3-sync-full` 02:00 MSK работает.** Beat active, `NRestarts=0`: `Scheduler: Sending due task s3-sync-full` в 02:00:00 MSK; celery succeeded `4` в 02:00:31; `SyncState` 4 проектов `generation=3`, `last_full_sync_at=2026-12-27 23:00:31 UTC` (обновился сам, было 19:32:02 UTC 27.12), `dirty=False`, `err=0`; `SyncLog` +4 `out/info/gen=3`, добавлена запись `id=13` о подтверждении тика. В `sod-assistant-sync` 12 объектов / 4509 Б.
- ✅ **Cron резервного экспорта.** `/usr/local/bin/s3-export-backup-daily.sh` + `/etc/cron.d/s3-export-backup`: `30 3 * * * root ... >> /var/log/s3-export-backup.log 2>&1` (сервер MSK, 03:30 после синка 02:00); ротация — только каталоги `YYYYMMDD` старше 30 дней внутри `/var/backups/s3-export/<bucket>/`. Ручной запуск 28.12: `sod-assistant-sync` 12/4509 + `_manifest.json`, `gip-assistant-storage` 0/0 + `_manifest.json`.
- ➖ **ГИП — файлов 0.** `document_versions=0`, `premises=0`, `documents=0` (projects=1), uploads 0, бакет `gip-assistant-storage` `KeyCount=0`; `/api/health` 200, `/api/ready` ok (`db/storage/llm`); сервис active. Ничего не создавалось; чек-лист после первого реального файла — в отчёте.
- ➖ **Ключи не менялись.** `s3-keys-new.env` отсутствует; нужны отдельные сервисные ключи Cloud.ru (СОД → `sod-assistant-sync`, ГИП → `gip-assistant-storage`) и замена env с бэкапами/рестартом/проверкой; старые ключи не отзывались. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\s3-backlog-2026-12-28.md`.

### 27.12.2026 — рекомендации по S3: расписание СОД, версионирование/бэкап бакетов, ключи, чек-лист ГИП (`main`)

- ✅ **A (СОД).** Плановый beat работает: `s3-sync-dirty` (15 мин) и `s3-sync-inbox` (5 мин) реально отправляются beat и выполняются воркером (succeeded: 0 — изменений данных нет); `s3-sync-full` по расписанию 02:00 Europe/Moscow, следующий тик 28.12.2026 02:00 (ещё не наступил); `SyncState` gen=2, `last_full_sync_at=2026-12-27 19:32:02 UTC`, `SyncLog` 8 записей, ошибок 0; исправлений не потребовалось.
- ✅ **B (бакеты).** `sod-assistant-sync`: 12 объектов / 4509 Б (без изменений), versioning Enabled; `gip-assistant-storage`: 0 объектов, versioning включено (None → Enabled); скрипт `/usr/local/bin/s3-export-backup.py` установлен, пробный экспорт в `/var/backups/s3-export/<bucket>/20261227/` (12 объектов + `_manifest.json`, 112K); cron не ставился.
- ➖ **C (ключи).** Общие ключи СОД/ГИП не менялись; новых ключей/файла нет, IAM API/CLI недоступны — владельцу нужны отдельные сервисные ключи Cloud.ru для СОД и ГИП (инструкция в отчёте).
- ➖ **D (ГИП HTTP).** Сквозной upload/download через API/UI не выполнялся (в БД 0 документов/версий, безопасного тестового маршрута нет) — чек-лист после первого реального файла в отчёте; адаптер S3 проверен ранее.
- ➖ **Не проверено:** плановый `s3-sync-full` 02:00 28.12.2026, HTTP upload/download ГИП, ротация ключей. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\s3-recommendations-2026-12-27.md`.

### 27.12.2026 — ГИП storage переключён на S3 (Cloud.ru `gip-assistant-storage`, `ru-central-1`) (`main`)

- ✅ **Бакет.** Ключами из локального `.env` СОД (без печати значений): `https://s3.cloud.ru`, `ru-central-1`, бакет `gip-assistant-storage` — отсутствовал (404), создан `create_bucket(LocationConstraint=ru-central-1)` → OK, голова OK. Приватность: анонимный `head_bucket` — 400, анонимный `list` — ошибка авторизации, ACL — только владелец FULL_CONTROL, bucket policy нет. Тестовая запись/чтение/удаление — OK; бакет пуст.
- ✅ **Инвентаризация/бэкапы.** Прод-ГИП до: `STORAGE_BACKEND=local`, `STORAGE_LOCAL_DIR=<GIP_DEPLOY_ROOT>/data/uploads` — файлов 0 (0 Б); БД: `document_versions` 0 (колонка `s3_key`), `premises` 0; unit читает `<GIP_DEPLOY_ROOT>/.env` (600, gip:gip, 1694 Б). Бэкапы: `/var/backups/gip-s3-storage-20261227-223606/` — `env.gip-assistant` (600, 1694 Б) и `gip-db-gip_assistant.sql.gz` (18 749 Б, `gzip -t` OK). Копировать в бакет нечего (0 файлов, расхождений 0).
- ✅ **Переключение.** В `<GIP_DEPLOY_ROOT>/.env` (600, gip:gip, 1941 Б): `STORAGE_BACKEND=s3` (заменено), добавлены `S3_ENDPOINT_URL=https://s3.cloud.ru`, `S3_REGION=ru-central-1`, `S3_BUCKET=gip-assistant-storage`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` (значения не печатались); `STORAGE_LOCAL_DIR` оставлен. `systemctl restart gip-assistant.service` — active, `NRestarts=0`, ошибок в логах нет; `/api/health` 200, `/api/ready` 200 (`db/storage/llm: ok`).
- ✅ **Проверки S3.** До переключения S3-адаптер ГИП проверен локально (save/open/exists/presigned HTTP 200/delete — OK); после переключения на проде: `storage_backend=s3`, save→exists→open (25 Б, совпало)→presigned HTTP 200→delete, exists=False; локальные uploads — 0 файлов, не удалялись. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\gip-s3-storage-2026-12-27.md`.
- ➖ **Не проверено:** загрузка/скачивание через HTTP-API с созданием записи в БД (файлов/записей не было). Откат: вернуть `env.gip-assistant` из бэкапа в `<GIP_DEPLOY_ROOT>/.env` (600, gip:gip) → restart → health/ready.

### 27.12.2026 — S3 на проде: синхронизация СОД включена (12 объектов), ГИП storage не переключён (`main`)

- ✅ **СОД S3 Data Lake включена (по подтверждению владельца).** Ключи перенесены из локального `.env` СОД (без печати значений) в `<SOD_DEPLOY_ROOT>/.env` и `/etc/sod-celery.env` (600): `S3_ENDPOINT=https://s3.cloud.ru`, `S3_BUCKET_NAME=sod-assistant-sync`, `S3_REGION=ru-central-1`, `S3_SYNC_ENABLED=true`, `S3_ACCESS_KEY`/`S3_SECRET_KEY`. Бэкапы до изменений: `/var/backups/sod-s3-enable-20261227-213154/` — `sod-db-streamcad_db.sql.gz` (1 701 526 Б gz / 11 845 409 Б SQL, `gzip -t` OK), копии обоих env (600), `celery_agent_builder_beat.py.bak`. Миграция `storage.0034` уже применена. `gunicorn`, `celery`, `celery-beat-agent-builder` — active, `NRestarts=0`. Полная выгрузка: 4 проекта → 12 объектов в бакете (4×3 `projects/{slug}/outbox/...`, 4 509 Б); `SyncState` gen=1, dirty=False, err=0; `SyncLog` 4 `out/info`, ошибок 0. В `/etc/sod/celery_agent_builder_beat.py` (вне git) whitelist расширен задачами `sync_all_projects_to_s3`, `sync_s3_full`, `process_s3_inbox` — в активном расписании появились `s3-sync-dirty/full/inbox` (ранее beat фильтровал только `agent_builder.*`).
- ⚠️ **Найден предсуществующий баг СОД (код не менялся):** `storage/tasks.py:104` — `timezone.now()` без `from django.utils import timezone` → `sync_s3_full()` после выгрузки проектов падает с `NameError` на `last_full_sync_at` (поле NULL; дневная `s3-sync-full` будет логировать ошибку после выгрузки). Нужен отдельный фикс (ветка/патч).
- ➖ **ГИП storage — не переключён.** Факты: `STORAGE_BACKEND=local`, `STORAGE_LOCAL_DIR=<GIP_DEPLOY_ROOT>/data/uploads` (0 файлов), в БД `document_versions` 0 строк / `premises` 0 строк; 0 файлов → миграция не нужна, но нет отдельных ключей/бакета ГИП (ключи СОД делить нельзя по §3.7.1) и отдельного подтверждения владельца. План: отдельный бакет/префикс и ключи ГИП (`STORAGE_BACKEND=s3`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`) → restart `gip-assistant` → `/api/health`/`/api/ready` → smoke upload/download; откат — `local` + restart.
- ➖ **Не проверено:** следующий автоматический тик beat (dirty/full/inbox), dirty-сигналы на изменении данных, живой браузер. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\s3-enable-2026-12-27.md`; чужие untracked и прод-код не трогались. Коммит docs — в отчёте.

### 27.12.2026 — включение S3 на проде: остановлено на шаге 0 (нет реквизитов S3), прод не менялся (`main`)

- ✅ **Шаг 0 (read-only проверка прода, SSH <SSH_USER>@<SERVER_HOST>).** В `<SOD_DEPLOY_ROOT>/.env` (600) нет `S3_*`/`STORAGE_*` (`S3_SYNC_ENABLED` не задан → дефолт `False`); в `/etc/sod-celery.env` только `AGENT_BUILDER_GIP_*`; в `<GIP_DEPLOY_ROOT>/.env` (600) — `STORAGE_BACKEND=local`, `STORAGE_LOCAL_DIR`, `S3_*` нет; `docker` не установлен, MinIO-процессов/каталогов нет, порты 9000/9001 не слушаются, `mc` без конфига; ключей в `~/.aws/credentials`, `~/.s3cfg`, env root нет. Миграция СОД `storage.0034_s3_sync_models` применена; проектов 4, `SyncState` 0; `gunicorn`, `celery`, `celery-beat-agent-builder`, `gip-assistant` — active; ГИП `current -> 1f99c39`, `/api/health` ok, `/api/ready` (db/storage/llm) ok. В рабочем дереве СОД на проде — `M requirements.txt` и untracked (`.env.bak.llm-price-20261227-142622`, `ml_models/`) — не трогались.
- ➖ **Границы.** S3 не включался: `.env` не правились, миграции/запуски task/сервисы не трогались (перезапуск не нужен), бэкапы не создавались (нечего откатывать), ГИП storage не переключался (`local`). Секреты не печатались. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\s3-enable-2026-12-27.md`.
- ➖ **Нужно от владельца.** Для СОД: `S3_ENDPOINT`, `S3_BUCKET_NAME` (топология `projects/{slug}/outbox|inbox/...` по `docs/S3_SYNC_PLAN.md` §3.1), `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` + приватность/SSE/версионирование бакета; для ГИП: `STORAGE_BACKEND=s3` + `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` (отдельный комплект ключей по §3.7.1). Прод-изменений и коммитов кода нет; сихронизация docs — этот журнал и шапка 2.38.

### 27.12.2026 — синхронизация гайда и интеграции с моделью компании: Cloud.ru `GigaChat/GigaChat-4-708B-A41`, тарифы, выдачи (`main`)

- ✅ **Что изменено.** `docs/AGENT_BUILDER_GUIDE.md`: строки ~66–67 — модель для всех ИИ и графов берётся из настроек компании СОД (`/ai/settings/`, `CompanyAISettings`), модель в узле/шаблоне/политике должности (primary/fallback) игнорируется; компания 1 — `llm_provider=openai_compatible` → Cloud.ru, `GigaChat/GigaChat-4-708B-A41` (с префиксом вендора), `base_url` `https://foundation-models.api.cloud.ru/v1`, резервная — `GigaChat-2-Max`. Раздел «Модель, тариф и лимиты»: убрано «фактически пилот на GigaChat-2-Max (ключа Cloud.ru нет)»; модель компании — Cloud.ru `GigaChat/GigaChat-4-708B-A41` через `openai_compatible` (ключ Cloud.ru задан в настройках компании), в `LLMCallLog` провайдер `openai-compatible`, модель ответа `GigaChat-4-708B-A41B:4.0.17.11`, смена модели — только в настройках компании; тарифы — 10 пилотных нулевых записей в `AI_LLM_PRICE_TABLE` (в т.ч. `openai-compatible/GigaChat/GigaChat-4-708B-A41` и `…/GigaChat-4-708B-A41B:4.0.17.11`), при отсутствии тарифа стоимость «неизвестно», отказ `cost_unknown` при лимите стоимости — только в контуре координатора `SkillRun`; лимиты должности 150.00 / 1800 с / 3 (`parallel_tasks` не применяется), действует более строгий из лимитов графа и должности — без изменений; выдачи — всего 304 = 300 active + 4 pending (260 пилотных активных v2; старые 6 навыков и 44 выдачи сохранены: 40 active + 4 pending), пометка «пилотная активация, не экспертная аттестация» сохранена. `docs/AGENT_BUILDER_INTEGRATION.md` (§11): модель узла `GigaChat-4-708B-A41` игнорируется, действует модель компании — Cloud.ru `GigaChat/GigaChat-4-708B-A41` через `openai_compatible`. `docs/context/TASKS.md`: шапка 2.37, запись в §1 и этот журнал.
- ✅ **Проверки.** Документы — Markdown, рантаймом не раздаются; код, миграции, фронтенд и прод не менялись. Grep по `docs/AGENT_BUILDER_GUIDE.md` и `docs/AGENT_BUILDER_INTEGRATION.md`: устаревших фраз «ключа Cloud.ru нет», «фактически пилот на GigaChat-2-Max», «6 записей», «настроены на GigaChat-2-Max» (в контексте действующих графов) не осталось; `git diff --check` — чисто.
- ✅ **Коммит и пуш.** `docs(agent-builder): синхронизировать гайд и интеграцию с моделью компании Cloud.ru GigaChat-4 и тарифами (27.12.2026)` — явные пути (`docs/AGENT_BUILDER_GUIDE.md`, `docs/AGENT_BUILDER_INTEGRATION.md`, `docs/context/TASKS.md`); `git push origin main` — обычный (без force); хеш коммита — в отчёте оркестратору. Чужие untracked-файлы не трогались.

### 27.12.2026 — актуализирована инструкция пользователя `docs/AGENT_BUILDER_GUIDE.md` (ветка `docs/agent-builder-guide-full`)

- ✅ **Что изменено.** `docs/AGENT_BUILDER_GUIDE.md` дополнен под текущее состояние: 27 шаблонов = 3 встроенных (`builtin:*`, метка «СОД») + 24 должностей института (`institute:<code>`, метка «Институт», `position_code`); группы «Встроенные шаблоны СОД» / «Агенты института (шаблоны должностей)» на вкладке «Агенты» и в форме запуска; создание графа из шаблона должности и авто-привязка к должности в СОД; запуск/история/трасса/HITL; хранение графов и запусков в СОД и видимость в обоих продуктах; независимость СОД от ГИП; ссылка на полную справку <https://stream-cad.ru/help/ai-agents/>; пилотный статус навыков (258 v2 активированы как пилот по решению владельца — не экспертная аттестация; 1223 нормы «TODO: проверить»; 6 старых навыков сохранены); модель (политика GigaChat-4-708B-A41, фактически пилот на GigaChat-2-Max), нулевые пилотные тарифы и лимиты 150.00 / 1800 с / 3.
- ✅ **Проверки.** Документ — Markdown; рантаймом не раздаётся (`git grep AGENT_BUILDER_GUIDE` по коду — только документы), деплой ГИП не требуется; структура и числа сверены с кодом СОД (`agent_builder/services/templates.py`, `institute/domain/agent_tools.py`, матрица навыков) и прод-БД СОД на 27.12.2026. Отчёт: `C:\Users\abelo\Stream Harness\_analysis\help-ai-agents-full-2026-12-27.md` (вне репозитория).
- ➖ **Границы.** Код, тесты и прод ГИП не менялись; правка только документационная (docs/* в .gitignore — файлы добавлены через `git add -f`).

### 26.12.2026 — приёмочная независимая ревизия `institute-agent-skills` (СОД-волны 1–4 + адаптация ГИП) — APPROVE

- ✅ **Приёмка.** Внешний Аудитор chat.z.ai был недоступен — независимую внутреннюю ревизию провёл отдельный эксперт-ревьюер (в реализации не участвовал, read-only по репозиториям). Отчёт сохранён побайтово: `docs/audit/2026-12-26-institute-agent-skills.md` (SHA-256 копии совпадает с исходником; в конце отчёта — повторная проверка дельты).
- ✅ **Диапазоны.** СОД: `128fa74..6cd79ce`, `6cd79ce..a3caf3b`, `a3caf3b..55f1ec4`, `55f1ec4..26b0945`; ГИП: `2451b80..c9a8e79` (адаптация к 27 шаблонам: 3 `builtin:` + 24 `institute:<position_code>`, UI, фикстуры/тесты).
- ✅ **Вердикт.** СОД-волны 1–3 и ГИП — APPROVE; волна 4 на `55f1ec4` — CHANGES REQUIRED (1 MAJOR: авто-привязка графа из шаблона должности работала лишь на одном пути создания и не была покрыта тестом); после исправлений `17ccae3`, `26b0945` повторная проверка дельты `55f1ec4..26b0945` — **APPROVE: 0 BLOCKER / 0 MAJOR / 0 новых MINOR**. 5 перенесённых MINOR остаются в бэклоге (не блокируют).
- ➖ **Границы.** Ревизия read-only: код, ветки и прод не менялись. Merge в `main` (ff-only), push и выкладка — отдельным шагом после приёмки; импорт реестра v2 в прод-БД СОД не выполнялся (отдельное решение владельца).

### 26.12.2026 — шаблоны должностей «Агенты института» из К7: ГИП понимает 27 шаблонов (3 builtin + 24 institute) и старые 3 (ветка `feat/institute-agent-templates`)

- ✅ **Контекст.** Волна 2 СОД (`agent_builder/services/templates.py`, `external_api/k7_templates.py` → `GET /api/v1/agent-builder/templates/`) добавила к 3 файловым `builtin:*` 24 шаблона должностей `institute:<position_code>`: `count` стал 27, у institute-карточек появился ключ `metadata` (`position_code`, `title`, `origin`, `functions`, `disciplines`, `stages`, `catalog_url`), `graph_json` — валидный workflow `start → llm → end` (роль-промпт должности, модель `GigaChat-4-708B-A41`, без инструментов). Конверт ответа `{schema_version:"agent-builder-v1", templates, count}` и формат builtin-карточек не менялись.
- ✅ **Backend ГИП (без изменения контракта).** Порт/DTO/адаптер уже были префикс-агностичны: `AgentBuilderTemplateList.from_payload` и `AgentBuilderTemplateListResponse` (`extra="allow"`, `templates: list[dict]`) сохраняют `metadata` и неизвестные id, BFF `GET /api/agent-builder/projects/{id}/templates` отдаёт `raw` как есть (`to_dict()` → `dict(self.raw)`), `POST .../graphs` принимает `graph` из шаблона без подмены id. Код backend не менялся — только тесты/фикстура.
- ✅ **Frontend.** Новый `frontend/src/lib/agentTemplates.ts`: `templateOrigin` (`builtin:`/`institute:`/`other` — неизвестные id не теряются), `templateSourceLabel` («СОД»/«Институт»), `templateOptionLabel` («Шаблон (Институт): …»), `groupAgentTemplates` (группы builtin → institute → other, порядок карточек как в ответе К7). `AgentBuilderPage.tsx`: при отсутствии графов показывает все шаблоны двумя группами «Встроенные шаблоны СОД» и «Агенты института (шаблоны должностей)» со счётчиками (`data-testid="agent-template-count"`), бейджем источника и `position_code` у institute; кнопка «Создать граф» у institute шлёт `POST .../graphs` с `name/description/mode/graph` шаблона как есть (без id и без замены на builtin). `AgentBuilderTemplate` в `agentBuilderApi.ts` получил необязательный `metadata`. `AgentRunLauncher.tsx`: цель institute-шаблона помечена «Шаблон (Институт): …», value остаётся `template:institute:<code>`; запуск создаёт граф из `graph_json` должности и запускает его версию (существующий поток). OBSERVER — без кнопок создания, как прежде.
- ✅ **Фикстуры/тесты.** Новый `backend/tests/fixtures/k7/templates.response.json` — фактический ответ К7 (27 шаблонов, сгенерирован из `agent_builder.services.templates.builtin_templates()` СОД HEAD `14b2870`, та же волна 2); `manifest.json` дополнен его SHA-256. `test_agent_builder_k7_contract.py`: +2 теста (состав 27 = 3+24, `metadata`/`graph_json` должности; DTO принимает новый список, старые 3 и неизвестный id), `list_templates` в клиентском контрактном тесте; `test_agent_builder_port.py` и `test_agent_builder_bff.py`: +2 теста (passthrough 27 с `metadata` и старых 3 через BFF). Frontend: `tests/agent-templates.test.ts` (4 node-теста), `page.test.tsx` +3 (27 в двух группах с метками, старые 3, создание из `institute:`), `workspace.test.tsx` +1 (запуск institute-шаблона), `e2e/agent-workspace.spec.ts` +1 (реальный Chromium: 27 шаблонов, группы/бейджи «СОД»/«Институт», создание графа из `institute:rail-engineer` — тело `POST .../graphs` = граф должности как есть, без `id`). Старый список 3 обрабатывается: одна группа builtin, `metadata` не требуется.
- ✅ **Проверки (26.12.2026).** `ruff check` по изменённым py — `All checks passed!`; `pytest` целевых модулей agent_builder (`test_agent_builder_k7_contract.py`, `test_agent_builder_contract_flow.py`, `test_agent_builder_bff.py`, `test_agent_builder_port.py`, `test_agent_builder_client.py`, `test_agent_builder_service.py`) — 118 passed, 1 предсуществующий warning (mock-based, без сети/СОД/LLM); `npm run lint` — 0 errors, 13 предсуществующих warnings (272 файла); `npm run build` (`tsc -b && vite build`) — OK (`index-Cyhey1Dq.js` 2 068.84 kB / gzip 578.29 kB); `npm test` — `node --test` 163 passed (159+4) + Vitest 69 passed в 8 файлах (65+4); `npm run test:e2e` — 2 passed (chromium, 9.2 s).
- ✅ **Доки.** Эта запись; `docs/AGENT_BUILDER_INTEGRATION.md` — §6 (группировка/метки шаблонов) и §10 «Шаблоны» + новый §11 (шаблоны института); `docs/context/CONTEXT.md` — версия 2.26, строка 19.
- ➖ **Остаётся.** Байтовый паритет `templates.response.json`/`manifest.json` с СОД-стороной (`agent_builder/contracts/k7/` в СОД пока без файла шаблонов) — проверяет оркестратор; выкладка/мерж в `main` — после приёмки и выкладки СОД-бэкенда. `main`/прод не тронуты.

### 26.12.2026 — вкладки проекта без горизонтального скролла, памятка «Как создать агента: 5 шагов», инструкция и раздел о независимости/синхронизации (ветка `fix/project-tabs-overflow`)

- ✅ **Лента разделов проекта (`ProjectSectionNav.tsx`).** Подписи: «Управленческие решения» → «Упр. решения», «Задачи и действия» → «Задачи» (остальные 14 без изменений). Контейнер: `flex min-h-row-comfort flex-wrap items-center gap-0.5 py-1.5` (+ `data-testid="project-sections"`), классы `overflow-x-auto overflow-y-hidden` убраны; пункты `inline-flex h-7 shrink-0 items-center whitespace-nowrap rounded-md px-2 text-[13px]` (28 px ≥ 28); удалены `ref`/`scrollIntoView`/`useEffect`. Активная подсветка (`bg-secondary font-medium`, `aria-current="page"`) и скрытие «Агенты» при `availability === false` сохранены.
- ✅ **Памятка «Как создать агента: 5 шагов».** Новый `frontend/src/components/agent-builder/AgentBuilderGuide.tsx` — сворачиваемый блок на нативном `<details open>` (раскрыт по умолчанию, `<summary>`, клавиатурно доступен): 5 шагов + фраза «Графы и запуски хранятся в СОД: созданное в СОД видно здесь, а созданное здесь — в СОД.». Встроен в `AgentWorkspacePage` (вкладка «Запуски и история» раздела «Агенты»).
- ✅ **Документы.** Новый `docs/AGENT_BUILDER_GUIDE.md` — практическая инструкция пользователя (из шаблона/с нуля, запуск, HITL, трасса/replay, где хранятся данные, права, частые ситуации). `docs/AGENT_BUILDER_INTEGRATION.md` — новый §10 «Независимость СОД и синхронизация» (СОД самодостаточен, ГИП — необязательный клиент, единое хранилище в СОД без копий и очередей, `source='gip'` для инструментов ГИП, единые встроенные шаблоны, таблица «ситуация → СОД/ГИП»). `docs/UX_GUIDE.md` §5.3 актуализирован (16 пунктов, короткие подписи, `flex-wrap`, без скролла и автопрокрутки). `CONTEXT.md` — версия 2.25, строка 18 в таблице «Что сделано».
- ✅ **Тесты.** Новый `frontend/tests/agent-builder/project-section-nav.test.tsx` (3: 16 подписей и href, отсутствие старых подписей; `flex-wrap` без `overflow-x-auto`/`overflow-y-hidden`, `h-7`/`px-2`/`text-[13px]`/`gap-0.5`, активный `aria-current`; скрытие «Агенты» при `false`, возврат при `true`/неизвестном). `workspace.test.tsx` +1 (блок-памятка: `DETAILS`, 5 `listitem`, фраза про СОД, сворачивание/раскрытие кликом). `e2e/agent-workspace.spec.ts` — в существующий сценарий добавлены проверки памятки и ленты в реальном Chromium: 16 ссылок, новые подписи, `flex-wrap`, `overflow-x: visible`, `scrollWidth ≤ clientWidth`, все ссылки в границах контейнера; 1280 px — 1 строка, 900 px — ≥2 строки.
- ✅ **Проверки (26.12.2026).** `npm ci` — exit 0; `npm run lint` — 0 errors, 13 warnings (предсуществующие), 270 файлов; `npm run build` (`tsc -b && vite build`) — OK (`index-CxU9dOjQ.js` 2 067.32 kB / gzip 577.83 kB, `index-5ZjxQtU8.css` 117.31 kB / gzip 19.45 kB); `npm test` — `node --test` 159 passed + Vitest 65 passed (8 файлов; было 61 + 7, добавлено 4); `npm run test:e2e` — 1 passed (chromium, 9.2 s). Backend не менялся.
- ✅ **Границы.** Прод не трогался, живой стенд СОД/LLM не поднимался; визуальный осмотр страницы глазами не выполнялся — раскладка ленты проверена в Chromium программно на 1280 и 900 px. Чужой untracked `gip-assistant_plan_waves_M1-M5.md` не трогался. Хеши коммитов — в отчёте оркестратору.

### 26.12.2026 — закрыты необязательные находки аудита этапа 2 (F-1, F-2, F-3, F-6а); F-4, F-5, F-6б–з — в бэклоге (ветка `feat/agent-builder-integration`)

- ✅ **F-1 (MINOR, СОД) — `GraphEditor.tsx` ≤ 800 строк.** Файл 803 → 780 строк: чистые проекции холста вынесены в новый модуль `frontend/agent-builder-editor/src/canvas/flowView.ts` (93 строки: `buildFlowNodes`, `buildFlowEdges`, `issueLevelForNode`), поведение не менялось. Пакет: `npm ci`, `lint`, `typecheck`, `test` — 24 файла / 266 тестов passed, `build` — OK; tarball перепакован (`npm run pack:tarball`): SHA-256 `573288CF44F386874F62A78AF4BE44ECA342A367C672FFEB89950C77AD389A59`, 67 917 байт; скопирован байт-в-байт в ГИП `frontend/vendor/sod-agent-builder-editor-0.1.0.tgz` (SHA-256 обоих совпал); `integrity` обновлён в `frontend/package-lock.json` ГИП и `frontend/agent-builder/package-lock.json` СОД, `npm ci` ставит новый tarball. Хост СОД: `npm ci`, `lint`, `typecheck`, `test` — 3 файла / 23 теста passed, `build`, `size` — PASS (JS gzip 148.2 KiB ≤ 250, CSS gzip 4.9 KiB ≤ 50), `test:e2e` — 2 passed. ГИП frontend: `npm ci`, `build` — OK (`index-DX9os3Qp.js` 2 066.14 kB / gzip 577.59 kB), `lint` (oxlint) — 0 errors, 13 предсуществующих warnings, `test` — `node --test` 159 passed + Vitest 61 passed (7 файлов), `test:e2e` — 1 passed.
- ✅ **F-2 (MINOR, ГИП, спека) — шаблоны своей компании вне объёма v1.** `openspec/changes/gip-agent-builder-integration/specs/agent-builder-external-api/spec.md`: Requirement «Чтение графов и шаблонов» и сценарий «Список шаблонов» — `GET templates/` отдаёт только глобальные встроенные шаблоны; шаблоны своей компании — вне объёма v1 (отдельное изменение); обещание «и шаблоны своей компании» убрано. Синхронно в СОД: `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` ред. 1.3 — §3 (реестр маршрутов), §3.1, журнал. `openspec validate gip-agent-builder-integration` — valid. Change не архивировался (следующий шаг).
- ✅ **F-3 (INFO, СОД) — порядок проверок `POST runs/`.** Код не менялся (вариант «уточнить в К7 §5.1»); в `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` §5.1 (ред. 1.3) зафиксирован фактический порядок: токен (`401`) → scope `agent:run` (`403`) → `Idempotency-Key` (`422 idempotency_key_required` / `422 payload_rejected`) → `parse_run_create` (схема тела → `422`) → хеш `payload_hash` и поиск ключа (`200` повтор / `409 idempotency_conflict`) → `parse_context` (`422`) → `project_external_id` по реестру (`404`) → версия графа (`404`) → валидация графа и создание запуска (`422 invalid_graph` / `201`). Повтор с невалидным телом → `422`, а не `409`.
- ✅ **F-6а (INFO, ГИП) — гонка `Idempotency-Key` в gateway.** `backend/src/adapters/api/routes/agent_gateway_tools.py` (`create_task`, `update_task`): запись задачи и аудит-запись ключа — внутри `session.begin_nested()` (SAVEPOINT); при `IntegrityError` частичного UNIQUE `uq_agent_tool_audit_idem` SAVEPOINT откатывается (дубль задачи не остаётся), запись перечитывается `find_by_idempotency_key` и возвращается сохранённый replay-ответ (`_replay_write`: тот же хеш → ответ победителя + аудит `status="replayed"`, другой хеш → `409`). Ручного `session.commit()` нет — сессией управляет зависимость `get_db_session`. Тесты `backend/tests/test_agent_gateway_tools.py`: `test_create_task_idempotency_race_returns_replay_not_500`, `test_create_task_idempotency_race_other_body_409`, `test_update_task_idempotency_race_returns_replay_not_500` (эмуляция гонки: проверка проигравшего не видит запись победителя, вставка ключа → `IntegrityError`; проверено: нет 500, ответ = ответ победителя, одна задача, аудит `ok`+`replayed`, SAVEPOINT откатан). `ruff check` по изменённым py — `All checks passed!`; pytest 10 модулей gateway/agent_builder — 200 passed, 2 skipped (skip — env-значения стража).
- ➖ **Остаётся в бэклоге (принятые наблюдения, не исправлялись):** F-4 (INFO, СОД) — `sod_core/settings.py` 850 строк; F-5 (INFO, ГИП) — `backend/src/adapters/api/dependencies.py` 1446 строк; F-6б–з (INFO, оба репо) — доверие `approval_id`, одно `approve` на все write-вызовы, атрибуция HITL из тела `resume`, неидемпотентный `POST graphs/`, in-memory `runKeys`, общий abort in-flight `createRun`, кросс-репо тест с реальным `parse_run_create`.
- ✅ **Документы:** `docs/AGENT_BUILDER_INTEGRATION.md` (§4.2 — гонка → replay; §6 — sha256/размер tarball; новый §9 — находки и проверки), `docs/context/TASKS.md` (эта запись, версия 2.31); СОД: `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` (ред. 1.3), `docs/PROGRESS.md`. Отчёт аудита не менялся.
- ✅ **Коммиты и пуш.** ГИП: `c5ff43a` — `fix(agent-gateway): replay при гонке Idempotency-Key (F-6а)`, `2aee4d6` — `docs(openspec): F-2 — шаблоны компании вне объёма v1`, `ba8443c` — `chore(agent-builder): F-1 — перепакованное ядро редактора 0.1.0 и lock`, docs-коммит (эта запись + `AGENT_BUILDER_INTEGRATION.md`; хеш фиксируется в отчёте оркестратору). СОД: `8296dbb` — `fix(agent-builder): F-1/F-2/F-3 — лимит строк ядра, порядок проверок K7 и шаблоны` (ядро + tarball + lock + К7 ред. 1.3), docs-коммит (`docs/PROGRESS.md`; хеш — в отчёте оркестратору). Ветки запушены обычным `git push` (без force/тегов): `origin/feat/agent-builder-integration == HEAD` ГИП, `origin/feat/agent-builder-k7 == HEAD` СОД (проверено `git ls-remote`); `origin/main` не тронут (ГИП `9debf3d`, СОД `7638d16`). Merge в main, архивирование change, деплой и миграции прода не выполнялись.

### 26.12.2026 — приёмочный аудит этапа 2 `gip-agent-builder-integration` — APPROVE (ветка `feat/agent-builder-integration`)

- ✅ **Приёмка этапа 2.** Внешний аудитор (дата аудита 26.12.2026) по пакету `gip-agent-builder-integration`: диапазоны `f0cf254..08be2be` (ГИП, `feat/agent-builder-integration`, 15 коммитов) и `5be607d..deeab40` (СОД, `feat/agent-builder-k7`, 14 коммитов); OpenSpec change `gip-agent-builder-integration` (44/44 задач, 3 спеки). Вердикт: **APPROVE**, 0 BLOCKER, 0 MAJOR, 2 MINOR (F-1, F-2), 6 INFO (F-3…F-6); обязательных исправлений до приёмки нет (оба обязательных исправления внутреннего финального ревью — BLOCKER «`graph` строкой» и MAJOR «`Idempotency-Key` редактора» — закрыты `08be2be` и подтверждены аудитором). Протокол сохранён побайтово: [`docs/audit/2026-12-26-gip-agent-builder-integration.md`](audit/2026-12-26-gip-agent-builder-integration.md) (SHA-256 копии = SHA-256 исходника `B2A59F8FE1D2E4C9C53259D218E46B9417614F886D9F678D7F041E8F1A5282A0`); приёмка состоялась с сохранением отчёта в обоих репозиториях и ссылками в `TASKS.md` (ГИП) и `docs/PROGRESS.md` (СОД).
- ✅ **Пуш и границы.** На момент аудита: `origin/feat/agent-builder-integration = 08be2be`, `origin/feat/agent-builder-k7 = deeab40`; приёмочный docs-коммит (отчёт + эта запись) — в ту же ветку `feat/agent-builder-integration`, хеш фиксируется в отчёте оркестратору. Merge в `main`, деплой и миграции прода не выполнялись; код, тесты, миграции, `.env` не менялись. `docs/audit/…` в ГИП добавлен через `git add -f` (каталог `docs/*` в `.gitignore`, как и прежние отчёты аудита; `.gitignore` не менялся).
- ➖ **Необязательные находки аудитора — приняты как бэклог (сейчас не исправлялись; отдельными шагами при наличии приоритета):** F-1 (MINOR, СОД) — `frontend/agent-builder-editor/src/canvas/GraphEditor.tsx` 803 строки (лимит 800); F-2 (MINOR, ГИП, спека) — формулировка spec «шаблоны своей компании» (согласованное сужение: отдаются только встроенные глобальные шаблоны; models шаблонов компании в СОД нет) — выполнить при архивации change + строка в журнал К7 (СОД); F-3 (INFO, СОД) — порядок проверок в `POST runs/`: `parse_run_create` (422) до быстрого пути идемпотентности (409 `idempotency_conflict`) — уточнить в К7 §5.1 либо перенести быстрый путь; F-4 (INFO, СОД) — `sod_core/settings.py` 850 строк; F-5 (INFO, ГИП) — `backend/src/adapters/api/dependencies.py` 1446 строк; F-6а–з (INFO, оба репо, принятые наблюдения): а) гонка gateway при одинаковом `Idempotency-Key` — второй параллельный запрос получает 500 (`IntegrityError`) вместо replay; б) gateway доверяет `approval_id` без проверки существования/принадлежности у СОД; в) одно `approve` открывает все последующие write-вызовы запуска; г) атрибуция HITL-решения берётся из тела `resume`; д) `POST graphs/` неидемпотентен (двойная отправка закрыта на клиенте); е) `runKeys` мемоизации `Idempotency-Key` редактора — in-memory; ж) общий abort in-flight `createRun` отменяет присоединившиеся вызовы; з) кросс-репо тест с реальным `parse_run_create` СОД в CI ГИП не вынесен. F-2 — выполнить при архивации change.

### 25.12.2026 — архивация OpenSpec change `gip-agent-builder-integration`; merge в main (ff-only) + push по указанию владельца «ок, делай все» (ветка `feat/agent-builder-integration`)

- ✅ **Указание владельца (дословно):** «ок, делай все» — архивация OpenSpec-изменений, merge принятых веток в main (ff-only) и push.
- ✅ **Архивация (OpenSpec CLI 2.4.1).** `openspec archive gip-agent-builder-integration --yes --json` (дата запуска 25.12.2026, exit 0): change перенесён в `openspec/changes/archive/2026-12-25-gip-agent-builder-integration/` (сохранены `.openspec.yaml`, `proposal.md`, `design.md`, `tasks.md` 44/44 `[x]`, 3 дельты); в ответе CLI `specsUpdated: true`, added 25, modified 0, removed 0, renamed 0. Слиты 3 новые основные спеки в `openspec/specs/`: `agent-builder-external-api` (9 требований / 20 сценариев), `gip-agent-workspace` (9 / 17), `gip-tools-integration` (7 / 14) — всего 25 требований. До архива `openspec/specs/` содержала только `.gitkeep`, конфликтов не было; 7 файлов change'а в git-диффе — rename с 0 изменённых строк, плюс 3 новых `spec.md`.
- ✅ **F-2 в основной спеке.** `openspec/specs/agent-builder-external-api/spec.md` (Requirement «Чтение графов и шаблонов», сценарий «Список шаблонов»): отдаются только глобальные встроенные шаблоны, шаблоны своей компании — вне объёма v1 (отдельное изменение).
- ✅ **Проверки.** `openspec list` — «No active changes found.»; `openspec validate --specs` — 3 passed, 0 failed (`spec/agent-builder-external-api`, `spec/gip-agent-workspace`, `spec/gip-tools-integration`); число требований и сценариев в основных спеках совпадает с дельтами архива (9/9, 9/9, 7/7 требований; 20/20, 17/17, 14/14 сценариев).
- ✅ **Merge в main (ff-only) + push по указанию владельца «ок, делай все»** (25.12.2026): `git merge-base --is-ancestor main feat/agent-builder-integration` — exit 0 (main — предок ветки); main до — `9debf3d`, main после — HEAD ветки `feat/agent-builder-integration` (коммит архивации `chore(openspec): архивировать gip-agent-builder-integration`), fast-forward без merge-коммита; `git push origin main` и `git push origin feat/agent-builder-integration` обычным push (без force/тегов, remote-ветки не удалялись).
- ✅ **Коммит.** `chore(openspec): архивировать gip-agent-builder-integration` — только явные пути: `openspec/changes/gip-agent-builder-integration/` (удаление из активных), `openspec/changes/archive/2026-12-25-gip-agent-builder-integration/`, `openspec/specs/{agent-builder-external-api,gip-agent-workspace,gip-tools-integration}/spec.md`, `docs/context/TASKS.md`.
- ✅ **Границы.** Код, тесты, миграции, зависимости, `.env` и чужой untracked-файл `gip-assistant_plan_waves_M1-M5.md` не трогались; force-push, удаление веток и merge-коммиты не выполнялись. Прод-выкатка в задачу не входила.

### 25.12.2026 — конструктор агентов СОД (К7), исправления по финальному ревью этапа 2: числовой `graph` и идемпотентность редактора (ветка `feat/agent-builder-integration`)

- ✅ **F-1 (BLOCKER), числовой селектор версии графа.** GIP слал `graph` строкой (`"9"`), а SOD К7 (`parse_run_create`, `_is_int`) требует `int` → запуск из GIP всегда 422 `invalid_field`. Исправлено сквозным образом: `backend/src/application/dto/agent_builder.py` — `AgentBuilderRunCreateRequest.graph: int | None = Field(default=None, ge=1)` (+ `version`, `graph_version` целые, `bool` отвергается `field_validator`); `backend/src/domain/ports/agent_builder_port.py` — `AgentBuilderRunRequest.graph: int | None`, `to_dict()` шлёт `int(graph)` и `int(version)`; `frontend/src/lib/agentBuilderAdapter.ts` — `createRun` отправляет `graph: Number(...)` (нечисловой/неположительный селектор → `EditorApiError(422, "invalid_run_selector")` без запроса); `frontend/src/components/agent-builder/AgentRunLauncher.tsx` — `graphId: number` (цель-граф и созданный из шаблона граф), `AgentBuilderRunCreatePayload.graph?: number` в `agentBuilderApi.ts`. Тесты: `test_agent_builder_k7_contract.py::test_run_request_both_selectors_carry_sod_k7_integer_types` (оба селектора — `graph_version` и `graph+version` — типы/форма как в фикстуре СОД, JSON-провод, старая строка → `int`, нечисловая → `ValidationError`); `test_agent_builder_contract_flow.py::test_bff_run_with_graph_pair_sends_numeric_selector_to_sod` (BFF→мок СОД: `graph: 7`, `version: 2` — `int`, `input` из строки приводится); `test_agent_builder_port.py`, `test_agent_builder_service.py` — числовые селекторы; e2e-мок (`e2e/agent-workspace.spec.ts`) и `workspace.test.tsx` — `graph: 9/7` числом; `adapter.test.tsx` — тип `number` в теле.
- ✅ **F-2 (MAJOR), идемпотентность запуска из редактора.** `createGipEditorApi` (`frontend/src/lib/agentBuilderAdapter.ts`) больше не генерирует новый UUID на каждый вызов: `Idempotency-Key` мемоизируется по отпечатку действия `(projectId, graph, version, канонический input)` (`canonicalJson` из `agentRuns.ts`). Повтор после ошибки/таймаута (SOD уже создал запуск) и одновременный двойной вызов несут тот же ключ; одновременные одинаковые вызовы разделяют один in-flight POST (двойной клик → один запуск); изменённый запрос (ввод/версия/граф) → новый ключ; успешный ответ (201 или повторный 200 с тем же `run`) закрывает действие — следующий явный запуск с теми же данными получает новый ключ. Контракт пакета `EditorApi.createRun(payload, signal)` не менялся, tarball/vendor не трогались. Vitest `adapter.test.tsx`: ретрай после 504 → тот же ключ и повторный 200 с тем же `run` обрабатывается; явный повтор после успеха → новый ключ; изменённый ввод/версия/граф → 4 разных ключа; порядок ключей `input` не важен; двойной клик → один POST и один запуск; повтор после ошибки — тот же ключ; нечисловой селектор → 422 без сети.
- ✅ **Документация:** `docs/AGENT_BUILDER_INTEGRATION.md` — типы селектора запуска в К7 и раздел «Идемпотентность запуска из редактора», строка таблицы адаптера `createRun`. `tasks.md` не менялся (7.x уже 44/44). MINOR/INFO из ревью (гонка gateway → 500, атрибуция HITL, approve на все write-вызовы, доверие `approval_id`, `source: external_api` в аудите validate, неидемпотентный `POST graphs` шаблона) не трогались — остаются принятыми наблюдениями.

### 25.12.2026 — конструктор агентов СОД (К7), волна 2.6, финальные контрактные проверки и приёмка (ветка `feat/agent-builder-integration`, задачи 7.1–7.8)

- ✅ **7.1** Общие JSON-фикстуры К7: `backend/tests/fixtures/k7/` — 19 файлов (ответы графов/шаблонов/validate/запуска/событий/resume, запросы `run_create.request.json`/`resume.request.json`, 8 конвертов ошибок `401/403/404/409×2/422×3`) + `manifest.json` SHA-256; байт-в-байт копия `agent_builder/contracts/k7/` СОД. `backend/tests/test_agent_builder_k7_contract.py` (16): DTO запросов/ответов, httpx-клиент на `MockTransport` разбирают те же фикстуры, `schema_version: "agent-builder-v1"`, коды ошибок → типизированные исключения порта; негативная самопроверка — мутация поля фикстуры в памяти роняет контрактную проверку. СОД: `external_api/tests/test_k7_contract_fixtures.py` (16) сверяет с фикстурами реальные ответы К7.
- ✅ **7.2** `backend/tests/test_agent_builder_contract_flow.py` (3): реальные BFF-роуты + `AgentBuilderService` + `AgentBuilderClient` с `httpx.MockTransport` вместо СОД — список графов → запуск (`Idempotency-Key`, `context.source='gip'`, `project_external_id`, `actor_external_id`, `on_behalf_of`) → события `after_seq=0` (`paused_human`, `human.requested`) → `resume approve` → события `after_seq=1` (`succeeded`, `is_terminal=true`) → `GET run` `succeeded`. Проверено: `context`/`actor_external_id` в исходящих запросах, курсор `0→1`, Bearer, токен/URL не в ответах BFF; фронтенд — только `apiClient` на `/agent-builder/...` (без `SOD_BASE_URL`/`SOD_AGENT_BUILDER_TOKEN`/`/api/v1/agent-builder`/`fetch`/`axios`).
- ✅ **7.3** `backend/tests/test_agent_builder_secret_guard.py`: сканирование `frontend/dist/assets/*.js|css` после `npm run build` (нет `dist` — явный fail) на имена `SOD_AGENT_BUILDER_TOKEN`/`SOD_BASE_URL`/`SOD_AGENT_BUILDER_PROJECT_MAP`, путь `/api/v1/agent-builder`, абсолютные URL СОД и значения токена/URL из env (нет env — явный skip проверки значений, структурный страж идёт всегда); ответы BFF (meta/graphs/runs 201/404) — без токена/URL; негативная самопроверка на синтетических канарейках (токен/URL/имя переменной в коде/фикстуре → падение). Без env: 3 passed, 2 skipped; с синтетическими env-значениями: 5 passed.
- ✅ **7.4** Выкатка/откат: `docs/AGENT_BUILDER_INTEGRATION.md` §8 (порядок СОД API + миграции → токен со scopes → GIP backend + alembic → GIP frontend → флаг; откат — выключение флага/деактивация токена, данные в СОД остаются; smoke: вкладка «Агенты» → список → запуск → HITL → `succeeded`; при выключенном флаге вкладка/действия недоступны — тесты 6.5, при включённом сценарий проходит в Playwright и контрактном сценарии). СОД-сторона — `docs/SPINE_CONTRACTS_K7_AGENT_BUILDER.md` §12. Прод-действий не было.
- ✅ **7.5/7.6 (факт)** GIP: pytest по 12 модулям (port/client/settings/service/bff/k7_contract/contract_flow/secret_guard/gateway_routes/gateway_tools/route_access_guards/permission_gate) — **277 passed, 2 skipped**; `npm run build` — OK (`index-*.js` 2 065.17 kB / gzip 577.07 kB, `index-*.css` 117.01 kB); `npm test` — `node --test` 159 + Vitest 54 (7 файлов); `npm run test:e2e` — Playwright 1 passed (chromium, запуск шаблона → `paused_human` → одобрение → `succeeded`); `ruff check` новых тестов — `All checks passed!`. СОД: `manage.py check` — 0 issues; `makemigrations --check --dry-run` — `No changes detected`; `manage.py test external_api.tests.test_k7_agent_builder_api agent_builder --parallel 4 --verbosity=1` — Ran 915, `OK (skipped=1)`; `test_k7_contract_fixtures` — 16 OK.
- ✅ **7.7** `docs/AGENT_BUILDER_INTEGRATION.md` §8, `README.md`, `CONTEXT.md` (строка 17), `DATABASE.md` (миграция `b1c2d3e4f5a6` — `agent_tool_audit`; к БД не применялась), этот журнал. `API.md` не менялся — маршруты BFF прежние.
- ✅ **7.8** Пакет на приёмочный аудит — `C:\Users\abelo\Stream Harness\_analysis\agent-builder-integration-acceptance-package.md` (вне git). `tasks.md`: 7.1–7.8 → `[x]`, итого 44/44; `openspec validate gip-agent-builder-integration` — valid. Пуш/аудит — только после подтверждения владельца.

### 25.12.2026 — конструктор агентов СОД (К7), волна 2.5, рабочее место «Агенты» GIP (ветка `feat/agent-builder-integration`, задачи 6.1–6.6)

- ✅ **6.1** Маршрут `/projects/:projectId/agents/runs` (`frontend/src/pages/AgentWorkspacePage.tsx`, вкладки «Конструктор | Запуски и история» — `AgentWorkspaceTabs.tsx`): список графов и шаблонов проекта, форма запуска (`AgentRunLauncher.tsx`: граф/шаблон, JSON-вход, шаблон → `POST graphs` → запуск его версии), история запусков с фильтрами «статус» и «граф» (`AgentRunHistory.tsx`, параметры `status`/`graph` уходят в `GET .../runs`). Запуск — `POST .../runs` с `Idempotency-Key` детерминированно по черновику (`deterministicIdempotencyKey`: проект + цель + версия + канонический JSON входа, `frontend/src/lib/agentRuns.ts`); на время запроса кнопка заблокирована + синхронный `inFlightRef` от двойного клика; 409/422 показываются понятным сообщением. Тесты `workspace.test.tsx` (фильтры, заголовок, двойной клик → один запуск, 409/422, шаблон).
- ✅ **6.2** Опрос запуска/событий с `after_seq` через TanStack Query — `frontend/src/hooks/useAgentRuns.ts` (`useAgentRunEvents`): ключ запроса с курсором, `refetchInterval` пока статус не терминальный (`succeeded/failed/cancelled/budget_exceeded/guardrail_blocked`), курсор = max(current, `next_after_seq`, seq событий) и не уменьшается, `has_more` → следующая порция, склейка по `seq` без дублей; ошибка сети → сообщение + «Повторить» с последнего `seq`, опрос при этом остановлен (без бесконечной загрузки). `AgentRunMonitor.tsx`: статус, активный шаг, токены/итог/ошибка, отмена запуска. Тесты `polling.test.tsx` (fake timers: after_seq, остановка в терминальном статусе, has_more, сбой → повтор без дублей).
- ✅ **6.3** Трасса и replay — `AgentRunTrace.tsx` + `buildReplaySteps` (`frontend/src/lib/agentRuns.ts`): события/спаны по `GET .../runs/{id}/trace` (длительность, токены, статус, модель; сырые тексты LLM/секреты не запрашиваются и не показываются), пошаговый replay вперёд/назад с выделением шага — чистая функция по сохранённым данным. Тест `run-monitor.test.tsx`: во время replay журнал запросов — только GET trace/events/run, нет POST запуска/cancel/resume, инструменты/LLM не вызываются.
- ✅ **6.4** HITL-форма `AgentHitlForm.tsx` при `paused_human`: одобрить / отклонить / отредактировать (+ JSON-данные и комментарий) → `POST .../runs/{id}/resume` `{decision, data?, comment?}` → опрос до терминального статуса. 409 (`human_timeout` / пауза завершена) → сообщение «Время ожидания решения истекло», актуальный статус запуска подтягивается `GET .../runs/{id}`, повторного запуска нет. Vitest: `run-monitor.test.tsx` (approve/reject/edit + 409 human_timeout). Playwright `frontend/e2e/agent-workspace.spec.ts` (Vite-стенд на `127.0.0.1:4317`, весь `/api/**` замокан `page.route`, без СОД/LLM): запуск шаблона → `paused_human` → одобрение → `succeeded`, далее replay только GET — 1 passed.
- ✅ **6.5** Деградация: `describeAgentServiceError` (`frontend/src/lib/agentRuns.ts`) — 503 «Сервис агентов временно недоступен», 504 «Сервер СОД не ответил вовремя», сеть — «Нет связи с сервером», 403/404 — без повтора; ошибки графов/шаблонов/истории показываются в своих блоках, остальные блоки и разделы живы. Выключенная интеграция (`meta.enabled=false`) → заглушка «Сервис агентов не подключён»; флаг публикуется в `frontend/src/lib/agentBuilderAvailability.ts`, `ProjectSectionNav` скрывает вкладку «Агенты» (пока флаг неизвестен — видима). Тесты `workspace.test.tsx` (meta 503/504, графы 503, disabled → вкладка скрыта, остальные разделы не затронуты).
- ✅ **6.6** Права: OBSERVER/неизвестная роль (`canWrite(user.role)`) — бейдж «Только просмотр», форма запуска и HITL-решения отключены, кнопки отмены/запуска скрыты, POST-запросы не уходят; нет доступа к проекту (404) → экран ошибки, ни одного запроса в BFF. Frontend: `workspace.test.tsx` (OBSERVER, нет доступа). Backend guard уже был (`ROLE_GUARD`, 403 OBSERVER на запись при чтении 200; 404 без доступа к проекту) — добавлены точечные тесты `test_agent_builder_bff.py`: `test_foreign_run_404_all_proxied_ops` (чужой запуск: 404 на GET/POST, в СОД только `get_run`), `test_no_project_access_404_all_project_routes_without_sod_call` (13 проектных маршрутов → 404, `port.calls == []`).
- ✅ **Отметки tasks.md:** 6.1–6.6 → `[x]` (после фактических проверок).
- ✅ **Проверки:** `npm ci` — ok; `npm run build` — ok (`tsc -b` + vite); `npm run lint` — 0 ошибок, 13 предсуществующих warnings (новые файлы — 0); `npm test` — `node --test` 159/159 + Vitest 54/54 (7 файлов, +23 новых теста в 3 файлах); `npm run test:e2e` — Playwright chromium 1 passed; `pytest test_agent_builder_bff.py test_route_access_guards.py test_permission_gate.py -q` — 118 passed (было 116, +2); `ruff check backend/tests/test_agent_builder_bff.py` — All checks passed. Живой контур СОД/LLM не поднимался — не проверено; push/merge не выполнялись.
- ➖ **Новые npm devDeps (только для тестов):** `@playwright/test` (chromium ставится `npx playwright install chromium`); `frontend/playwright.config.ts`, `frontend/.gitignore` (+`test-results`, `playwright-report`, `blob-report`, `playwright/.cache`).

### 25.12.2026 — конструктор агентов СОД (К7), волна 2.4B, фронтенд GIP (ветка `feat/agent-builder-integration`, задачи 5.4–5.6 + отметка 4.3–4.6, 5.1–5.3)

- ✅ **5.4** Пакет `@sod/agent-builder-editor@0.1.0` вендорен в GIP: `frontend/vendor/sod-agent-builder-editor-0.1.0.tgz` (sha256 `DA3AD7BD…A4CF`), зависимость `file:vendor/sod-agent-builder-editor-0.1.0.tgz` в `frontend/package.json`, lock обновлён (`npm ci` ставит из tarball). Хост `frontend/src/components/agent-builder/AgentBuilderHost.tsx` + тема `agent-builder-theme.css` (`.agent-builder[data-ab-theme="gip"]`: `--ab-*` → токены GIP/shadcn, классы btn/card/alert/form-control без Bootstrap); в собранном GIP-бандле импортов bootstrap нет (только идентификатор `isBootstrapping` сессии). Тесты `host.test.tsx`: холст React Flow, узлы, инспектор «Промпт», тема `gip`, только чтение.
- ✅ **5.5** GIP-адаптер `EditorApi` — `frontend/src/lib/agentBuilderAdapter.ts` поверх `frontend/src/api/agentBuilderApi.ts` (`apiClient` GIP): validate, сохранение (PUT graph), getGraphDetail/Version, importGraph (POST graphs / PUT target), createRun (Idempotency-Key), listRuns/events/trace/cancel/resume; новых BFF-маршрутов не потребовалось (backend не менялся). Маршрут `/projects/:projectId/agents` — `frontend/src/App.tsx` (внутри ProtectedRoute → Layout), вкладка «Агенты» — `ProjectSectionNav`; страница `frontend/src/pages/AgentBuilderPage.tsx`: доступ к проекту через `GET /api/projects/{id}` (403/404 → ошибка, запросов в BFF/СОД нет), meta (`enabled=false` → заглушка), graphs + templates, выбор графа `?graph=<id>`, создание из шаблона (POST graphs), OBSERVER — «Только просмотр», `canWrite=false`. Тесты `page.test.tsx`.
- ✅ **5.6** Сохранение через BFF: 409 `version_conflict` → выбор «Загрузить актуальную версию / Сохранить как новую» (повтор PUT с актуальным `current_version`), 422 `invalid_graph` → сообщение + issues с подсветкой узла/поля, граф и введённые данные не теряются. Тесты `persistence.test.tsx` (успех, 409 обе ветки, 422), `adapter.test.tsx` (16 тестов). Backend-прокси 409/422 уже покрыт `test_agent_builder_bff.py` (`test_sod_error_mapping`, `test_422_invalid_graph_issues_passed_through`, `test_409_human_timeout_reason`).
- ✅ **Отметки tasks.md:** 4.3–4.6, 5.1–5.3 — по read-only проверке ветки СОД `feat/agent-builder-k7`: `1a3ba25` (4.3–4.6), `edb1d86` (PROGRESS), `a3a1ea8` (5.1–5.3), `f2967e4`; 5.4–5.6 — эта волна.
- ✅ **Проверки:** `npm ci` — ok; `npm run build` — ok (`tsc -b` + vite, 3234 modules); `npm test` — `node --test` 159/159 + Vitest 31/31 (4 файла); `npm run lint` — 0 errors, 13 предсуществующих warnings (новые файлы — 0); `pytest backend/tests/test_agent_builder_bff.py test_route_access_guards.py test_permission_gate.py -q` — 116 passed. Ручной браузерный сценарий (живой СОД) не выполнялся. Push/merge не выполнялись.
- ➖ **Новые npm devDeps (только для тестов):** `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event`; добавлен `vitest.config.ts` (jsdom, `tests/agent-builder/**/*.test.tsx`).

### 25.12.2026 — конструктор агентов СОД (К7), волна 2.2, GIP-сторона (ветка `feat/agent-builder-integration`, задачи 3.1–4.2)

- ✅ **3.1** Порт `AgentBuilderPort` (ABC) + DTO/исключения — `backend/src/domain/ports/agent_builder_port.py` (чистый stdlib); DTO BFF — `backend/src/application/dto/agent_builder.py`. Тесты `test_agent_builder_port.py` (сериализация, отсутствие инфраструктурных импортов в домене).
- ✅ **3.2** `AgentBuilderClient` (httpx): Bearer, preflight scope, таймауты, `follow_redirects=False`, ретраи только GET и POST `/runs/` (тот же `Idempotency-Key`) / `/validate/`, whitelist «метод + путь», маппинг конверта ошибок К7, санитизация токена в тексте ошибок и логах — `backend/src/adapters/agent_builder/client.py`; тесты `test_agent_builder_client.py` (успех, 401/403/404/422/409, таймаут/5xx, ретраи, редирект, отсутствие токена в логах).
- ✅ **3.3** Настройки `SOD_AGENT_BUILDER_ENABLED`, `SOD_BASE_URL`, `SOD_AGENT_BUILDER_TOKEN`, `SOD_AGENT_BUILDER_SCOPES`, таймауты/ретраи, `SOD_AGENT_BUILDER_COMPANY` (диагностика), `SOD_AGENT_BUILDER_PROJECT_MAP` — `config/settings.py`, `.env.example` (без секретов); fail-closed: `build_agent_builder_port` возвращает `None` при выключенном флаге/пустом токене/адресе — `bootstrap.py`; тесты `test_agent_builder_settings.py`.
- ✅ **3.4** Use case `AgentBuilderService` — `backend/src/application/use_cases/agent_builder_service.py`: `project_external_id` из привязки, контекст запуска `{source: "gip", project_external_id, actor_external_id=UUID пользователя, on_behalf_of=email/имя}`, фильтр запусков по проекту и 404 для чужого запуска, запрет подмены проекта/actor из тела (Pydantic `extra="forbid"`); тесты `test_agent_builder_service.py`.
- ✅ **3.5** BFF `/api/agent-builder/*` — `backend/src/adapters/api/routes/agent_builder.py` (meta, graphs, templates, validate, runs, events, trace, cancel, resume) под `get_current_user` + `enforce_ownership` по `project_id` + `ROLE_GUARD`; выключенная интеграция → 503 без сети; тесты `test_agent_builder_bff.py`.
- ✅ **3.6** Маппинг ошибок СОД → GIP — `adapters/api/errors.py` (`register_agent_builder_exception_handlers`): 401/403→403, 404→404, 422→422 с `issues`, 409→409, таймаут→504, недоступность/выключено→503, непривязанный проект→409; без стека и секретов; тесты в `test_agent_builder_bff.py` (реальный клиент + MockTransport).
- ✅ **3.7** Документация: `docs/AGENT_BUILDER_INTEGRATION.md` (переменные, маршруты BFF и gateway, примеры, схемы, коды), обновлены `docs/context/API.md`, `CONTEXT.md`, `TASKS.md`, `README.md`, `.env.example`.
- ✅ **4.1** Сервисные маршруты чтения `/api/agent-gateway/agent-tools/projects/{project_id}` (проект), `/tasks`, `/tasks/{task_id}`, `/rfis/overdue` — `backend/src/adapters/api/routes/agent_gateway_tools.py`; только сервисный JWT HS256 (как существующий gateway), scopes `agent-tools:project:read|tasks:read|rfi:read`; проект вне `SOD_AGENT_BUILDER_PROJECT_MAP` → 404; аудит чтения в `agent_tool_audit`.
- ✅ **4.2** Пишущие маршруты `POST /projects/{project_id}/tasks` и `PATCH /projects/{project_id}/tasks/{task_id}` (scope `agent-tools:tasks:write`): обязательные `approval_id` и `Idempotency-Key` (нет → 422), повтор ключа с тем же телом → сохранённый ответ без дубля (`status="replayed"`), другое тело → 409, удаления нет (405), аудит `agent_tool_audit` (кто/что/проект/approval_id/статус, SHA-256 ключа, без секретов) — модель `adapters/db/models/agent_tool_audit.py`, репозиторий `agent_tool_audit_repo.py`, миграция `b1c2d3e4f5a6` (head), CLI `manage_mcp_access.py`: `agent-tools:*` в `ALLOWED_SERVICE_SCOPES`. Тесты `test_agent_gateway_tools.py`.
- ✅ **Сторожевые тесты:** `test_route_access_guards.py` — в `UNGUARDED_PATH_PARAMS` добавлены пары `graph_id`/`run_id` BFF (3 → 9) с обоснованием, в `NO_OWNERSHIP_PARAM_ROUTES` — `GET /api/agent-builder/meta` (17 → 18); `test_permission_gate.py` — `GUARDED_ROUTERS_COUNT` 28 → 29, `GATED_ROUTERS_COUNT` 25 → 26 (новый роутер с `ROLE_GUARD`).
- ✅ **tasks.md:** отмечены 1.1–1.5, 2.1–2.6 (СОД-сторона проверена read-only по ветке `feat/agent-builder-k7`: `82a9637`, `59df59f`, `c45a502`, `d189f9c`, `8dcaf4b`, `8b77b65`) и 3.1–3.7, 4.1–4.2.
- ✅ **Проверки:** `pytest` по 9 затронутым модулям (порт, клиент, настройки, use case, BFF, gateway tools, agent_gateway_routes, route_access_guards, permission_gate) — 253 passed; миграции — единственный head `b1c2d3e4f5a6`. Пуш/мерж не выполнялись.

### 13.12.2026 (по часам хоста) — приёмник статусов предъявления А/В/С (ветка `feat/presentation-statuses-receiver`)

Ветка `feat/presentation-statuses-receiver` от `main` `0f38f3c`. Дата — по
часам хоста; записи журнала выше датированы проектной шкалой.

**Решение владельца (дословно):** «статусы присваивают отдельным документам по
результату их рассмотрения. А — согласовано без замечаний (все замечания к
документу сняты или аннулированы); В — согласовано с замечаниями (речь о
неблокирующих замечаниях, которые не отмечены флагом "блокирующее"); С — не
согласовано/на доработку (имеются блокирующие замечания). Комплекты или
разделы/тома получают статус по признаку наличия наихудшего статуса документа
в этом комплекте/томе (если есть хотя бы один С — значит весь комплект С; если
есть хотя бы один В, но нет С — весь комплект В; если все А — то А).
Промежуточные состояния комплектов/томов: на согласовании, аннулирован.»

- ✅ **Разведка (только чтение):** статусов документов/комплектов в проекте не
  было (поиск по `backend/src`, `frontend/src` — ни `document_status`, ни
  подписей А/В/С), поэтому второго набора статусов не заводится. Приёмник К5:
  `parse_k5_snapshot` → `presentation_outcomes.raw` (append-only) + снимок
  полноты в `stage_progress`; интерфейс — `PresentationOutcomesPanel`.
- ✅ **Разбор (домен, чистый):** новый модуль
  `backend/src/domain/services/presentation_statuses.py` — три финальных статуса
  документа и два промежуточных состояния комплекта/тома; имена полей не
  зашиты (поиск по смыслу: `document`/`документ`, `increment`/`комплект`/`том`),
  значение нормализуется из кириллицы, латиницы и словесных форм; неопознанное
  значение — диагностика, а не отказ. Статус комплекта **не пересчитывается**:
  он берётся готовым из ответа СОД.
- ✅ **Приём:** `parse_k5_snapshot` разбирает статусы построчно
  (`K5Snapshot.statuses`) и проводит диагностику неопознанных значений в общий
  список снимка; сами факты по-прежнему пишутся в `presentation_outcomes.raw`
  без миграций и без пересоздания баз.
- ✅ **Показ:** `PresentationOutcomeRead` получил additive-поля
  `document_statuses` и `set_status` (читаются из `raw` строки, разбор тот же,
  что на приёме); `PresentationOutcomesPanel` показывает бейджи А/В/С (зелёный /
  жёлтый / красный), состояние комплекта/тома (финальные — по тяжести,
  промежуточные — нейтрально) и честный текст «статусы не переданы», когда их
  нет.
- ✅ **Тесты:** `backend/tests/test_k5_document_statuses.py` (22 теста) —
  три статуса, два промежуточных, неопознанные значения (диагностика вместо
  падения), отсутствие статусов ≠ «А», `outcome` не подменяется статусом
  комплекта, маппинг в ответ API.
- ⚠️ **Пробел (не выдумано):** поля контракта статусов не ратифицированы, тел
  ответа СОД со статусами ещё нет — приём проверен на форме, описанной
  решением владельца. Наименования полей (`increment_status`, `documents` и
  т. п.) в документации и тестах — **примеры формы**, а не утверждённый
  контракт; после ратификации текста контракта разбор не меняется (имена не
  зашиты), но тесты-примеры стоит перевести на реальные поля.

#### 15.12.2026 — правки по аудиту приёмника статусов (ветка `feat/presentation-statuses-receiver`)

Аудит пакета: `docs/audit/2026-12-15-gip-presentation-statuses.md`, вердикт
«CHANGES REQUIRED» (C-1 блокер, B-1/B-2 важные). Отчёт аудита не переписывался.
Код СОД и контракт спайна не тронуты, миграций нет, базы не пересоздавались.

- ✅ **C-1 (блокер). `outcome`/`title` больше не становятся статусом документа.**
  Убран «запасной» разбор `_read_entry`: он брал первое скалярное значение
  записи, которое нормализовалось в А/В/С, из-за чего `{"outcome": "accepted"}`
  давал документу зелёное «А» (наименование «Согласование АР» — тоже). Теперь
  статус берётся **только** из поля с подсказкой статуса; если статуса нет,
  документ не показывается, а разбор говорит «перечень документов … пришёл без
  распознаваемых статусов», и панель показывает «статусы не переданы».
- ✅ **B-1. Одиночный документ читается как один документ.** Перед разбором
  формы «шифр → статус» проверяется `_looks_like_document_entry`: `document:
  {"external_id": …, "status": …}` даёт одну запись, а не три (включая фиктивные
  `external_id`/`title` как «документы»).
- ✅ **B-2. Статус комплекта принимается только готовым и не зависит от порядка
  полей.** Кандидаты собираются целиком (`_scan_set_candidates`), принимается
  распознанное готовое состояние (поле комплекта/тома — приоритетно, общее
  `status`/`state` — только при однозначной форме); `increment_status: "в работе"`
  больше не перебивает `комплект_статус: "C"`. Нераспознанное значение
  показывается с диагностикой только при отсутствии готового. Наихудший статус
  по-прежнему считает СОД.
- ✅ **Тесты:** `backend/tests/test_k5_document_statuses.py` — 29 тестов (было
  22): `outcome`/`title` в записи документа статусом не становятся, явное поле
  статуса приоритетнее текста наименования, одиночный объект под `document` = 1
  документ, готовый статус комплекта при обоих порядках полей, общее `status` не
  перебивает готовое состояние комплекта. На коде до правки 4 из них падают
  (`4 failed, 2 passed`), то есть тесты не вакуумные.
- 📄 **Документация:** `docs/context/API.md` — правило «статус только из явного
  поля статуса» и «статус комплекта принимается только готовым» (закрывает
  вопрос Q-2 аудита).


### 17.12.2026 — Решение владельца: изменение данных → «требует проверки» (ветка `feat/status-requires-check`)

Ветка `feat/status-requires-check` от `main` `aa05873`. Закрыт открытый вопрос
**m-1** аудита `docs/audit/2026-12-15-gip-validator-agent.md`.

**Датировка (две шкалы).** Дата записи — **проектная шкала журнала** (передача дел
владельца). Служебные даты коммитов ветки (`498d419`, `89de646`) — **12–13.12.2026
по часам хоста**; дату самого решения владельца проект берёт **по журналу**, иной
шкалы в этой записи нет. Вне журнала цитата решения датируется ссылкой «дата — по
журналу проекта» (`DOMAIN.md §4.4.1`, `API.md §1.2`, §13, docstring кода, тесты).

**Решение владельца (дата — по журналу проекта):** «при изменении данных статус проверки
переводится в "требует проверки"». Ответ на вопрос m-1: цель в «не подтверждена»
(`not_confirmed`), у которой изменилось поле-доказательство, **переводится** в
`requires_check`, а не сохраняет прежний вердикт.

- ✅ **Разведка (важно для честности записи):** поведение `not_confirmed →
  requires_check` уже существовало — как следствие общего `return REQUIRES_CHECK`
  в `verdict_after_evidence_change` (проверено прогоном: `NOT_CONFIRMED` +
  изменение → `requires_check`). Недостающим было не поведение, а **явность**:
  ветки в коде не было, ни `DOMAIN.md`, ни `API.md` перехода не описывали,
  аудит видел в этом неоговорённое «молчаливое повышение». Правка поэтому —
  закрепление решения, а не смена логики.
- ✅ **Код:** `verdict_staleness.verdict_after_evidence_change` — явная ветка
  `NOT_CONFIRMED → REQUIRES_CHECK` с цитатой решения в docstring;
  общий `return` ниже оставлен для `no_data`/`requires_check`. Поведение прочих
  статусов не изменилось (`confirmed` → `changed_silently`, `changed_silently`
  устойчиво, незатронутое доказательство → `None`).
- ✅ **Тесты** (`backend/tests/test_verdict_staleness.py`):
  `test_not_confirmed_evidence_change_requires_check_by_owner_decision` (чистое
  правило), `test_not_confirmed_goal_becomes_requires_check_on_evidence_change`
  (живой путь: `PATCH` вводной переписывает вердикт и сохраняет цель),
  `test_not_confirmed_goal_keeps_verdict_when_evidence_untouched` (правка вне
  доказательства вердикт не трогает),
  `test_owner_decision_keeps_other_statuses_as_before` (регрессия: прочие статусы
  как было). **Мутационная проверка (уточнена по аудиту `docs/audit/2026-12-15-gip-requires-check.md`,
  В-1):** тесты падают при **смене исхода** ветки (`return None` или другой статус) —
  падают 3 теста (оба новых + параметризованный `…[not_confirmed]`); после
  восстановления 23 passed. **Удаление** явной ветки, наоборот, поведенчески
  нейтрально: общий `return REQUIRES_CHECK` ниже даёт тот же исход, все 23 теста
  остаются зелёными. Итог: поведение зафиксировано тестами и докой; явная ветка —
  читаемость, а не новое поведение.
- ✅ **Доки:** `DOMAIN.md §4.4.1` — абзац о переходе с цитатой решения владельца;
  `API.md §1.2` — снята пометка «открытый вопрос m-1», добавлен явный переход;
  `API.md §13` (таблица `verification_status`) — `not_confirmed → requires_check`
  в правило пересмотра вердикта.
- Прогоны: `pytest backend/tests/ -q` — см. запись ниже (полный suite);
  `ruff check backend/` — 23 (baseline, дельта 0); фронт не менялся.
- Миграций нет (enum уже содержит `requires_check`, схема не меняется).

### 17.12.2026 — Веха 1: RFI-предложение, когда данных нет (`goal_без_данных`)

Ветка `feat/rfi-suggestion` от `main` `4006cf1`. Закрыт последний пункт блока
«Веха 1 — агенты»: «RFI-предложение (когда данных нет)».

- ✅ **Разведка:** признак «данных нет» уже существует — агент-валидатор
  (`RuleBasedGoalValidator`, правила 1–9) пишет `Goal.verification_status`;
  `VerificationStatus.NO_DATA` определён в домене как «сигнал к RFI, не ошибка»
  (`enums.py`, `DOMAIN.md §4.4.1`). Второй валидатор не заводился: правило читает
  **сохранённый** вердикт. Поток «предложение → подтверждение» уже был
  (`GET/POST .../rfis/proposals|from-proposal`, `RfiProposalService`, `RfiProposalList`).
- ✅ **Правило** `goal_без_данных` в `RfiProposalService`: цель с
  `verification_status = no_data` (и не `cancelled`) → `create`-предложение с
  причиной-целью, срок ответа `today + 14` дней, текст причины называет вердикт
  валидатора и место создания RFI. Дедупликация расширена на `rfi_cause_goal_id`.
- ✅ **Контракт:** `RfiProposal.reason_goal_id` и `RfiProposalApprove`
  (XOR-причина `rfi_cause_decision_id` / `rfi_cause_goal_id`) — аддитивно,
  старые запросы валидны (`API.md` §14).
- ✅ **UI:** бейдж «Цель без данных», ссылка «Проверить вердикт цели»
  (`RfiProposalList`), кнопка «Создать» работает для предложений с причиной-целью;
  без новых зависимостей.
- ✅ **Тесты:** `test_rfi_proposal_service.py` (+6: появление при `no_data`,
  отсутствие при `confirmed`/`requires_check`/`cancelled`, дедупликация),
  `test_rfis_routes.py` (+5: предложение по цели через роут, подтверждение с
  причиной-целью, 422 при двух/нуле причинах, «нет данных → нет предложения»),
  `test_rfi_proposal_dedup_end_to_end.py` (+1 сквозной на реальной сессии:
  предложение есть, БД без RFI до подтверждения, после — RFI с причиной-целью).
- ✅ **Отказ — ничего не создаёт:** предложения эфемерны (в БД не пишутся),
  закреплено тестами «просмотр/отказ → `list_rfis_by_project == []`».

#### Правки по вердикту аудита (15.12.2026, `docs/audit/2026-12-15-gip-rfi-suggestion.md`)

- ✅ **И-1 (важное) — перепроверка основания на подтверждении:**
  `POST .../rfis/from-proposal` с причиной-целью перечитывает цель
  (`GoalRepoDep`) и возвращает `409` с причиной отказа, если последний
  сохранённый вердикт уже не `no_data`, цель не активна
  (`state ∉ {plan, in_progress}`) или цели нет; RFI не создаётся. UI на ошибке
  показывает текст и делает `refetchProposals()` — устаревшее предложение
  уходит из списка.
- ✅ **И-2 — точность формулировок:** в `rationale` и в `API.md` §14 «данных
  нет» описано как **последний сохранённый** вердикт валидатора; добавлено
  явное «свежесть данных не гарантируется».
- ✅ **И-3 — белый список состояний:** вместо исключения `cancelled` —
  `ACTIVE_GOAL_STATES = {plan, in_progress}`; `achieved` RFI не порождает.
- ✅ **И-4 — защита от дубля на уровне БД:** частичные уникальные индексы
  `uq_tasks_rfi_open_cause_goal` / `uq_tasks_rfi_open_cause_decision` в модели
  `tasks` + миграция `e4b7c1a9d2f6` **только файлом** (на dev не накатывалась);
  параллельное подтверждение даёт `409`, а не дубль.
- ✅ **С-1 — ссылка ведёт к конкретной цели:** `/projects/:id/goals?goal=<id>`,
  `GoalsPage` скроллит к карточке и подсвечивает её (`GoalCard.highlighted`).
- ✅ **Тесты:** `test_rfis_routes.py` (+4 кейса 409), `test_rfi_proposal_service.py`
  (+5: `achieved`/`in_progress`, белый список, причины отказа),
  `test_rfi_open_cause_unique_index.py` (+4: индексы модели, DDL, миграция).

### 17.12.2026 — Признак `notified` у `Premise`: `requires_check` достижим в живом потоке

Ветка `feat/premise-notified` от `main` `cc7d497`. Закрывает **последний остаток**
пакета агента-валидатора: ветка `requires_check` в `verdict_after_evidence_change`
не была мёртвым кодом, но в живом потоке оставалась недостижимой для ранее
подтверждённой цели — не хватало признака «изменение доведено до исполнителя».

- ✅ **Разведка:** конвенция уже есть — `Revision.notified` («Уведомил»,
  `DOMAIN.md` §4.4.1: «если у `Revision` нет `notified` — это `changed_silently`»).
  Дублирующих сущностей уведомлений в `backend/src` нет, новая механика не заводилась:
  признак скопирован по смыслу с `Revision`.
- ✅ **Модель:** `Premise.notified: bool = True` (домен), `premises.notified`
  (`boolean NOT NULL DEFAULT true`) — миграция `b8d2f0a1c3e7`, аддитивная и
  обратимая (`DROP COLUMN` в downgrade), одна голова, без дрейфа.
  `true` = непокрытых изменений нет.
- ✅ **Правило:** `PremiseService.update` при правке `data` ставит `notified=false`
  → подтверждённая цель уходит в `changed_silently` (M-2 сохранён: повторная
  правка сигнал не понижает). `verdict_after_acknowledgement`: `changed_silently`
  → `requires_check`. Ветка `notified=True` внутри `verdict_after_evidence_change`
  **не добавлялась** — при любой правке признак сбрасывается, она была бы мёртвой.
- ✅ **Поток:** `POST /api/premises/{id}/acknowledge` (идемпотентно) возвращает
  `notified=true` и переводит зависимые цели в `requires_check`; UI — бейдж
  «Изменено без уведомления» и кнопка «Ознакомлен» на `PremiseCard`.
- ✅ **Тесты:** `backend/tests/test_premise_notified_flow.py` (12) — сквозной путь
  HTTP → роут → сервис → правило → репозиторий целей: правка → `notified=false` →
  `changed_silently` → ознакомление → **`requires_check`**; идемпотентность;
  отсутствие побочных эффектов у несвязанной цели; 404 неизвестной вводной.
  `test_auth_coverage` — 117 → 118 route-операций.
- ✅ **m-1 — закрыт решением владельца (дата — по журналу проекта):** переход `not_confirmed →
  requires_check` при изменении доказательства («при изменении данных статус
  проверки переводится в "требует проверки"»). Этим шагом не затрагивался;
  реализовано явной ветвью и текстами правил в ветке `feat/status-requires-check`.
- ⚠️ **Локальная БД:** миграция `b8d2f0a1c3e7` на dev-базу **не накатывалась**
  (условие задачи). До `alembic upgrade head` 9 тестов, читающих таблицу
  `premises` из БД, падают с `UndefinedColumnError: column "notified" ... does not
  exist`; на мигрированной базе (и в CI) они проходят.

### 16.12.2026 — Правки по вердикту аудита `feat/validator-agent` (M-1, M-2, m-4, s-1)

Вердикт — `docs/audit/2026-12-15-gip-validator-agent.md` (CHANGES REQUIRED, блокеров
нет, 2 MAJOR). Ветка `feat/validator-agent`, `main` `604bcc8` не тронут.

- ✅ **M-1 (MAJOR): залипание `confirmed` при добавлении поля без `owner` снято.**
  `evidence_fields()` теперь считает доказательством **любое** поле `Premise.data`
  (правило 2 валидатора даёт `no_data` при любом поле без владельца), поэтому
  появление/исчезновение/правка любого поля пересматривает вердикт; снимки «до»/«после»
  объединяются. Специальный случай `deadline` (`DEADLINE_FIELD`, параметр `goal`) убран —
  `deadline` входит в набор как обычное поле. Тест `test_adding_ownerless_field_invalidates_confirmed`
  воспроизводит прогон аудитора и **падает без правки** (проверено: 6 новых тестов
  падают на коде `18aade4`).
- ✅ **M-2 (MAJOR): сигнал `changed_silently` устойчив.** Второе изменение доказательства
  больше не понижает его до `requires_check`: сигнал снимает перепроверка вердикта
  (`POST /goals/{id}/validate`), а не очередная правка вводной. Тест
  `test_changed_silently_is_idempotent` (утверждал обратное тому, что заявлял) переименован
  в `test_changed_silently_survives_further_change` и приведён в соответствие с утверждением.
- ✅ **m-4: откат миграции `a7c1e9d4b2f8` приведён к данным.** `downgrade()` выполняет
  `UPDATE goals SET verification_status = 'requires_check' WHERE ... 'changed_silently'`
  (удалить значение enum PostgreSQL не умеет; прежний код после отката не падает на
  `LookupError`). Отражено в `DATABASE.md` §2.45 и таблице ревизий.
- ✅ **s-1: `ProtocolSummaryPanel` показывает `changed_silently`** («Изменено молча», бейдж
  `destructive`); карты типизированы `Record<VerificationStatus, …>`, чтобы пропуск статуса
  ловил `tsc`.
- ✅ **m-1 аудита `feat/validator-agent` — ЗАКРЫТ решением владельца (дата — по
  журналу проекта):**
  переход `not_confirmed → requires_check` при изменении доказательства.
  Цитата: «при изменении данных статус проверки переводится в "требует
  проверки"». Ветка `feat/status-requires-check`: явная ветка в
  `verdict_after_evidence_change`, тесты и тексты правил (`DOMAIN.md §4.4.1`,
  `API.md §1.2`, §13). Вопрос владельцу снят.
- Прогоны: `pytest backend/tests/ -q` — **2019 passed**; `ruff check backend/` — 23 (база);
  `npx tsc --noEmit` — 0; `npm run build` — ok.

### 16.12.2026 — Веха 1: агент-валидатор, недостающее звено «изменено молча» (ветка `feat/validator-agent`)

Ветка `feat/validator-agent` от `main` `604bcc8`. Записка — `_analysis/gip_validator_agent.md`
(каталог оркестратора `C:\Users\abelo\Stream Harness`).

- ✅ **Разведка: ядро агента-валидатора уже реализовано** — 6.8a (модель:
  `verification_status`, `PremiseDataField`), 6.8b (`RuleBasedGoalValidator`,
  правила 1–9 спеки §6.1.1), 6.8c (`POST /api/goals/{goal_id}/validate` +
  `POST /api/projects/{id}/goals/proposals/run-3-times`), 6.8d (UI: карточка
  цели, статус, evidence). 13 тестов в `test_rule_based_goal_validator.py`.
  Запись «⏳ Агент-валидатор» в §3 была **устаревшей** — снята.
- 📌 **Найденный разрыв (доказан `grep`):** `DOMAIN.md` §4.4.1 объявляет у
  `Goal` **пять** статусов проверки, а `VerificationStatus` знал четыре —
  пятого `changed_silently` («изменено молча») в коде не было нигде.
  Следствие: `PremiseService.update()` менял `Premise.data` (это и есть
  доказательство — `owner` + `value`), но `goals.verification_status`
  не трогал, и `confirmed` **залипал** — доказательство изменили, а у ГИПа
  по-прежнему «подтверждено» (нарушение правила «изменено молча ≠ принято»).
- ✅ **Правило реализовано как чистая функция** `verdict_after_evidence_change`
  (`backend/src/domain/services/verdict_staleness.py`) — без БД, FastAPI,
  SQLAlchemy, Pydantic и без LLM-вызовов («агент» здесь = детерминированное
  правило, `spec_week_1.md` §6.1.4, уровень 1). Три исхода: `None` (доказательство
  не затронуто — вердикт прежний), `changed_silently` (было `confirmed`; устойчив —
  повторное изменение его не понижает, см. правки по аудиту выше),
  `requires_check` (прочие статусы — «нет данных ≠ не соответствует»).
- ✅ **Точка применения — видно человеку:** `PremiseService.update()`/`.delete()`
  пересматривает вердикты целей, где вводная в `premise_ids`, и сохраняет их
  через `GoalRepository.save()` → новый статус в `GET /api/goals/{id}` и на
  карточке цели (бейдж «Изменено молча»). Доказательства считаются по снимкам
  «до» и «после»: снятие `owner` у поля тоже меняет вердикт.
  `goal_repo` — необязательный параметр (backward compatible); DI передаёт его.
- ✅ **Модель:** `VerificationStatus.CHANGED_SILENTLY` + миграция
  `a7c1e9d4b2f8` (`ALTER TYPE verification_status ADD VALUE IF NOT EXISTS`
  в autocommit-блоке, идемпотентно; откат — no-op, PostgreSQL не удаляет
  значения enum). Backfill не нужен.
- ✅ **Тесты:** `backend/tests/test_verdict_staleness.py` — 17 (три исхода
  правила, `changed_data_fields` по значению и по владельцу, `evidence_fields`
  с `deadline`-фолбэком; на уровне сервиса: правка доказательства меняет
  вердикт, правка не-доказательства не меняет, чужая цель не трогается,
  удаление вводной инвалидирует, работа без `goal_repo`).
- ✅ Прогоны: `pytest backend/tests/ -q` — **2017 passed** (было 2000, +17);
  `ruff check backend/` — 23 (база 23, новых 0); `npx tsc --noEmit` — чисто;
  `npm run build` — успешно.

### 13.12.2026 — «Ось времени» (план-график): эндпоинт + страница (ветка `feat/timeline`)

Ветка `feat/timeline` от `main` `c1567c4`. Коммиты: `01a1b56` (backend),
`ae2150a` (frontend). Записка — `_analysis/gip_timeline.md` (каталог
оркестратора `C:\Users\abelo\Stream Harness`).

- ✅ **Данные графика — существующий репозиторий, без новых таблиц.**
  `GET /api/projects/{project_id}/timeline` → плоский список строк: `task_id`,
  `title`, `status`/`status_raw`, `start_date`, `end_date`, `is_overdue`,
  `overdue_days`, `on_critical_path`, `section_code`/`to_section_code`;
  `range_start`/`range_end` — границы шкалы по данным. Фильтры: путь — проект,
  `date_from`/`date_to` (пересечение полосы с окном), `limit` (по умолчанию 500,
  максимум 2000), чтобы ответ не тянул проект целиком. Расчёт — доменный
  `domain/services/timeline_service.py` (чистый: даты и «сегодня» аргументами).
- ✅ **Просрочки красным.** Просрочка = срок истёк, статус не `DONE`/`CANCELLED`;
  строка с нераспознанным статусом (`status=null`, M-3) считается открытой, а не
  закрытой. Полоса рисуется `bg-red-600` с подписью «просрочено».
- 📌 **Критический путь недоступен — и это сказано явно.** У `Task` нет ни поля
  зависимостей, ни таблицы связей «предшественник → последователь» (проверено по
  модели и порту репозитория). Эндпоинт отдаёт `critical_path.available=false` и
  `reason`; страница показывает предупреждение с причиной, ни одна полоса не
  жирная. Логика «жирным» реализована и покрыта тестом на гипотетическом
  `available=true`: свяжется с реальными данными без правки UI, когда
  зависимости появятся.
- 📌 **Начало полосы = дата создания задачи.** Плановой даты начала (`planned_start`)
  у задачи нет — это подписано в записке и в докстрингах, а не выдано за план.
  Задачи без дедлайна вынесены в список «Без срока», полос им не рисуется.
- ✅ **UI — существующие компоненты** (`Card`, `Badge`, `Button`, `Input`), server
  state — TanStack Query (`hooks/useTimeline.ts`), HTTP — `api/client.ts`.
  Страница `/projects/:id/timeline` + карточка «Ось времени» на странице проекта.
- ✅ **Тесты.** Backend: `test_timeline_service.py` (9 — без просрочек, с
  просрочкой, закрытая не просрочена, окно дат, статус не распознан, пустой
  проект, критический путь недоступен), `test_timeline_routes.py` (8 — форма
  ответа, пустой проект, 400 на перевёрнутое окно, `limit` в репозиторий, 404
  чужого проекта на живом гварде). Frontend: `frontend/tests/timeline-layout.test.ts`
  (10) через `npm run test` → встроенный `node --test` (своего раннера React в
  проекте нет, новые зависимости не добавлялись): отрисовка без просрочек, с
  просрочкой, критический путь недоступен/доступен, пустой проект, задачи без
  срока, проценты в пределах шкалы.
- 📌 **Ограничение честности тестов UI:** проверяется модель представления
  (`lib/timelineLayout.ts`), а не DOM — React-раннера в проекте нет. DOM-ветка
  покрыта `tsc` + `npm run build`, не тестами.
- ✅ Прогоны: `pytest backend/tests/ -q` — 1979 passed (+17 новых тестов графика);
  `ruff check backend/` — 23 (база 23, новых 0);
  `npx tsc -p tsconfig.app.json --noEmit` — чисто;
  `npm run build` — успешно; `test_permission_gate` — счётчики роутеров 25/22
  (+1 гейтованный роутер, как и должно быть).

### 16.12.2026 — правки по вердикту аудита `feat/auth-hardening` (BLOCKER B-1: лимит попыток не исполнялся)

Ветка `feat/auth-hardening`, отчёт — `docs/audit/2026-12-15-gip-auth-hardening.md`
(вердикт CHANGES REQUIRED). Закрыт блокер и сопутствующие M-1/M-2.

- ✅ **B-1 (блокер).** `attempts` инкрементился в транзакции запроса, а неверный
  код всегда завершается `HTTPException(400)` → `get_db_session` делал
  `rollback` → счётчик откатывался, `is_blocked` не срабатывал, 6-значный код
  перебирался онлайн без ограничения (заявленный `EMAIL_VERIFICATION_MAX_ATTEMPTS`
  не исполнялся). Правка: `SqlAlchemyEmailVerificationRepository.
  register_failed_attempt` пишет **своей транзакцией** (`counter_session_factory`,
  по умолчанию `AsyncSessionLocal`) и коммитит её — атомарный `UPDATE … RETURNING`
  с гашением на лимите сохранён. Регресс на **реальном PostgreSQL**:
  `test_email_verification_repository.py::TestAttemptsSurviveRollback`
  (5 неудач с откатом транзакции → счётчик = 5, код погашен, верный код тоже
  не принимается; без правки тесты падают — проверено мутацией).
- ✅ **M-1.** `login`/`register` проверяют источник (`ensure_trusted_origin`) —
  закрыт login-CSRF при `SameSite=None`; при `Lax/Strict` поведение прежнее.
- ✅ **M-2.** `Sec-Fetch-Site: same-site` убран из белого списка (соседний
  поддомен — другой origin, его нет в `CORS_ORIGINS`); остались `same-origin`/`none`.
- ✅ Мёртвый `get_by_token_hash` удалён из порта, SQL-адаптера и фейка; тесты
  читают состояние записи прямым `SELECT`.
- 📌 Ограничение (не реализовано): ротации `EMAIL_VERIFICATION_CODE_SECRET` нет,
  `key_id` в выдаче не хранится — смена ключа делает невалидными все живые коды
  (аудит Q-2/S-3). Зафиксировано в `API.md`.
- 📌 Не взято в этот заход: `M-3` (топология), `M-4` (rate-limit/задержка на
  `verify-email` — усиление поверх работающего лимита), `S-1` (проверка в
  зависимости роутера), `S-2`, `S-4`–`S-7`, `Q-1`/`Q-3` — без изменений.

### 16.12.2026 — два решения владельца: кросс-origin refresh и вход по коду (ветка `feat/auth-hardening`)

Ветка `feat/auth-hardening` от `main` `e492ce6`. Записка —
`_analysis/gip_auth_hardening.md`. Оба решения приняты владельцем 15.12.2026
(«делай правильно» и «меняй UX»).

**1. Кросс-origin поддержан по-настоящему (был только отказ старта, F-1).**

- ✅ `SameSite` настраивается (`lax` | `none` | `strict`); `none` без `Secure`
  по-прежнему валит старт (`validate_auth_cookie_config`).
- ✅ Новый `adapters/api/origin_guard.py` (`ensure_trusted_origin`): при
  `SameSite=None` `refresh`/`logout` проверяют источник — `Origin` против
  `CORS_ORIGINS` (нормализованно) либо доверенный `Sec-Fetch-Site`; чужой
  `Origin` и запрос без обоих заголовков → 403 **до** ревокации. При
  `Lax/Strict` проверка не выполняется (поведение прежнее).
- ✅ CORS-проводка вынесена в `adapters/api/cors.py` (`configure_cors`):
  `allow_credentials=True`, только явные origin'ы; тесты поднимают ту же
  функцию, а не копию политики.
- ✅ Стартовая проверка добавлена: `SameSite=None` без непустых абсолютных
  `CORS_ORIGINS` не стартует (иначе CSRF-проверять нечем). Разные сайты при
  `SameSite != none` — громкий отказ, как и раньше (защита от тихой поломки).
- ✅ Тесты: `test_auth_cross_origin.py` — cookie `Secure; SameSite=None`,
  ротация при разрешённом `Origin`, 403 на чужой `Origin` (refresh и logout),
  fail-closed без заголовков, preflight с credentials, падение старта без
  `Secure`/без origin'ов, неизменность режима одного сайта.

**2. Вход по коду вместо токена в query-URL письма.**

- ✅ Письмо содержит код из 6 цифр и адрес `/verify-email`; ссылки с токеном
  больше нет. Старый путь **удалён** (переходного периода нет: страницы
  `/verify-email?token=` во фронте не существовало, e2e-путь был нерабочим, а
  сканеры почты гасили одноразовый токен до пользователя).
- ✅ `POST /api/auth/verify-email` принимает `{email, code}` телом; пара нужна
  потому, что короткий код не уникален глобально (поиск среди выдач
  пользователя). Ответ по-прежнему не содержит ни кода, ни токена.
- ✅ В БД — HMAC-SHA256 от `user_id:code` с ключом
  `EMAIL_VERIFICATION_CODE_SECRET` (пусто = `JWT_SECRET`): 6 цифр — 10^6
  вариантов, «голый» sha256 восстанавливается офлайн. Привязка к `user_id`
  снимает коллизии кодов разных пользователей.
- ✅ Лимит попыток `EMAIL_VERIFICATION_MAX_ATTEMPTS` (5): атомарный инкремент
  `attempts` (миграция `d1e2f3a4b5c6`, `email_verification_tokens.attempts`),
  на лимите код гасится; счётчик в БД — перезапуск лимит не обнуляет.
- ✅ Одноразовость и TTL сохранены (тот же предикат `used_at IS NULL AND
  expires_at > now`); кулдаун перевыпуска и анти-оракул `resend` не менялись.
- ✅ Фронт: экран `frontend/src/pages/VerifyEmailPage.tsx` (маршрут
  `/verify-email`, публичный) — адрес + код (ввод только цифр), повторная
  отправка, разбор 400/410/422/сети; ссылка на экран с `/login`. `tsc` и
  `npm run build` зелёные.
- ✅ Тесты: `test_auth_email_verification.py` переписан на код (верный/неверный/
  протухший/повторный/чужой код, лимит попыток и блокировка, новый код после
  блокировки, отсутствие кода и хеша в логах, отсутствие URL в письме),
  `test_email_verification_repository.py` — попытки на реальном SQL.
- ✅ Доки: API.md (схема входа по коду + кросс-origin поведение),
  ARCHITECTURE.md §2.4.1, CONTEXT.md §4, TASKS.md (этот журнал), `.env.example`
  (`EMAIL_VERIFICATION_MAX_ATTEMPTS`, `EMAIL_VERIFICATION_CODE_SECRET`).
- ⚠️ Миграция `d1e2f3a4b5c6` применена на dev-базе (`alembic upgrade head`
  b8d1c6a4e2f7 → d1e2f3a4b5c6, добавление колонки); база не пересоздавалась.
- ⏳ На стенде: при реальном разделении сайтов выставить
  `AUTH_REFRESH_COOKIE_SAMESITE=none` + `AUTH_REFRESH_COOKIE_SECURE=true` и
  явный `CORS_ORIGINS`; письмо теперь требует `APP_PUBLIC_BASE_URL` (адрес
  страницы ввода кода).

### 15.12.2026 — правки по вердикту аудита refresh-httponly (F-1/F-3/F-4)

Ветка `feat/refresh-httponly` от `b618072`; отчёт —
`docs/audit/2026-12-15-gip-refresh-httponly.md` (§9, «Важное»), записка —
`_analysis/gip_refresh_httponly.md` (§6).

- ✅ **F-1 — fail-fast на топологию «фронт и API на разных site».** Новая
  настройка `AUTH_API_PUBLIC_BASE_URL` (пусто = API на том же origin, что и
  фронт: относительный `/api` через прокси) + `site_of()` (схема +
  регистрируемый домен; порт и поддомены не важны, IP/`localhost` — сам хост).
  `validate_auth_cookie_config` при `SameSite != none` и несовпадении site
  `CORS_ORIGINS` с адресом API **не даёт стартовать** (`RuntimeError`),
  адрес API без схемы — тоже отказ (иначе проверка отключилась бы молча).
  Тесты — `test_auth_cookie_config.py` (6 новых).
- ✅ **F-3 — cookie гасится и при сбое серверной ревокации.** `POST
  /api/auth/logout`: `auth_service.logout` в `try`, `clear_refresh_cookie` в
  `finally`; при ошибке СУБД — 204 + `warning` в лог («запись в
  `revoked_tokens` могла остаться живой до TTL»), без значения токена. Тест
  `test_logout_clears_cookie_when_revoke_fails`.
- ✅ **F-4 — `.env.example` знает о новых ключах.** Блок
  `AUTH_REFRESH_COOKIE_*` + `AUTH_API_PUBLIC_BASE_URL` с комментариями
  (без секретов), включая предупреждение «`AUTH_REFRESH_COOKIE_SECURE=false`
  только для стенда без TLS».
- ✅ **F-8 (дешёвое) — регрессионный тест «refresh-токен не в логах»:**
  `test_refresh_token_never_logged` (login → refresh → logout при
  `caplog` на DEBUG).
- ✅ **F-11 (дешёвое)** — docstring `AccessTokenRead` ссылался на
  несуществующий `test_auth_refresh_cookie.py` → исправлено на
  `test_auth_refresh_routes.py`.
- ⚠️ **F-2 — записан как известное ограничение** (см. §4): «вторая вкладка
  теряет сессию» — следствие одноразовой ротации, серверный фикс требует
  схемы `rotated_to` + окна идемпотентности, вне объёма до мержа.
- ⏳ **F-5, F-6, F-7, F-9, F-10 — не взяты** (по усмотрению владельца):
  F-5 (гасить протухшую cookie на 401 в `refresh`), F-6 (шапки исторических
  планов), F-7 (мёртвый `refresh()` в `authApi.ts`), F-9 (`Origin`/
  `Sec-Fetch-Site` при `SameSite=None`), F-10 (`allow_methods` в CORS).
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1931 passed** (1922 + 9), 0
  failed, 2:07; `ruff check backend/` — 23 (baseline 23, в изменённых файлах 0);
  frontend не менялся (`tsc`/`build` не запускались — править нечего).

### 15.12.2026 — refresh-токен переведён в httpOnly-cookie (ветка `feat/refresh-httponly`)

Закрыт пункт §3 «Refresh в httpOnly-cookie» — остаточный XSS-риск
localStorage снят.

- ✅ Backend: `adapters/api/auth_cookies.py` — единственная точка работы с
  cookie (HttpOnly, `Secure` по окружению через `AUTH_REFRESH_COOKIE_SECURE`,
  SameSite по фактической топологии, `Path=/api/auth`, `Max-Age` = сроку
  refresh-токена). Настройки — `AUTH_REFRESH_COOKIE_*` в `Settings`,
  fail-fast `validate_auth_cookie_config` (SameSite=None без Secure,
  `CORS_ORIGINS=*` несовместим с credentials).
- ✅ `POST /api/auth/login` — access в теле, refresh только в `Set-Cookie`;
  `POST /api/auth/refresh` — без тела, читает cookie, ротирует (старый jti
  гасится атомарно, повтор → 401); `POST /api/auth/logout` — 204, гасит
  cookie (`Max-Age=0`) и запись в `revoked_tokens`.
- ✅ DTO: `TokenRead`/`RefreshRequest` → `AccessTokenRead`; `refresh_token`
  отсутствует в любом JSON-ответе (инвариант под тестом).
- ✅ Frontend: `session.ts` больше не пишет refresh в localStorage (старые
  ключи `gip_refresh_token`/`gip_token` вычищаются при старте);
  `client.ts` — `withCredentials: true`, один повтор на 401 через
  single-flight `refreshSession()`, без циклов; bootstrap `AuthContext`
  восстанавливает сессию по cookie.
- ✅ Тесты: `test_auth_refresh_routes.py` переписан на cookie-поток
  (атрибуты cookie, refresh без тела, ротация, повтор старого → 401,
  logout гасит cookie и запись, отсутствие `refresh_token` в телах),
  новый `test_auth_cookie_config.py` (валидация конфигурации и авто-Secure).
- ✅ Доки: API.md (§10 auth — новая схема выдачи), ARCHITECTURE.md §2.4.1
  (где живёт refresh), TASKS.md (этот журнал + §3).
- ⏳ На стенде: `AUTH_REFRESH_COOKIE_*` выставить по топологии (см. записку
  `_analysis/gip_refresh_httponly.md`); вопрос SameSite/доменов — владельцу.

### 15.12.2026 — правки по вердикту аудита email-подтверждения (6.1a)

Ветка `feat/email-confirmation-fixes` от `feat/email-confirmation` (`3af1989`),
то есть от `main` `4878626` + 3 коммита самой фичи (в `main` кода
подтверждения ещё нет). Отчёт — `docs/audit/2026-12-15-gip-email-confirmation.md`
(§6 «Правки по вердикту»), записка — `_analysis/gip_email_fixes.md`.

- ✅ **M1 — кулдаун повторной выдачи.** `EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS`
  (60 с, из настроек; `0` — выключен). Внутри окна `resend` тихо выходит: ответ
  202, живая ссылка не гасится. Основание — `last_pending_issued_at` (только
  живые выдачи). Лимит по IP — на прокси (`limit_req`), в приложении не делался.
- ✅ **M2 — порядок «отправка → гашение».** `send_verification` создаёт токен,
  отправляет письмо и лишь затем гасит прежние (`invalidate_pending` с
  `keep_token_hash`); при отказе SMTP выдача компенсируется (`invalidate`), а
  прежняя ссылка остаётся рабочей.
- ✅ **M3 — автотест одноразовости на реальном SQL.** `backend/tests/test_email_verification_repository.py`:
  PostgreSQL в savepoint-транзакции, повторный `consume` → `None`, двойной
  `confirm` → один успех и `InvalidVerificationTokenError`.
- ✅ **M4 — конфигурация почты.** `.env.example` получил блок email-ключей без
  секретов; у `APP_PUBLIC_BASE_URL` дефолта больше нет, `validate_email_config`
  на старте: warning в dev, `RuntimeError` в prod при настроенном SMTP.
- ✅ **M5 — токен в URL письма (смягчение).** Полный уход от ссылки-URL меняет
  UX и требует решения владельца (записка). Реализован минимум: в `API.md`
  §10 зафиксирован обязательный контракт UI 6.1b (`history.replaceState`,
  токен только телом, `Referrer-Policy: no-referrer`).
- ✅ **MINOR:** узкий `except EmailDeliveryError` + `logger.exception` в `resend`
  (S1); тесты TTL/кулдауна/базы ссылки доказывают чтение настроек (S3); тесты
  SMTP-адаптера `backend/tests/test_email_sender.py` (S4); уборка протухших
  токенов `purge_expired` (S6); синхронные доки — `API.md` (§10 вместо §20 в
  ссылке), `ARCHITECTURE.md` (карта адаптеров), `CONTEXT.md`, `DATABASE.md` (S5).

### 15.12.2026 (правки по вердикту аудита К1 — B1)

- ✅ **Тихая потеря данных К1 закрыта (B1 отчёта
  `sod-project/docs/audit/2026-12-15-k1-backlog-sync.md`).** После любого
  `2xx` от СОД отправитель больше не фиксирует `payload_hash` для элементов
  из `rejected[]`: `parse_rejected_elements` разбирает ответ, `_commit_links`
  получает только принятые элементы, поэтому отклонённый элемент
  **переотправляется** следующим проходом, а не считается доставленным.
  Принятые элементы фиксируются как раньше — идемпотентность не сломана
  (`test_rejected_element_is_resent_on_next_push`). Тот же разбор добавлен в
  доставку из очереди (`SpineOutboxService._apply_registry_updates`).
- ✅ **Причина отказа видна человеку.** `RejectedElement.as_diagnostic()`
  отдаёт «элемент + код причины СОД + чем чинится» (`unknown_section_code` →
  «обновите состав К0-a и повторите»); строка уходит в `K1PushResult.diagnostics`
  (её показывает страница этапа) и в `logger.warning`.
- ✅ **Предел `formulation` (B2) согласован по факту:** ГИП остаётся на 1000
  (источник истины §1.1), а отправка предупреждает о расхождении с приёмником
  (500) до ревизии 2.7 — `SOD_FORMULATION_MAX_LENGTH`/`GIP_FORMULATION_MAX_LENGTH`.
- ⚠️ **I3 (этап не входит в факт элемента)** — вынесен в §4 как известное
  ограничение: правка требует ревизии контракта, не кода ГИП.

### 16.12.2026 — воспроизводимый сид прогона К3 + закрытие двух слепых зон сторожа детектора

Ветка `feat/seed-and-detector` от `main` `0a03a66`. Записка — `_analysis/gip_seed_detector.md`.

- ✅ **Сид демо-данных как команда репозитория: `backend/scripts/seed_demo_project.py`.**
  Раньше данные для живого прогона К3 (`reports/live_k3_e2e.md`, «Сид ГИП»:
  пользователь ГИП, проект `DEMO-2026`, 13 разделов, членство, 2 этапа)
  набивались руками, а этапы — временным скриптом (`_tmp/k3e2e/seed_stages.py`):
  маршрута создания этапа в ГИП нет (решение владельца №6). Теперь
  `.venv\Scripts\python.exe -m backend.scripts.seed_demo_project` создаёт то же
  самое идемпотентно: пользователь по `email`, проект по `code` через доменный
  `ProjectService.create_project` (членство владельца `gip` — правило П-1),
  разделы через `ensure_project_sections` (тот же пресет, что у `POST /api/projects`),
  этапы по `spine_external_id` (резерв — название, для ручных этапов прогона).
  Параметры: `--project-code`, `--sections`, `--stages 0|1|2`,
  `--stage-section-scope`, `--gip-email`, `--grant-role`. `--reset`-семантики
  нет: существующие строки не перезаписываются и не удаляются.
  Тест — `backend/tests/test_seed_demo_project.py` (два прогона дают тот же
  набор, счётчики совпадают; параметры управляют составом).
- ✅ **Сторож детектора заглушек: слепые зоны (а) и (б) закрыты.**
  `backend/tests/test_auth_test_utils_debt.py`: ветка вызова хелпера больше не
  сверяется по алиасам — ловится любой `ast.Attribute` с
  `attr="apply_auth_overrides"`, поэтому `import …auth_test_utils` **без** `as`
  + `backend.tests.auth_test_utils.apply_auth_overrides(app)` (M4 отчёта
  `docs/audit/2026-12-15-gip-minor-cleanup.md`, п. 4.1) теперь краснеет.
  Добавлена ветка `.update({...enforce_ownership...})` /
  `.update(enforce_ownership=...)` на словаре подмен (M5 отчёта
  `docs/audit/2026-12-15-gip-isolation-batch6.md`: `5 passed`) — узкая, чтобы не
  ловить `.update` чужих зависимостей (есть негативный контроль).
  Остались необнаружимыми и документированы с причиной: заранее собранный
  словарь подмен, `dependency_overrides`/хелпер, переданные параметром,
  `|=`. Ложных срабатываний на переведённых модулях нет (`test_no_new_stub_modules`
  зелёный, реестр долга пуст).

### 15.12.2026 — дефекты живого прогона К3: версия факта, guard бутстрапа, `from_sod`/`accepted`

Ветка `fix/live-k3-defects` от `main` `486e356`. Основание — отчёт живого
сквозного прогона К2→К3 (`reports/live_k3_e2e.md`), где сценарий прошёл, но
найдены D1/D2 (MAJOR) и N1/N2 (MINOR). Записка — `_analysis/gip_live_k3_defects.md`.

- ✅ **D2 (MAJOR, §7.1): версия снимка — на факт, а не на пакет.**
  `_start_pull` считает версию от всего тела ответа, включая волатильный
  `generated_at`, поэтому повторный pull без изменений фактов давал новую
  версию и **второй** снимок покрытия в `stage_progress`
  (`k3-sets-v1.e72ea370b1ba` → `7ce2da148a8e` при неизменной версии СОД
  `3480ef78bdcf`). Добавлены `value_objects/spine.fact_payload` /
  `fact_payload_version` (канонический JSON без `generated_at` и
  `payload_version`); состав факта сверен с кодом СОД
  (`waves/domain/k3_sets.py`) — совпадает, поэтому версии сторон
  совпадают, но ГИП считает свою сам и `payload_version` конверта на веру
  не принимает. `payload_hash` описывает тот же факт.
- ✅ **D1 (MAJOR, эксплуатация): `backend/scripts/bootstrap_admin.py` получил
  guard `if __name__ == "__main__"`.** Документированный запуск
  `python -m backend.scripts.bootstrap_admin …` был тихим no-op с кодом 0
  (роль не менялась). Тест `test_bootstrap_admin_entry_point.py` запускает
  дочерний процесс этой командой и проверяет и вывод, и роль в БД.
- ✅ **N1 (MINOR, журнал): `from_sod=skipped` при применённом покрытии.**
  Статус журнала теперь `skipped` только когда не применено **ни фактов, ни
  покрытия**; снимок покрытия без комплектов (штатная проба (а) прогона)
  даёт `ok`.
- ✅ **N2 (MINOR, семантика счётчика):** `accepted` по-прежнему считает только
  факты комплектов (§5.8.1), но ответ К3 несёт `coverage_stored`, поэтому
  `accepted=0` при записанном покрытии читается однозначно.

Тесты: `test_new_generated_at_does_not_create_new_snapshot` (падает без
правки версии), `test_coverage_without_increments_logged_as_applied` (падает
без правки статуса — проверено откатом), `test_bootstrap_admin_entry_point`.

Полный прогон `pytest backend/tests/ -q`: **1842 passed, 8 failed**. Все 8 —
**пред-существующие** (те же 8 падают и без правок этой ветки, проверено
`git stash`): тесты `test_stage_progress_pull.py` (2), `test_spine_models.py`
(1), `test_spine_client.py` (3), `test_spine_artifacts.py` (2) считают строки
`spine_call_log`/`stage_progress` по всей таблице, а в dev-базе остались
8 строк журнала и 5 строк `stage_progress` от живого прогона К3 12.12.2026
(отчёт §8: строки оставлены намеренно, удаление не выполнялось). Лечение —
уборка этих строк с разрешения владельца либо изоляция тестов по
`request_id`/этапу; в этой ветке не делалось (вне рамок дефектов и без
разрешения на удаление данных dev-базы). Ruff: 23 ошибки — столько же,
сколько на базе; в затронутых файлах ошибок нет.

### 15.12.2026 — MINOR-пакет по аудитам К3-4, ГИП-4 и батчу 6 долга изоляции

Ветка `chore/minor-cleanup` от `main` `71f71fd`. Закрыты только находки
**MINOR/INFO** трёх аудитов этой сессии; поведение системы не менялось —
правки в текстах сообщений, дублях/неиспользуемых объявлениях, тестах и доках.
Записка с таблицей «находка → закрыто/отложено» — `_analysis/gip_minor_cleanup.md`.

- ✅ **MINOR-1 (К3-4), тон `missing` из одного источника.**
  `frontend/src/api/spineDictionary.ts`: предикат `sectionIsMissing` и
  `uncoveredSectionTone` рядом со словарём; `ReleaseStagePage` красит бейдж
  непокрытого раздела через них, подпись берётся из `SECTION_STATE_LABELS`.
  Литерал `missing` и `danger` в странице больше не встречаются. Вид бейджа
  не изменился (`missing` → `danger`, прочие непокрытые → `warning`).
- ✅ **MINOR-2 (К3-4), один перечень состояний под стражем.**
  `K3SectionState` (`Literal`) остаётся ради читаемости аннотаций, а совпадение
  с рантайм-набором `KNOWN_K3_SECTION_STATES` держит новый тест
  `test_k3_section_state_literal_matches_known_set` (сверка через
  `typing.get_args`).
- ✅ **MINOR-3 (К3-4), заявление журнала приведено к факту.** Тест (г) в
  `test_k3_coverage_pull.py` теперь отдельным кейсом проверяет сверку
  `uncovered_sections` ↔ `has_gap`-множество **на** `missing` (счётчики
  согласованы, расходится только эхо) — то есть отказ приходит именно из
  сверки, а не из правила «`has_gap` ⇔ `increments_count = 0`», как было до
  правки.
- ✅ **ГИП-4: доки и текст отказа.** `API.md` — «контракт молчал» заменено
  фактом (§5.8 ред. 2.6, доп. 2.6 уже требует непустого эха; ГИП читает
  прямо и отказывает всегда), в таблице разбора названо следствие «запись
  фактов не начинается, снимок недействителен целиком». Текст обратной
  несогласованности (`spine_pull_validation.py`): «область объявлена» →
  «`section_scope` передан (разобрано как …): область не применена — при
  `false` поле обязано быть `null`»; пояснено, что печатается разобранный
  (нормализованный и дедуплицированный) список, а сырое эхо — в
  `spine_call_log.response_body`. Условие проверки полноты П5 приведено к
  `if applied and scope:` (эквивалентно прежнему, но не читается как «пустая
  область всё ещё возможна»). Тест пустого эха привязан к своей ветке
  (`assert "(пусто)" in diagnostics[0]`).
- ✅ **Батч 6, сторож детектора заглушек — усилен, не ослаблен.** Скан
  узнаёт три формы (`from … import apply_auth_overrides`, `import … as u` +
  `u.apply_auth_overrides`, `dependency_overrides[<любой префикс>.]
  enforce_ownership`); каждая под сторожем `_detects`. Скан остаётся
  нерекурсивным, но появился сторожевой assert «в `backend/tests` нет
  подпакетов с тестами». `KeyError` в пороге по тестам заменён на
  `GUARD_STUB_MODULES.get(name, 0)` — новый модуль печатается в сообщении о
  росте. Известные непокрытые формы (`.update({enforce_ownership: …})`,
  условная подмена под `os.getenv`, хелпер параметром) описаны в докстринге
  `_stubs_guard` как осознанное ограничение. Реестр долга остался `0 / 0`.
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1847 passed** (1846 + 1 страж),
  0 failed, 2:41; `ruff check backend/` — **23** (baseline 23);
  `npx tsc -p tsconfig.app.json --noEmit` — exit 0; `npm run build` — exit 0.
  Сторож детектора проверен экспериментом в отдельном worktree: заглушка,
  добавленная в переведённый модуль (обе формы), краснит мета-тесты долга.

### 15.12.2026 — К3-4 (ГИП-сторона): `section_state="missing"` распознаётся и показывается отдельно от `archived`

Ветка `feat/gip-k3-4-missing-state` от `main` `e0c9197`. Источник —
`_analysis/contract_gaps_package.md`, раздел К3-4 (вариант **б**: третье
значение `missing`; решение владельца). **Только код ГИП:** текст контракта и
эмиссия `missing` в СОД — отдельная задача, здесь не тронуты.

- ✅ **Первоклассность.** `KNOWN_K3_SECTION_STATES` +
  `K3SectionState` (`active`/`archived`/`missing`) в
  `domain/value_objects/spine_pull.py`; свойства `section_state_known`,
  `section_is_missing`, `section_is_archived`. Разбор в
  `parse_k3_coverage` идёт по набору, а не по двум литералам.
- ✅ **Терпимость сохранена (ГИП-3 = б).** Значение вне набора — по-прежнему
  диагностика без отказа, факт сохраняется как есть; есть тест на четвёртое
  значение. Иначе введение `missing` стало бы ломающим.
- ✅ **UI.** `ReleaseStagePage`: у непокрытых разделов со состоянием `missing`
  бейдж красный и явная подпись «раздел отсутствует в составе проекта»; под
  списком — блок «Состояние разделов области» с подписями из
  `SECTION_STATE_LABELS`/`SECTION_STATE_TONE` (`spineDictionary.ts`).
  Неизвестное состояние выводится как есть.
- ✅ **Арифметика не пересчитывается.** `has_gap`, `increments_count`,
  `waves_count` приходят от СОД как есть; инвариант
  `uncovered_sections == has_gap`-множество проверен тестом и на `missing` —
  двумя отдельными отказами: правилом счёта «`has_gap` ⇔ `increments_count =
  0`» и (отдельным кейсом того же теста) сверкой `uncovered_sections` ↔
  `has_gap`-множество, где счётчики согласованы, а расходится только эхо
  непокрытых разделов (правка по MINOR-3 аудита К3-4).
- ✅ **Тесты.** 4 новых в `backend/tests/test_k3_coverage_pull.py`: приём и
  сохранение `missing`; различие с `archived`; терпимость к четвёртому
  значению; сохранность арифметики и инварианта. Полный прогон — 1846 passed.
- ✅ `ruff check backend/` — 23 (не хуже базы), `tsc --noEmit` и
  `npm run build` — зелёные.

### 15.12.2026 — ГИП-4 закрыт: `coverage_applied=true` с пустым эхом области отклоняется (ГИП, только приёмник)

Ветка `fix/gip-4-empty-scope` от `main` `ac5688d`. Источник —
`_analysis/contract_gaps_package.md`, раздел ГИП-4 (вариант **а**: `422`
симметрично К2, §5.2.1). **Только код ГИП:** контракт живёт в репозитории СОД
и правится другой веткой — здесь не тронут; код СОД не менялся.

- ✅ **Дыра.** `_code_list([]) → []`, поэтому `scope is None` в
  `parse_k3_coverage` (`spine_pull_validation.py:292-296`) пустой список не
  ловил; проверка полноты П5 (`:427-436`) на пустом эхе давала `missing=[]`,
  и самопротиворечивый конверт «область применена и она пуста» принимался —
  тот же ложный успех, ради устранения которого вводилась П5.
- ✅ **Правка.** `coverage_applied=true` + `section_scope=[]` → отказ разбора
  (`PullValidationError` → `422 rejected`) тем же механизмом, что для
  нарушения §5.8.1 п. 4: тело ответа сохраняется в
  `spine_call_log.response_body`. Сообщение называет поле и фактическое
  значение (`section_scope=[] (пусто)`).
- ✅ **Обратная сторона.** `coverage_applied=false` + непустой `section_scope`
  уже проверялась (`scope is not None`); для `[]` поведение не менялось —
  уточнён только текст, чтобы он называл фактическое значение и покрывал
  пустой список.
- ✅ **СОД такое состояние не отдаёт** (проверено по коду):
  `_scope_codes([]) → None` (`sod storage/services/.../k3_sets.py:189-198`),
  ответ уходит с `coverage_applied=false` (`:264-274`). Правка бьёт только по
  сторонним реализациям.
- ✅ **Тесты** (+4, `backend/tests/test_k3_coverage_pull.py`): `applied=true` +
  `[]` → `rejected`, запись фактов не начинается, `response_body` сохранён;
  `applied=true` + непустой эхо → проходит; `applied=false` + `null` →
  проходит; `applied=false` + `[]` → `rejected`. Тест пустого эха **падает
  без правки** (проверено снятием проверки: 1 failed, 14 passed).
- ✅ **Прогон:** `pytest backend/tests/ -q` — **1842 passed** (база 1838 + 4);
  база 1838 набрана коммитами `1f089e7`, `aebeb83` и др. после прошлого
  замера 1604 (см. журнал), поэтому «+238 к 1604» — не одна эта правка;
  `ruff check backend/` — **23** (baseline 23, новых нет).
- 📄 Доки: `docs/context/API.md` — новый исход в таблице разбора покрытия К3
  + пояснение ГИП-4.

### 06.07.2026 — долг №1 закрыт: pull-маршруты спайна адресуются кодом проекта (3 модуля / 27 тестов → 0 / 0)

Ветка `feat/spine-address-ownership` от `main` `f4ebf07`. Решение владельца:
адресацию **меняем** (вариант A проекта `_analysis/spine_addressing_design.md`).
Причина, по которой долг не закрывался косметикой: у pull-маршрутов К3/К4/К5 и
К0-a в пути не было параметра владельца (`release_stage_id`/`project_code`
приходили телом), поэтому router-level гвард `enforce_ownership` был на них
структурно инертен — «под гвардом, но проверять нечего», и заглушка в тестах
это маскировала.

- ✅ **Адресация.** `POST /api/spine/projects/{project_code}/pull/k3|k4|k5` и
  `.../pull/k0-sections`. Код проекта в адресе — тот же, что уходит в СОД
  (`/projects/{code}/increments|speed|presentations`), поэтому адрес ГИПа
  наконец называет свой периметр. Старые пути удалены без alias (единственный
  потребитель — свой фронтенд, обновлён этим же пакетом).
- ✅ **Гвард.** `OWNERSHIP_PATH_PARAMS` += `project_code`; новая ветка
  `_project_by_code` срабатывает **только** на точное имя `project_code`:
  код → проект → членство → `404` `NOT_FOUND_DETAIL`. Код, который нельзя
  прочитать как домен, не даёт тихого fail-open: `get_id_by_code` +
  `raise_unreadable_stage` (инвариант S-3, участнику — `409`, остальным `404`).
  Законный fail-open не задет: `document-types`, `GET /api/projects`,
  `/k0-presets`, журналы/health остались как были (пары исключений с реестром
  сокращены, а не расширены).
- ✅ **Обработчик — вторая линия.** Pull К3/К4/К5 проверяет «этап ∈ проект
  адреса» (R2): «свой код + чужой этап» → тот же `404`. К0-a принимает
  `project_code` в теле только как копию кода из пути (расхождение — `400`).
- ✅ **К1/К2 не тронуты:** `POST /api/release-stages/{stage_id}/sync` — у них
  `stage_id` в пути с самого начала, гвард работал и до ветки; снята только
  заглушка в тестах.
- ✅ **Тесты.** Три модуля долга на живом гварде с парными кейсами: чужой
  `project_code` (pull k3 и К0-a) → `404` + `NOT_FOUND_DETAIL`, сервис не
  вызван; чужой `stage_id` (sync) → то же; рядом позитивы (свой код/этап →
  200) и мета-тест «гвард не заглушён». Реестр
  `test_auth_test_utils_debt.py`: **3 модуля / 27 функций → 0 / 0**.
  `test_route_access_guards.py`: `NO_OWNERSHIP_PARAM_ROUTES` 22 → 17,
  `UNGUARDED_PATH_PARAMS` **4 → 3** (пара `assignments` ушла — гвард понимает
  код; на `main` = `f4ebf07` было четыре пары, аудит 15.12.2026, MAJOR-3:
  прежняя запись «3 → 2» была неверной). Число пар теперь проверяется
  машинно (`assert len(UNGUARDED_PATH_PARAMS) == 3`).
- ✅ **Правки по вердикту аудита 15.12.2026 (CHANGES REQUIRED, 4 MAJOR).**
  MAJOR-1: тесты доказательства гварда отделены от второй линии —
  `test_spine_pull_routes.py::test_guard_alone_decides_by_project_code` и
  `test_project_by_code_resolver_direct`, `test_spine_k0_routes.py::
  test_k0_sections_guard_alone_decides_by_project_code` (при нейтрализованной
  второй линии 404 на чужой код может дать только `enforce_ownership`;
  падают при снятом резолве `project_code` — мутация M1a). MAJOR-2:
  `test_pull_stage_of_other_project_404_member_of_both` — актор участник
  **обоих** проектов, чужой этап в адресе своего проекта → 404 (падает при
  снятии сверки «этап ∈ проект адреса», мутация M2), рядом позитив «свой
  этап → 200». Докстринги прежних негативов исправлены: они доказывают
  доменную политику, а не проводку гварда. MAJOR-4 — отдельным коммитом
  `1f089e7` (уникальность `projects.code`).
- ✅ **Фронтенд:** `PULL_PATHS`/`pullContract(projectCode, stageId, contract)`/
  `usePullContract(projectCode, stageId)` + код проекта на странице этапа
  (`projectsApi.getById`, кэш общий с `ProjectPage`); `tsc -b` и `vite build`
  зелёные.
- ✅ **Мутации (доказательство, а не метрика):** M1 — резолв владельца по коду
  снят → падают новые негативы, позитивы зелены; M3 — чужой код/этап подменён
  своим → падают те же негативы. Таблица — записка
  `_analysis/gip_spine_addressing_impl.md`.
- ✅ **Прогон:** `pytest backend/tests/ -q` — 1829 passed (база 1818 + новые
  кейсы); `ruff check backend/` — 23 (как было, ни одного в правленых файлах);
  миграций нет, `alembic` не менялся.
- ⚠️ **Контракт спайна и СОД не тронуты:** пути СОД не менялись, ревизия 2.7
  не требуется (обоснование — §7 проекта решения).

### 05.07.2026 — долг №1, батч 2: ещё три модуля на живом гварде (14 модулей / 120 тестов)

Ветка `fix/gip-isolation-batch2` (от `main` `ed59c68`). Продолжение пилота и
шага «остаток»: модули, которые держали приложение с заглушённым
`enforce_ownership` (`apply_auth_overrides`), переведены на живой гвард.

- ✅ **`test_decision_links_routes.py`** (6 кейсов) — подменяются только
  актор, сессия и репозитории гварда; добавлены парные кейсы на ветки
  `project_id`, `link_id`, `decision_id` (участник → 200/201/204, чужой →
  404 с телом `NOT_FOUND_DETAIL`) и мета-тест `test_guard_is_not_stubbed`.
- ✅ **`test_decision_norms_routes.py`** (5 кейсов) — то же на ветках
  `decision_id` и `norm_id` (связь/разрыв/нормы решения, решения нормы).
- ✅ **`test_route_200.py`** (1 кейс) — **переклассифицирован**: он был не про
  изоляцию (проверял доступность роута). Теперь гвард живой, исходный смысл
  сохранён, и тот же список из 20 роутеров проходит парно (участник → 200,
  без членства → 404). Два маршрута без владельца в пути (`document_types`,
  `projects`) зафиксированы явным перечнем `FAIL_OPEN`: гвард для них
  fail-open по устройству, остальные 18 проверяются на 404 строго.
- ✅ **Реестр долга синхронен:** 17 → 14 модулей, 132 → 120 тест-функций;
  цифры обновлены в тех же трёх коммитах, что и правки модулей.
- ✅ **Доказательство изоляции — мутации M1/M2** (`ensure_access` → `return`;
  404 гварда → 200) в отдельном worktree вне репозитория: негативные кейсы
  падают поимённо, позитивные остаются зелёными. Записка —
  `_analysis/gip_debt1_batch2.md` (таблица «модуль → было/стало → упавший
  тест»).

### 05.07.2026 — долг №1, батч 3: три модуля на живом гварде (11 модулей / 97 тестов)

Ветка `fix/gip-isolation-batch3`, перебазирована на `main` `42ba923` (батч 2
влит в `main`). Продолжение пилота и батча 2: модули, которые держали
приложение с заглушённым `enforce_ownership` (`apply_auth_overrides`),
переведены на живой гвард. Реестр после rebase пересчитан по факту:
исходная точка — 14 модулей / 120 тест-функций (батч 2 в `main`), а не
17 / 132 из исходной базы ветки.

- ✅ **`test_norms_routes.py`** (6 кейсов) — подменяются только актор, сессия
  и репозитории гварда; добавлены парные кейсы на ветки `project_id`
  (список/создание) и `norm_id` (чтение/правка/удаление): участник →
  200/201/204, чужой → 404 с телом `NOT_FOUND_DETAIL`, плюс мета-тест
  `test_guard_is_not_stubbed`. Фейки репозиториев отдают существующие строки,
  поэтому единственный источник 404 в негативе — решение политики доступа.
- ✅ **`test_results_routes.py`** (7 кейсов) — то же на ветках `project_id`
  (список/создание) и `result_id` (чтение/правка/удаление); прежние бизнес-кейсы
  (включая 422 на пустую формулировку) сохранены без изменений.
- ✅ **`test_revisions_routes.py`** (10 кейсов) — то же на ветках
  `document_id` (список/создание редакции), `revision_id` (редакция, её
  изменения, стоп-флаг) и `change_id` (решение по изменению); тела позитивных
  POST-кейсов ссылаются на тот же объект, что и путь (`_ID`-плейсхолдер),
  иначе кейс падал бы на валидации DTO, а не на проверке доступа.
- ✅ **Реестр долга синхронен:** 14 → 11 модулей, 120 → 97 тест-функций;
  каждый коммит (по модулю) обновляет реестр и этот журнал, поэтому цифры
  консистентны на любой точке ветки.

### 05.07.2026 — долг №1, батч 4: три модуля на живом гварде (8 модулей / 73 теста)

Ветка `fix/gip-isolation-batch4` от `main` `2ca5b9d` (батч 3 влит в `main`).
Продолжение пилота и батчей 1–3: модули, державшие приложение с заглушённым
`enforce_ownership` (`apply_auth_overrides`), переведены на живой гвард —
подменяются только актор, сессия и репозитории, которые читает гвард.

- ✅ **`test_actions_routes.py`** (7 кейсов) — парные кейсы на ветки гварда
  `project_id` (список/создание), `task_id` (действия задачи) и `action_id`
  (чтение/правка/удаление): участник → 200/201/204, чужой → 404 с телом
  `NOT_FOUND_DETAIL`, плюс мета-тест `test_guard_is_not_stubbed`. Фейки
  репозиториев отдают существующие строки, поэтому единственный источник 404
  в негативе — решение политики доступа.
- ✅ **Реестр долга синхронен:** 11 → 10 модулей, 97 → 90 тест-функций.
- ✅ **`test_agents_routes.py`** (10 кейсов) — периметр агента задаётся
  query-параметром `project_id`: пары «участник → 200 / чужой → 404 с
  `NOT_FOUND_DETAIL`» стоят на `POST /rfi/run`, `GET /rfi/overdue` и
  `GET /rfi/log?project_id=…`; журнал без `project_id` — глобальное чтение
  (решает матрица прав, отказ `OBSERVER` → 403 зафиксирован отдельным кейсом),
  пар 404 у него нет. 10 → 9 модулей, 90 → 80 тест-функций.
- ✅ **`test_project_standards_routes.py`** (7 кейсов) — парные кейсы на ветки
  `premise_id` (список/создание стандарта вводной) и `standard_id`
  (чтение/правка/удаление; гвард идёт по цепочке стандарт → вводная →
  проект): участник → 200/201/204, чужой → 404 с `NOT_FOUND_DETAIL`, плюс
  мета-тест `test_guard_is_not_stubbed`. 9 → 8 модулей, 80 → 73 тест-функции.
- ✅ **Реестр долга синхронен:** 11 → 8 модулей, 97 → 73 тест-функции;
  каждый коммит (по модулю) обновляет реестр и этот журнал, поэтому цифры
  консистентны на любой точке ветки. Заголовок записи батча 3 исправлен на
  фактический (11 модулей / 97 тестов вместо устаревшего 13 / 114 — MINOR
  аудита батча 3).

### 12.12.2026 — долг №1, батч 5: три модуля на живом гварде (5 модулей / 55 тестов)

Ветка `fix/gip-isolation-batch5` от `main` `011142a` (батч 4 влит в `main`).
Продолжение пилота и батчей 1–4: модули, державшие приложение с заглушённым
`enforce_ownership`, переведены на живой гвард — подменяются только актор,
сессия и репозитории, которые читает гвард. Общие фейки проекта, членства и
пустой сессии вынесены в `backend/tests/auth_test_utils.py`
(`make_actor`, `project_repo_stub`, `member_repo_stub`, `empty_session`) —
чтобы не копировать их по модулям (MINOR аудита батча 4).

- ✅ **`test_document_versions_routes.py`** (7 кейсов) — парные кейсы на ветки
  гварда `document_id` (загрузка версии) и `version_id` (чтение и скачивание;
  цепочка версия → документ → проект): участник → 200/201, чужой → 404 с
  телом `NOT_FOUND_DETAIL`, плюс мета-тест `test_guard_is_not_stubbed`.
  Фейки гварда отдают существующие строки, поэтому единственный источник 404
  в негативе — решение политики доступа. 8 → 7 модулей, 73 → 66 тест-функций.
- ✅ **`test_release_stage_read_routes.py`** (5 кейсов) — то же на четырёх
  ветках гварда: `stage_id` (обзор этапа), query-параметр `release_stage_id`
  (решения этапа), `decision_id` (карточка решения) и `item_id` (привязка RFI
  к элементу бэклога): участник → 200, чужой → 404 с `NOT_FOUND_DETAIL`, плюс
  мета-тест `test_guard_is_not_stubbed`. Прежние бизнес-кейсы (401 без JWT,
  403 на привязку RFI для `OBSERVER`, 400 на отказ сервиса, 422 без
  `release_stage_id`) сохранены. 7 → 6 модулей, 66 → 61 тест-функция.
- ✅ **`test_release_stage_scope_route.py`** (6 кейсов) — парные кейсы на
  обеих ветках гварда модуля: `stage_id` (`POST /release-stages/{id}/sync`) и
  `decision_id` (`POST /management-decisions/{id}/send`): участник → 200,
  чужой → 404 с `NOT_FOUND_DETAIL`, плюс мета-тест
  `test_guard_is_not_stubbed`. Заглушка репозитория этапа переведена с
  `object()` на доменную сущность `ReleaseStage` — гвард читает у неё
  `project_id`, без этого решение о доступе не вычислить. Шесть бизнес-кейсов
  пакета Г9 (`409` с `outcome`/`message`/`unknown_section_codes`, `200`
  без отказа, `400` прежнего маппинга) сохранены без изменений.
  6 → 5 модулей, 61 → 55 тест-функций.
- ✅ **Реестр долга синхронен:** 8 → 5 модулей, 73 → 55 тест-функций; каждый
  коммит (по модулю) обновляет реестр и этот журнал, поэтому цифры
  консистентны на любой точке ветки. Сторожевой кейс детектора
  (`test_detector_finds_known_stub_modules`) не переносился — он по-прежнему
  опирается на `test_decisions_routes.py`, который в этом батче не трогали.

### 12.12.2026 — долг №1, батч 6 (последний обычный): два модуля на живом гварде (3 модуля / 27 тестов)

Ветка `fix/gip-isolation-batch6` от `main` `051fb9d` (батч 5 влит в `main`).
Последний обычный батч раскатки долга №1: на живом `enforce_ownership`
переведены последние два модуля, которые ещё строили приложение с заглушённым
гвардом. В реестре осталась только spine-тройка — это отдельное архитектурное
решение владельца (изоляция путей спайна решается по телу запроса, гвард тела
не читает), и она в этом батче не трогалась. Общие фейки — из
`backend/tests/auth_test_utils.py` (`make_actor`, `project_repo_stub`,
`member_repo_stub`, `PERMISSIVE_MEMBERSHIP`, `empty_session`), копий по
модулям нет.

- ✅ **`test_decisions_routes.py`** (9 кейсов) — парные кейсы на ветки гварда
  `project_id` (список, создание, предложения) и `decision_id`
  (чтение, правка, удаление): участник → 200/201/204, чужой → 404 с телом
  `NOT_FOUND_DETAIL`, плюс мета-тест `test_guard_is_not_stubbed`. Фейк
  `decision_repo` отдаёт существующее решение, поэтому единственный источник
  404 в негативе — решение политики доступа. 5 → 4 модуля, 55 → 46 тест-функций.
- ✅ **`test_rfis_routes.py`** (19 кейсов) — парные кейсы на ветки гварда
  `project_id` (список, создание) и `rfi_id` (чтение, правка, эскалация,
  удаление; RFI — это `Task` с `is_rfi=true`, гвард читает `project_id`
  задачи): участник → 200/201/204, чужой → 404 с телом `NOT_FOUND_DETAIL`,
  плюс мета-тест `test_guard_is_not_stubbed`. Кейсы дедупликации предложений
  («предложение исчезает после утверждения / эскалации») сохранены, их
  приложение тоже поднято на живом гварде. 4 → 3 модуля, 46 → 27 тест-функций.
- ✅ **Сторожевой кейс детектора перенесён:** `test_detector_finds_known_stub_modules`
  больше не опирается на выбывший `test_decisions_routes.py` — он проверяет
  модули, остающиеся в реестре (spine-тройка), и отдельно обе ветки скана на
  синтетическом источнике (import общего хелпера + прямая подмена гварда).
  Живых модулей с `apply_auth_overrides` в реестре больше нет. Оба эксперимента
  (заглушка в модуль → мета-тесты красные; сломанная import-ветка → сторож
  красный) — в записке `_analysis/gip_debt1_batch6.md`.
- ✅ **Реестр долга синхронен:** 5 → 3 модуля, 55 → 27 тест-функций; каждый
  коммит (по модулю) обновляет реестр и этот журнал, поэтому цифры
  консистентны на любой точке ветки.

### 05.07.2026 — долг №1, остаток: 8 фиктивных тестов и 3 кейса-ловушки

Ветка `fix/gip-isolation-debt` (от `main` `ecf6a45`). Закрыт «долг в узком
смысле» из инвентаризации `_analysis/gip_debt1_isolation_inventory.md`:
кейсы, которые зеленели без защиты изоляции.

- ✅ **Сервисные кейсы перестали числиться изоляцией.** В
  `test_cross_project_refs.py` снята заглушка гварда: 7 из 8 кейсов —
  доменное правило (`ValueError` на чужой ref), приложение они не строят;
  восьмой (`POST /api/projects/{id}/goals`) переведён на живой гвард с
  фейками актора/сессии/репозиториев и заявляет только маппинг 400.
- ✅ **Проверка типа `StorageObjectNotFoundError`** вынесена из роут-модуля
  в `backend/tests/test_storage_port_contract.py` (предмет — порт).
- ✅ **Три кейса-ловушки переделаны на пару «отказ + законный участник»:**
  `test_k0_sections_isolation_by_body_membership` (404 от политики доступа,
  не от кода роута; участник → 200), `test_pull_k4_access_refusal_source`
  (роль 403 / нет членства 404 с `NOT_FOUND_DETAIL` / участник 200),
  `test_create_project_writes_gip_membership_for_owner` (двойная запись
  П-1 + следствие: членство открывает проект через гвард, чужой ГИП → 404).
- ✅ **Реестр долга синхронен:** `test_auth_test_utils_debt.py` 18 → 17
  модулей, 141 → 132 тест-функции; доказательство — мутации M1/M2
  (записка `_analysis/gip_debt1_traps.md`), тесты падают при снятии
  `ensure_access`, позитивные остаются зелёными.

### 15.12.2026 — пакет К3 (шаг Г10): отчёт о покрытии разделов разбирается и хранится

Ветка `feat/gip-k3-coverage` (от `main` `67219e0`). Контракт спайна ред. 2.5
§5.8/§5.8.1: К3 обязан отдавать покрытие области этапа, ГИП обязан его разобрать.

- ✅ **Разобраны все поля.** `parse_k3_coverage` (домен, чистые функции):
  `coverage_applied`, эхо `section_scope` (нормализовано и дедуплицировано),
  `section_coverage[]` (`code`, `section_state`, `waves_count`,
  `increments_count`, `accepted_count`, `has_gap`), `uncovered_sections`,
  `out_of_scope_waves`.
- ✅ **Снимок сохраняется.** Строка `stage_progress` с `external_id` =
  `spine_external_id` этапа (образец — снимок К4): новые поля
  `coverage_applied`/`section_scope`/`section_coverage`/`uncovered_sections`/
  `out_of_scope_waves`, миграция `03c835e43eef` (enum'ов не добавлено).
  Версия — тела ответа: смена области меняет версию снимка (§5.8 правило 3).
- ✅ **Нарушение инварианта — отказ, а не тишина.** `uncovered_sections` ≠
  {`code` : `has_gap=true`} (§5.8.1 п. 4) и `has_gap` ≠
  (`increments_count = 0`) → `rejected` без записи фактов; ответ СОД целиком
  сохраняется в `spine_call_log.response_body` — расхождение разбирает человек.
- ✅ **Отсутствие блока покрытия** (СОД ещё не выкатил отчёт) не отключает
  синхронизацию статусов: факты применяются, вопрос — в `diagnostics`.
- ✅ **Тесты:** `test_k3_coverage_pull.py` — 9 тестов (все поля и снимок,
  нарушение инварианта + тело в журнале, `has_gap` vs `increments_count`,
  `coverage_applied=false`, пустой `uncovered_sections`, `out_of_scope_waves>0`,
  отсутствие блока, отсутствие дублей, смена области → новая версия).
- ✅ **Интерфейс этапа.** Блок «Разделы в области этапа без покрытия» на
  странице этапа: коды из `uncovered_sections` (плашки), счётчик
  `out_of_scope_waves` при `> 0`; при `coverage_applied=false` — явный текст
  «область не ограничена, покрытие не считается», при отсутствии снимка —
  подсказка выполнить приём К3. Данные берутся из того же `progress` обзора
  (отличительный признак — непустой `coverage_applied`), отдельного роута нет.

### 15.12.2026 — пакет К3 (шаг Г7): обязательный `release_stage_external_id` в запросе pull

Ветка `feat/gip-k3-coverage` (от `main` `67219e0`). Контракт спайна ред. 2.5 §4:
К3/К4/К5 — клиенты ГИПа на стороне СОД, параметр **обязателен** после П2
(фильтр по группировке циклов, §5.3).

- ✅ **Запрос несёт параметр.** `SpineRequest.query` (порт, stdlib-dataclass) +
  `SpineClient` → `httpx` `params`: URL К3 —
  `GET /projects/{code}/increments/?release_stage_external_id=<этап>`.
  Функция `pull_query_params()` — единственная точка формирования параметра;
  К4/К5 получают его же, хотя отвечают `501`: форма запроса из контракта, а
  не из текущей готовности источника СОД.
- ✅ **Идемпотентность не тронута.** `call_key` строится из этапа и схемы
  (`call:pull-k3-<этап>-<схема>`), параметр в него не входит — повтор того же
  этапа даёт тот же ключ. Зафиксировано тестом
  (`test_spine_pull_query_param.py`, 5 тестов: точный URL, К4/К5, стабильность
  ключа, разные этапы).

### 05.07.2026 — пилот долга №1: три модуля больше не глушат enforce_ownership

Ветка `fix/gip-isolation-pilot` (от `main` `8ae190b`). Основание — инвентаризация
долга (`_analysis/gip_debt1_isolation_inventory.md`), записка пилота —
`_analysis/gip_debt1_pilot.md`. Критерий приёмки: тест доказывает изоляцию только
если он падает при удалении защиты.

- ✅ **`test_projects_routes.py`** (4 → 8 функций): общего хелпера-заглушки в
  модуле нет; чтение проекта проверяется парно (участник → 200, чужой → 404 с
  телом `NOT_FOUND_DETAIL`, администратор → 200).
- ✅ **`test_premises_routes.py`** (15 → 24): ветки гварда `project_id` и
  `premise_id` — участник 200/201/204, чужой 404 с телом гварда.
- ✅ **`test_goals_routes.py`** (18 → 28, включая интеграционный кейс на живой
  БД): ветки `goal_id` (GET/PATCH/DELETE/validate) и `project_id`
  (список/создание), та же парность.
- ✅ **Защита от подгонки:** в каждом модуле мета-тест «гвард не заглушён»
  (`enforce_ownership`/`require_permission` вне `dependency_overrides` и
  гвард объявлен на роутере).
- ✅ **Мутации M1–M3** проведены в отдельном временном worktree (снятие
  `ensure_access`, подмена 404 на 200 в резолве проекта, подделка членства на
  чужой проект): негативные кейсы падают, положительные остаются зелёными.
- ✅ **Реестр долга:** 21 → 18 модулей, 178 → 141 тест-функция.

### 15.12.2026 — зеркало К0: стадия из снимка применяется, признаки задания разбираются

Ветка `feat/section-scope-send` (от `main` `901706b`). Контракт спайна ред. 2.5
§3.1, §3.2, §3.4, §8 Г4/Г5. Спека не правилась, СОД-репозиторий не трогался.
Закрыты два дефекта из передачи дел.

- ✅ **Стадия.** `pull_sections` пишет `project_stage` снимка в проект
  (`PP`/`PD`/`RD`; legacy `P` → `PD` на границе чтения, в БД `P` не попадает).
  Применение отражается тремя способами: строка в `diagnostics`
  («стадия проекта применена из снимка СОД: PD → RD»), `logger.info` и поля
  `stage`/`stage_changed` в ответе `POST /api/spine/pull/k0-sections`.
  **Неизвестная стадия (`ЭП`, `EP`, `P2`, произвольный текст) — прежнее
  терпимое поведение:** `parse_k0_sections` поднимает `PullValidationError`,
  снимок отклоняется **целиком до записи** (исход `rejected`, HTTP `422`,
  строка `from_sod` с причиной), `500` не возникает, подмены на `PD` нет,
  стадия проекта остаётся прежней.
- ✅ **Признаки задания.** Разбор: `object_type_source` (`sod`/`gip`) в
  конверте §3.1, `origin` (`preset`/`manual`/`assigned`) и спутники
  `assigned_by_label`/`assigned_at` в строке §3.2. Хранение:
  `projects.object_type_source`, `project_sections.origin`,
  `project_sections.assigned_by_label`, `project_sections.assigned_at`.
  В `SectionOrigin` добавлено `assigned` — иначе снимок с разделом, заведённым
  заданием ГИП (§3.7), отклонялся как «неизвестное значение».
- ✅ **§3.4 «СОД побеждает».** Перезапись признаков идёт тем же применением,
  что `name`/`order`: локальная правка признака в ГИП не выживает, следующий
  pull её перекрывает; снятие признака задания на стороне СОД (`assigned` →
  `manual`) доходит как обнуление спутников. «Не сообщили» (`null`/нет поля)
  известное значение не стирает — та же семантика, что у `object_type`.
- ✅ **Миграция `8d4b2f7c1a90`** (Revises `7c1d9e3a5b02`, ручная, additive):
  два PG-типа `object_type_source`/`section_origin` + четыре nullable-колонки.
  `downgrade` снимает колонки и типы — потери данных СОД нет (признаки
  приходят pull'ом повторно).
- ✅ **Контракт ответа аддитивен:** `SpineK0SectionsPullResult` += `stage`,
  `stage_changed`, `object_type_source`; UUID по-прежнему не выходят.
- ✅ **Тесты:** +17 (`test_spine_k0_stage_and_traits.py`: стадия применяется,
  legacy `P`, стадия не менялась → `duplicate`, 4 варианта неизвестной стадии
  → `rejected` без записи и без `500`, `object_type_source` сохраняется/
  не стирается/неизвестное отвергается/локальная правка перекрывается,
  `origin`+`assigned_*` сохраняются и идемпотентны на повторе, локальная
  правка признаков перекрывается, снятие признака доходит, ответ без UUID).
  Правки существующих — см. §1, запись «Зеркало К0».
- ✅ **Проверки:** `pytest backend/tests/ -q` — 1621 passed (база 1604 + 17);
  `ruff check backend/` — 23 (база, новых нет);
  `npx tsc -p tsconfig.app.json --noEmit` — чисто.

### 15.12.2026 — пакет Г9: `section_scope` в К2 (область этапа уходит в СОД)

Ветка `feat/section-scope-send` (от `main` `901706b`). Контракт спайна ред. 2.5
§5.2/§5.2.1/§5.3–§5.5 и §8 строка Г9: `ReleaseStage.section_codes` впервые
начинает уходить в СОД — областью этапа, ограничением, а не словарём разделов.
Спека не правилась, СОД-репозиторий не трогался.

- ✅ **Груз К2.** Схема `payload_version` — `k2-stage-v1` (прежнее
  `k2-frame-v1` было временным обозначением, имя зафиксировано контрактом и
  согласовано с С4). Новое необязательное поле `section_scope: string[]`.
  Правила §8 Г9 выражены в одном месте —
  `domain/value_objects/release_stage_scope.py::section_scope_payload`:
  `[]` → поля **нет**; `None` → поля нет; непустой список → `trim` +
  дедупликация с сохранением порядка. Дефект «все коды пусты/пробельны» →
  `ValueError` → `400` **до** сети: молча превратить ограничение в «все
  разделы» значило бы применить к этапу не то, что объявил человек (§5.2.1,
  «Молчаливое игнорирование запрещено»).
- ✅ **Разбор `409`.** `SpineSyncService.push_release_stage_calendar` ловит
  `SpinePayloadConflictError` и по конверту §2.2 (тот же механизм, что в Г11:
  `code`/`details`, а не текст ошибки) отличает отказ по области
  (`state_conflict` либо `details.reason="unknown_section_codes"`) от второго
  смысла того же кода (`idempotency_conflict`, §5.5). Первый даёт исход
  `unknown_sections` с человеческим текстом «СОД не нашёл в составе проекта
  разделы из области этапа — этап не записан. Обновите состав (К0-a) и
  повторите отправку… Неизвестные коды: …» и полным списком кодов; второй и все
  прочие ответы уходят прежним путём (`errors.py`).
- ✅ **HTTP.** Роут `POST /api/release-stages/{stage_id}/sync` при исходе
  `unknown_sections` отвечает **`409`** телом того же вида, что успех
  (`outcome`, `message`, `unknown_section_codes`, `k2_status`), через
  `JSONResponse` — `raise` откатил бы транзакцию вместе со строкой
  `spine_call_log` (решение Г11). В `spine_outbox` отказ не ставится: это
  решение СОД по факту состава, а не недоставка; повторять его из очереди
  вслепую нельзя — сначала обновляют К0-a.
- ✅ **UI.** `frontend/src/pages/ReleaseStagePage.tsx`: карточка «Область
  этапа» (область — ограничение, а не весь проект; пустая область = все
  разделы, поле не отправляется) и разбор ответа кнопки «Синхронизировать
  (К1/К2)»: `sectionScopeRefusal()` в `releaseStageApi.ts` вынимает `409` с
  `outcome="unknown_sections"` и показывает сообщение СОД + коды, остальные
  ошибки идут прежним `describeApiError`. Формы создания/редактирования этапа в
  продукте нет (API релиз-этапа — только чтение + sync), поэтому новых роутов
  записи области не заводилось.
- ✅ **Тесты:** +14 (`test_release_stage_section_scope.py` — 11 сервисных:
  `[]` не уходит в груз; `None`/отсутствие — тоже; список уходит кодексами с
  дедупликацией; `409` с известными/неизвестными кодами даёт разные тексты;
  `idempotency_conflict`/`409` без конверта/`422` — прежнее поведение;
  `test_release_stage_scope_route.py` — 3 роут-кейса: `409` с телом
  `outcome`/`message`/`unknown_section_codes`, `200` без изменений, `422` →
  прежний `400`). Модуль роут-кейсов внесён в реестр долга
  `test_auth_test_utils_debt.py` (20 → 21 модуль, 172 → 175 тест-функций):
  гвард `enforce_ownership` в нём заглушён, как в соседних модулях спайна, а
  изоляция этими кейсами не измеряется. Существующие тесты не удалялись и не
  менялись, кроме самого реестра долга.
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1596 passed, 0 failed, 0 errors**
  (2:11; после правок по вердикту аудита — **1604 passed**, 1:49);
  `ruff check backend/` — 23 (baseline 23, новых нет);
  `npx tsc -p tsconfig.app.json --noEmit` — чисто; `npm run build` — зелёный
  (`tsc -b` + `vite build`, 2968 модулей).
- ⏳ **Дальше:** Г10 — разбор отчёта о покрытии разделов в К3 (§5.8).

### 15.12.2026 — правки по вердикту аудита пакета Г9 (3 MAJOR / 11 MINOR / 8 INFO)

Аудит (`docs/audit/2026-12-15-gip-g9-section-scope.md`) вынес CHANGES REQUIRED:
`409` классифицировался по одному коду конверта (ложный диагноз на соседнем
смысле того же кода), второй путь отправки К2 терял разобранный исход и
рапортовал «в очереди» при пустой очереди, груз К2 не нёс обязательного
`status` (приёмная сторона отвечала `422` на любой К2). Контрактные имена,
путь, scope и правила области (`[]` не отправляется; `null`/отсутствие = все
разделы) не менялись.

- ✅ **M1 — три причины `409` различаются.**
  `release_stage_scope.classify_section_scope_refusal` возвращает исход и текст:
  `unknown_sections` (`details.unknown_section_codes` либо
  `details.reason="unknown_section_codes"`) — «обновите состав (К0-a) и
  повторите»; `external_id_mismatch` (`details.reason=
  "external_id_object_mismatch"`, §7.1) — «идентификатор занят другой записью,
  состав тут не поможет»; `unrecognized_state_conflict` (иной `state_conflict`) —
  «причина не детализирована». `idempotency_conflict` и `409` без конверта идут
  прежним путём `errors.py`.
- ✅ **M2 — второй путь К2 без тихого успеха.** Роут
  `POST /api/management-decisions/{id}/send` переносит `outcome`/`message`/
  `unknown_section_codes` тем же помощником, что `/release-stages/{id}/sync`
  (`_carry_k2_outcome`), отвечает `409` при отказе и ставит `status="queued"`
  **только** при непустом `outbox_ids` (иначе `failed`). Тот же разбор показан
  в `ManagementDecisionPanel`, а не только в UI синхронизации этапа.
- ✅ **M3 — груз К2 полон по §5.2.** Добавлены `status` (обязательное поле) и
  фактическая рамка `actual_start_date`/`actual_end_date`; плановая рамка была.
  Покрыто тестом `test_k2_payload_has_all_required_fields` (состав груза
  сверяется с перечнем обязательных полей §5.2).
- ✅ **MINOR:** один текст отказа без повторного перечисления кодов (m1);
  отказ выведен в отдельное предупреждение, не в канал успеха (m2); удалён
  висячий комментарий (m3); докстрока нормализации говорит правду про пустые
  коды (m4, и `API.md`); текст про очистку области не обещает несуществующей
  формы (m5); тип роута `-> SpineSyncResult | JSONResponse` (m6); докстрока
  `SpinePayloadConflictError` описывает все три смысла (m7); счётчик тестов в
  `TASKS.md` исправлен (m8); `API.md` приведён к факту, включая
  `status="rejected"` (m9); тест без `await` больше не объявлен `async` (m10);
  имя роут-кейса соответствует проверке (m11).

### 15.12.2026 — правки по вердикту аудита пакета Г11 (1 BLOCKER / 3 MAJOR / 10 MINOR / 6 INFO)

Ветка `feat/assignment-send`. Аудит (`docs/audit/2026-12-14-gip-g11-assignment.md`)
вынес CHANGES REQUIRED: повтор задания после недоставленного ответа превращался в
ложное расхождение (B1), а `2xx` с непонятным телом гасил следующий повтор как
«уже применено» (M2). Исправлено без смены контрактных имён (путь, схема, scope,
состав полей — как согласовано с С14).

- ✅ **B1 — факт задания фиксируется один раз.** Новая таблица `spine_assignment`
  (+ PG-типы `assignment_kind`, `assignment_outcome`), миграция `7c1d9e3a5b02`
  (`down_revision=f3c4d5e6a7b8`); домен — `entities/spine_assignment.py`
  (`AssignmentFact`), порт `SpineAssignmentRepository`, адаптер
  `SqlAlchemySpineAssignmentRepository`, DI `get_spine_assignment_fact_repo`.
  `assigned_at` и тело §3.7 пишутся при **создании** задания и при повторе уходят
  байт-в-байт теми же (тот же `payload_hash`), поэтому повтор без изменения
  намерения → `200 duplicate`, а не `409`. Сервис задания больше не пересчитывает
  момент решения и не опирается на `last_ok` журнала.
- ✅ **M1 — два вида `409` различимы.** Адаптер `client.py` сохраняет разобранное
  тело ответа и для не-2xx (`SpineResponse.body`), `SpineError` получил `code` и
  `details` (конверт §2.2), `SpineCallService` передаёт их в доменные ошибки.
  Новый исход `AssignmentOutcome.IDEMPOTENCY_CONFLICT` (HTTP 409, тон warning,
  подпись «Версия уже приходила») с текстом «это задание уже отправлялось, ответ
  не дошёл — сверьте состав проекта»; `value_already_set` по-прежнему «разберите
  расхождение» + `details.current_value` («В СОД уже задано: «…»»).
- ✅ **M2 — тихий успех исключён.** Факт задания хранит **разобранный исход**
  (`outcome`), а не HTTP-статус; повтор гасится только `SETTLED_OUTCOMES`
  (`applied`/`duplicate`), `unexpected_response` оставляет задание открытым и
  повтор уходит в сеть.
- ✅ **M3 — тесты:** повтор после потерянного ответа (сравнение `payload` и
  `call_key` байт-в-байт при сдвинутых часах), стабильность факта (одна строка,
  `assigned_at` из записи), изменённое основание → новое задание, различение двух
  `409` через настоящий `SpineClient` + конверт §2.2 (`httpx.MockTransport`),
  отсутствие тихого успеха на `200 {"ok": true}`.
- ✅ **MINOR по отчёту:** S1 — причина/`current_value` в тексте `409`; S2 — признак
  «нет основания» берётся из `details.reason="reason_required"`, подстрочный
  запасной путь с комментарием; S3 — `value` в DTO ≤255 (точная граница 20 —
  доменное правило для `section`); S4 — тест «`OBJECT_TYPE_OPTIONS` == `ObjectType`";
  S5 — панель задания показывается только ГИПу/администратору (иным ролям —
  пояснение, а не форма, приводящая к 403); S6 — исключения
  `UNGUARDED_PATH_PARAMS` ключуются парой (имя, path) + тест на устаревание;
  S7 — `SpineContract.K6 → project:assign` в предпроверке scope; S8 — неизвестный
  исход → 502, а не 200; S9 — `npm run build` прогнан (зелёный); S10 — тексты
  ARCHITECTURE/CONTEXT/DATABASE/TASKS про «идемпотентность без отдельной таблицы»
  исправлены на фактическое поведение. I1 — `DROP TYPE IF EXISTS
  spine_contract_old` в `downgrade` ревизии `f3c4d5e6a7b8` (повторный откат после
  аварии не падает).
- ✅ **Проверки:** `pytest backend/tests/ -q` — см. метрики §6; `ruff check backend/`
  — 23 (baseline 23, в изменённых файлах 0); `npx tsc -p tsconfig.app.json --noEmit`
  и `npm run build` — зелёные; миграция `upgrade → downgrade -1 → upgrade head`
  на dev-базе.
- ℹ️ **Не менялось:** путь `/projects/{code}/assignments/sync/`, схема
  `k6-assignment-v1`, scope `project:assign`, состав и имена полей §3.7, формат
  `assigned_at` (`%Y-%m-%dT%H:%M:%SZ`), ответ роута `{outcome, ok, message, …}`.
  Git-операции в этом шаге не выполнялись.
### 15.12.2026 — пакет Г11: задание сверху ГИП → СОД (контракт ред. 2.5 §1.4/§3.7)

Ветка `feat/assignment-send` (от `main` `cd1e730`). Реализован **исходящий**
поток «задание сверху»: единственный случай, когда ГИП меняет данные проекта,
являющиеся правдой СОД, — разовое исключение, а не режим.

- ✅ **Клиент спайна.** `SpineAssignmentService` (`domain/services/`) +
  `value_objects/spine_assignment.py`: одно задание за вызов (пакетной
  отправки нет), поля строго по §3.7 — `external_id`, `project_code`, `kind`,
  `value`, `name` (только `kind="section"`), `reason` (обязателен),
  `initiator_label`, `assigned_at`, `payload_version`. Путь
  `/projects/{code}/assignments/sync/`, схема `k6-assignment-v1` (в теле
  `payload_version`; заголовок версии клиент спайна не отправляет — как и в
  К1/К2), `Idempotency-Key` = ключ вызова по каноническому телу.
- ✅ **Автор и момент решения — из ГИП.** `initiator_label` = отображаемое имя
  текущего пользователя (`user.name`), `assigned_at` = момент решения на
  сервере (ISO-8601 UTC `Z`). Внутренние UUID в груз не уходят — проверено
  тестом по regex UUID и по id пользователя/проекта.
- ✅ **`external_id` = `gip-assign-<hex16>`.** Выводится из существа решения
  (проект, вид, значение, наименование, основание): присвоен один раз, для
  другого решения не переиспользуется, повтор того же решения идемпотентен
  без отдельной таблицы (успешная строка журнала `spine_call_log`
  `contract=K6` гасит повтор: `skipped`, `sent=false`).
- ✅ **Разбор ответов** (`AssignmentOutcome` + человеческие тексты):
  `200 applied` — применено; `200 duplicate` — успех без новой записи;
  `409` — `value_already_set`: «В СОД уже задано другое значение — разберите
  расхождение», отдаётся HTTP **409**, а не 5xx (не сбой сети); `422` — причина
  (нет основания → `reason_required` до сети, прочий отказ — текст конверта
  §2.2); `403` — нет scope `project:assign` («обратитесь к администратору
  СОД»); `404` — проекта нет в СОД; сбой связи — `503`; `2xx` без понятного
  `status` — `502` (`unexpected_response`): тихого успеха нет.
- ✅ **Роут** `POST /api/spine/projects/{project_code}/assignments` (ГИП/`ADMIN`
  + членство в проекте; код в пути, гвард его не сопоставляет — членство
  проверяет обработчик, отказ `404`). Отказы возвращаются `JSONResponse`,
  чтобы транзакция зависимости не откатила строку журнала.
- ✅ **Миграция** `f3c4d5e6a7b8`: `spine_contract += 'K6'`
  (`ALTER TYPE … ADD VALUE IF NOT EXISTS`, откат пересоздаёт тип и отказывает
  при наличии строк `K6`) — по образцу `f1b2c3d4e5f6` (К0). Накатана на
  `gip_assistant` (`127.0.0.1:5555`, имя сверено), голова `f3c4d5e6a7b8`.
- ✅ **Фронтенд:** панель `AssignmentPanel` («Задать в СОД (исключение)») на
  странице проекта, `api/assignmentApi.ts`, `hooks/useAssignment.ts`; в UI
  прямо сказано, что это исключение и что ГИП ничего не ждёт от СОД; ответ
  показывается человеческим текстом, расхождение — предупреждением. Словарь
  контрактов дополнен `K0`/`K6` (`spineDictionary.ts`, `releaseStageApi.ts`).
- ✅ **Тесты:** +15 `test_spine_assignment.py` (`httpx.AsyncClient` +
  `ASGITransport`, живой `enforce_ownership` — долг реестра гварда не вырос):
  успех и точный груз по §3.7, `duplicate`, `409` (человеческий текст, а не
  сбой), `422` без основания и `422` от СОД, `403`, `404` (СОД и локальный),
  `503`/`502`, отсутствие UUID, один объект на вызов, повтор без второго
  задания, другое основание — новое задание, роль не ГИП.
- ✅ **Инвентаризации:** `test_route_access_guards.py` — маршрут в
  `NO_OWNERSHIP_PARAM_ROUTES` (вид `path-параметр-код`), `project_code` в
  `UNGUARDED_PATH_PARAMS`, размер инвентаря 21 → 22;
  `test_role_access_matrix.py` — валидное тело в `BODY_SAMPLES` (иначе `422`
  от Pydantic маскировал ролевой гейт).
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1575 passed**, 0 failed
  (базовая линия 1559; +15 новых тестов и +1 параметризованный кейс матрицы
  прав); `ruff check backend/` — 23 (baseline 23, в изменённых файлах 0);
  `npx tsc -p tsconfig.app.json --noEmit` — чисто. `npm run build` не
  прогонялся (в песочнице падает по внешним причинам — отметка ниже).
- ⚠️ **Права:** ГИП **не** получает права менять состав пакетом и не
  перезаписывает правду СОД; после применения значение приходит обратно
  обычным pull'ом (К0-a) — приёмную сторону и контрактные имена не меняли.
  `spine_outbox` для задания намеренно не используется: задание — решение
  человека, а не поток состояния; недоставленное показывается как недоставленное.

### 15.12.2026 — правки по вердикту аудита пакета `feat/preset-codes-alignment` (3 MAJOR / 7 MINOR / 8 INFO)

Ветка `feat/preset-codes-alignment` (HEAD `9717595`), вердикт
`docs/audit/2026-12-14-preset-codes-alignment.md` (**CHANGES REQUIRED**) и аудит
безопасности `docs/audit/2026-12-14-gip-db-recreate-safety.md` (**APPROVE**,
M-2 совпадает с M1 ниже). Схема БД и решения владельца не менялись; миграций
нет (`alembic check` — «No new upgrade operations detected», голова
`f2c3d4e5f6a7`).

- ✅ **M1 — рецепт для базы с удалённой ревизией** (`docs/context/DATABASE.md`:
  шапка + раздел «Если в `alembic_version` стоит удалённая ревизия
  `c4e6a8b0d2f4`»): сверка имени базы, `alembic stamp --purge f2c3d4e5f6a7`
  (обычный `stamp` на такой базе **сам падает** — alembic резолвит текущую
  версию через каталог ревизий, проверено по `alembic/command.py` и
  `runtime/migration.py`), эквивалент `UPDATE alembic_version …`, снятие
  `alembic_section_code_map`, проверка `current/upgrade/check`. Фраза «удаление
  безопасно для цепочки» заменена на «безопасно для чистых баз и баз на
  `f2c3d4e5f6a7`; копию из `bfe8737` приводим штампом». Оговорка про данные
  старой копии («не сохраняем по решению владельца 14.12.2026») — там же.
- ✅ **M2 — `TASKS.md` без ложных утверждений о Г3:** сводка «Г1/Г2/Г3 —
  сделаны 15.12.2026» переписана: Г1/Г2 — сделаны, **Г3 отменён** решением
  владельца 14.12.2026 (ревизия `c4e6a8b0d2f4` удалена, база пересоздана,
  переноса не было, таблицы `alembic_section_code_map` нет, вопрос владельцу
  закрыт); цифры В10 (26/75/26) помечены как история отменённого шага. У
  исторической записи журнала «пакет Г1 + Г3» заголовок помечен «↩ Г3 отменён».
- ✅ **M3 — пресеты = построчное зеркало К0-b (19/11):** `section_presets.py`:
  `SectionPreset` получил `parent_code`; ПД-пресет нелинейного типа —
  **19 строк** (13 разделов + 6 подразделов `ИОС1`…`ИОС6`, `order` 6…11 сразу
  за `ИОС`, далее 12…19), ПП-пресет — **11 строк** (5 + 6); константы
  `PD_PRESET_NONLINEAR_19` / `PP_PRESET_11` (прежний legacy `PD_PRESET_19` не
  воскрешён — имя намеренно другое). `IOS_SUBSECTION_NAMES` **подключён к
  поведению**: строки подразделов строятся из него (`IOS_SUBSECTION_PRESET`) —
  это единственный источник имён, гвард падает на редактированном имени,
  пропуске строки и чужом `parent_code`. Зеркальность сверена с СОД
  построчно (12 пар, коды + порядок; тест `test_section_presets_mirror.py`).
  В `project_sections` по-прежнему пишутся только строки верхнего уровня
  (`preset_top_level`: 13/5, `order` 1…n) — колонки `parent_code` в таблице нет
  до Г5, подразделы приходят снимком К0-a; это отклонение **по схеме, а не по
  составу**, зафиксировано в `DATABASE.md`, `ARCHITECTURE.md`, `CONTEXT.md`.
- ✅ **MINOR:** m1 — гвард больше не подменяет пустой `Mapping` модульным
  `PRESETS`, неизвестная стадия даёт `RuntimeError`, а не `KeyError`; m2 —
  докстринг `preset_for_stage` говорит правду (совместимая обёртка, точка
  выбора — `preset_for`); m3 — «зеркало» уточнено: коды и порядок — зеркало,
  наименования верхнего уровня — локальный дефолт до первого К0-a; m4 —
  `test_project_sections.py` 866 → **784** строки (пресеты вынесены в
  `test_section_presets_mirror.py`, валидатор гранулярности — в
  `test_backlog_item_service.py`); m5 — скан «карт переименования» расширен на
  `backend/scripts` + маркеры `SECTION_CODE_MAP`/`ALIASES`/`RENAME` и поиск пары
  «legacy-код → код СОД» в литерале словаря; `ЭОМ` добавлен в `_LEGACY_PD_CODES`;
  m6 — п. 11 `CONTEXT.md` помечен «↩ заменено 15.12.2026, см. п. 12–13»;
  m7 — докстринг сид-ревизии `d0e1f2a3b4c5` фиксирует, что пресет вморожен на
  дату и матрицу `PRESETS[(stage, object_type)]` не повторяет.
- ℹ️ **INFO:** i1 — `PP_SECTION_CODES` теперь участвует в гварде (коды верхнего
  уровня ПП обязаны совпадать со справочником §1.3.1); i3 — счётчики
  `DATABASE.md` сверены с живой БД (54 таблицы, 188 индексов, 54 PK / 25 UNIQUE
  / 109 прочих; группа «Служебные» — `alembic_version` + `alembic_seed_sections`);
  i4 — комментарий «8 комбинаций» в `spine_sync_service.py` исправлен на 12;
  i7 — в докстринг `preset_for` добавлено следствие «жилой РД при `object_type=NULL`
  получит `ТХ`, после К0-a строка станет `archived`». i2/i5/i8 — без действий
  (территория Г5, чужое дерево, `.gitignore` — см. открытые вопросы в worklog).
- ✅ **Реестр долга изоляции (`test_auth_test_utils_debt.py`) не менялся и
  сходится:** новые/перенесённые модули гвард не глушат (AST-скан не находит в
  них `apply_auth_overrides`/`dependency_overrides[enforce_ownership]`), поэтому
  20 модулей / 172 функции остаются верными; сторожевой
  `test_debt_registry_is_actual` зелёный.
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1559 passed, 0 failed,
  0 errors** (138.6 c; +5 к прошлому прогону: 11 новых тестов зеркала, из них 6
  перенесены из существующих модулей; 6 ERROR `test_storage_adapters.py` в этом
  окружении не воспроизводятся — полный доступ к `backend/uploads/`);
  `ruff check backend/` — **23** (baseline 23, новых 0); `alembic current` →
  `f2c3d4e5f6a7 (head)`, `alembic check` — «No new upgrade operations detected».
  Живая БД после прогона: `projects` = 0, `project_sections` = 0 (тесты
  убирают за собой).

### 15.12.2026 — чистый старт по СОД: перенос старых кодов отменён, база пересоздана

Ветка `feat/preset-codes-alignment` (HEAD `bfe8737`). Основание — решения
владельца от 14.12.2026: «всё, что осталось в старых базах ГИП, не интересует;
СОД — источник истины, составы проекта и комплектов РД не должны отличаться»;
«`ПОД` по новому ПП № 87 входит в `ПОС`, отдельного раздела нет»; «никаких
архивов не делай, базу новую накатывай, нужных данных для сохранения там нет,
только тесты». Эта запись **отменяет** пункт Г3 предыдущей записи (перенос
значений `project_sections.code` миграцией).

- ❌ **Перенос старых кодов убран.** Ревизия
  `c4e6a8b0d2f4_migrate_section_codes_to_sod.py` и её тест
  `test_section_code_migration.py` удалены: переносить нечего, база
  разворачивается с нуля. Цепочка не порвана: ревизия была головой и ни один
  `down_revision` на неё не ссылался, `upgrade head` теперь ведёт до
  `f2c3d4e5f6a7`. Карт `СХ→ПЗУ`/`ИО→ИОС`/`ТК→ТХ`/`ВК→ИОС2`+`ИОС3` в коде и в
  ревизиях больше нет (проверяется тестом).
- 🧹 **Вмороженный пресет сида `d0e1f2a3b4c5` приведён к словарю СОД:** было
  19 кодов локального справочника (`СХ`, `ИО`, `ЭС`, `ЭОМ`, `ОВ`, `ВК`, `СС`,
  `ГС`, `ТК`, `ПОД`), стало 13 кодов ПП № 87 п. 3(1) — дословно как
  `PD_PRESET_13`; РД-пресет (11 марок) уже был подмножеством словаря СОД.
  На новой базе ревизия — no-op: проектов нет, строк она не создаёт.
- 🧹 **Подразделы ИОС — полные имена по ПП № 87:** добавлено локальное зеркало
  `section_presets.IOS_SUBSECTION_NAMES` (`ИОС1`…`ИОС6`: «Подраздел 5.1.
  Система электроснабжения» … «Подраздел 5.6. Система газоснабжения») с гвардом
  `_assert_ios_subsections_are_full()` при импорте. Строки подразделов, как и
  раньше, пишет только снимок К0-a из СОД; марки таблицы В.1 (`ЭС`, `ВС`, `ВО`,
  `ОВ`, `СС`, `ГС`) кодами не являются и в коде не хранятся.
- 🧹 **`ПОД` отдельного раздела нет** (входит в `ПОС`): ни в пресетах, ни в
  справочниках, ни в сид-ревизии; `ПОС` — во всех ПД-пресетах (13/13/13/10).
- 🧹 **Архивов нет:** понятие «архивный раздел» для legacy-строк не вводилось
  (в прошлом коммите его и не было — проверено); `ПОД`/`ЭОМ`/`ЭС`/`ОВ`/`СС`/`ГС`
  не «архивируются», а просто отсутствуют в чистом старте.
- ✅ **База пересоздана** (имя сверено `SELECT current_database()` =
  `gip_assistant`, контейнер `gip_db`, порт 5555): старая база удалена, новая
  создана пустой, `alembic upgrade head` → `f2c3d4e5f6a7`, сид разделов/пресетов
  выполнен. Точные команды и числа строк — worklog
  `_analysis/gip_clean_start_sod_codes.md` (вне репозитория).
- ✅ **Тесты:** новый `backend/tests/test_sod_only_sections.py` (9 тестов):
  (а) в пресетах и в сид-ревизии только коды словаря СОД; (б) `ПОД` нет, `ПОС`
  есть; (в) подразделы ИОС названы полно (+ гвард падает на сокращённом имени и
  неполном наборе); (г) карт переименования нет; (д) одна голова Alembic,
  линейность, удалённой ревизии нет. Существующие тесты не удалялись и не
  ослаблялись.
- 📄 **Docs:** `DATABASE.md` (шапка, таблица миграций, §2.42, раздел сида),
  `CONTEXT.md` (§4 п. 12–13, §5), `TASKS.md` (эта запись).

### 15.12.2026 — пакет Г1 + Г3: пресеты ГИП = зеркало СОД, миграция кодов `project_sections` с отчётом В10 — **↩ Г3 отменён в тот же день**

> **Актуальный статус Г3 — «отменён»** (решение владельца 14.12.2026, запись
> «чистый старт по СОД» выше): ревизия `c4e6a8b0d2f4` удалена, перенос не
> выполнялся, `alembic_section_code_map` не существует. Текст ниже — история
> шага, а не состояние кода или базы.

Ветка `feat/preset-codes-alignment` (от `main` `533f64e`). Основание —
контракт спайна `SPINE_CONTRACTS_K1_K5.md` ред. 2.5: §8 Г1/Г2/Г3, §3.3/§3.3.1
(12 комбинаций, ПД 13/13/13/10, ПП 5 кодов, подразделы `ИОС1…ИОС6`), §3.4
(СОД побеждает), §3.6 п. 2 (алиасов кодов нет), §14.1 В10 (миграция разрешена
с обязательным отчётом).

- ✅ **Г1 — пресеты переписаны на набор СОД** (`section_presets.py`):
  `PD_PRESET_19` удалён; вместо него матрица `PRESETS[(stage, object_type)]` —
  12 комбинаций как К0-b: ПД `13/13/13/10` (нелинейные типы — 13 разделов
  п. 3(1) ПП № 87, `ПО`/`ТКР`/`ЗС` только у линейного объекта), РД
  `10/11/11/2`, ПП `5/5/5/5`. Точка входа — `preset_for(stage, object_type)`;
  `preset_for_stage(stage)` сохранён как обёртка (тип объекта неизвестен до
  первого pull К0-a, §3.1.1). Расширение механики до пары `(stage, object_type)`
  выбрано вместо «одного набора на стадию», потому что `projects.object_type`
  уже существует (шаг Г4) и К0-b адресуется именно парой — это правка одной
  функции, а не переделка.
- ✅ **Г2 — локальная правда пресета убрана:** утверждение о совпадении кодов
  удалено; неизменяемые кортежи и `MappingProxyType`; гвард
  `_assert_presets_are_sod_subsets()` выполняется при импорте и падает
  `RuntimeError`, если пресет содержит код вне справочника своей стадии, порядок
  не сплошной или коды дублируются. Копии справочников СОД
  (`PD_SECTION_CODES` 16, `RD_SECTION_CODES` 21, `PP_SECTION_CODES` 5) лежат
  рядом и сверяются тестом.
- ✅ **Г3 — миграция кодов в данных** (ревизия `c4e6a8b0d2f4`, данные, DDL не
  меняется): `СХ→ПЗУ`, `ИО→ИОС`, `ТК→ТХ`, `ВК→ИОС2`+`ИОС3` — только для
  стадий `PD`/`PP`. **Целевые коды `ВК` — `ИОС2`/`ИОС3`, а не `ВС`/`ВО`**:
  ред. 2.5 (§0) отменила старые `mark` подразделов (`ЭС`, `ВС`, `ВО`, `ОВ`,
  `СС`, `ГС`) как коды, коды подразделов — `ИОС1…ИОС6` (§3.3, `subsection_code`);
  запись `ВК→ВС+ВО` создала бы ровно то нарушение П1, которое миграция
  устраняет. **↩ Отменено 15.12.2026:** решение владельца «старые данные не
  нужны» — ревизия удалена, перенос не выполняется; текст ниже сохранён как
  история шага. Отчёт В10: **26 проектов, 75 переименований** (`ИО`=25, `СХ`=25,
  `ТК`=25), **26 разделений `ВК`** (создано 26 копий `ИОС3`), 0 пропусков,
  498 → 524 строки. Обратимость — журнал `alembic_section_code_map`
  (`old_code`/`old_name`/`old_order`/`created_section_id`): `downgrade`
  восстановил 101 строку, удалил 26 копий, вернул таблицу к 498 строкам;
  повторный `upgrade` дал те же числа. `ЭОМ`, `ПОД`, `ЭС`, `ОВ`, `СС`, `ГС`
  **не менялись** — вопрос владельцу поднят (§4), решение не принято.
- ✅ **Тесты:** +9 `test_section_code_migration.py` (карта, обратимость,
  идемпотентность, разделение `ВК`, «целевой код занят», РД не трогается,
  отложенные коды в отчёте) и пресетные тесты переписаны на множества СОД
  (`test_presets_by_stage_and_object_type`, `test_every_preset_is_sod_subset`,
  `test_local_preset_edit_is_rejected`, `test_pd_preset_is_mirror_of_sod`).
  Существующие тесты не удалялись: их ожидания приведены к контракту (19 → 13,
  `PD_PRESET_19` → `PD_PRESET_13`), проверки усилены равенством множеств.
- ✅ **Проверки:** `pytest backend/tests/ -q` — **1554 passed** (базовая линия
  1543; +11), 0 failed; `ruff check backend/` — 23 (baseline 23, в изменённых
  файлах 0); Alembic `upgrade → downgrade → upgrade` на живой БД
  `gip_assistant` (имя БД сверено `current_database()`), `alembic check` —
  «No new upgrade operations detected».
- ⚠️ **Не входило в пакет и не менялось:** подразделы ИОС (`ИОС1…ИОС6`)
  строками пресета не создаются — `project_sections` плоская (нет
  `parent_code`), коды подразделов приходят строками снимка К0-a; материализация
  подразделов сидом — отдельный шаг, если понадобится. Маршруты «задания сверху»
  (Г11), `section_scope` в К2 (Г9) и разбор покрытия в К3 (Г10) — отдельные
  пакеты.
- 📄 **Docs:** `DATABASE.md` (§2.42, таблица миграций, шапка), `API.md`
  (`POST /api/projects` — состав стартового пресета), `CONTEXT.md` (§4 п. 12),
  `TASKS.md` (§2, §4, §6). Worklog с транскриптом В10 и открытым вопросом —
  `_analysis/gip_g1_g3_presets_codes.md`.

### 14.12.2026 — правки по вердикту двух аудитов пакета Г12 (409 на всех путях, изоляция, безопасный текст, терпимый список)

Ветка `feat/stage-pp`, второй коммит пакета Г12 (после `3e6061b`). Основание —
два независимых отчёта: `docs/audit/2026-12-14-gip-stage-pp.md` (CHANGES
REQUIRED: M1, M2, m1–m6) и
`docs/audit/2026-12-14-gip-stage-pp-security.md` (CHANGES REQUIRED: S-1…S-8).
Пресеты и коды разделов не менялись, миграций Alembic нет (стадия — строка),
фронтенд не менялся.

- ✅ **M1/S-2 — иерархия исключения.** `UnknownStageError` больше не наследует
  `ValueError`: появилась база `DomainDataError` (`enums.py`). Причина дефекта:
  широкие `except ValueError` в роутах перехватывали доменный отказ раньше
  зарегистрированного обработчика и подменяли обещанный `409` на `404`
  (overview) и `400` (sync). Дополнительно в трёх местах (`release_stages.py`,
  `spine.py::sync_release_stage`, `spine.py::pull_k0_presets`) перед широким
  перехватом явно стоит `except UnknownStageError: raise` — страховка от
  возврата наследования. Тесты на каждый путь: список этапов, overview (и через
  сервис, и через гвард), sync, pull К3/К4/К5.
- ✅ **S-3 — изоляция.** Дефект строки больше не выходит наружу до решения о
  доступе: `access.raise_unreadable_stage` проверяет роль/членство по
  `project_id` (без декодирования стадии), и только затем бросает доменный
  `409`; без прав — унифицированный `404` с `NOT_FOUND_DETAIL`. Чтобы
  проверить доступ, когда строку нельзя прочитать как домен, добавлены
  запросы только по id: `ProjectRepository.get_id_by_code`,
  `ReleaseStageRepository.project_id_of`. Гейт этапов (`stage_id`,
  `release_stage_id`), pull К3/К4/К5, К0-a и карточка проекта используют один
  хелпер. Тесты: «чужой испорченный проект/этап → 404», «свой → 409».
- ✅ **S-5 — безопасный текст и лог.** Обработчик `409` больше не отдаёт
  `str(exc)`: `detail` собирается из полей (`safe_stage_code`: удаляются все
  символы категории `C` — управляющие, bidi-переопределения `U+202A..U+202E`,
  изоляты `U+2066..U+2069`, zero-width; обрезка до 20 символов), в тело
  добавлено машинночитаемое `reason: "unknown_stage"` (§1.3 п. 1). Полный текст
  уходит в лог `logger.warning` с `%r` (repr экранирует непечатаемые символы —
  bidi-подделка строки журнала значением невозможна). Тест на bidi/перевод
  строки в значении стадии.
- ✅ **S-1 — терпимый список проектов (решение владельца).** `GET /api/projects`
  отдаётся целиком: строка с нечитаемой стадией приходит с `stage=null` и
  фактическим кодом в `stage_raw` (очищенным), `logger.warning` в лог. Строка
  не скрывается и пустой успех не возвращается. Карточка проекта и
  синхронизация по-прежнему дают `409`. Порт-документация
  `get_all`/`get_by_member` закрепляет терпимость; `_to_model` отказывается
  сохранять такую строку (иначе `NOT NULL`/подмена `PD`). CLI
  `seed_project_sections.py`: строка с дефектом пропускается с предупреждением
  (в `--preset auto` ПД-пресет молча не подставляется, `--all` не рвётся).
- ✅ **S-6/M2 — ложные утверждения в коде и доках.** `section_presets.py`:
  комментарий ПП-пресета приведён к факту (`ПЗУ`/`ИОС` в `PD_PRESET_19`
  отсутствуют — там `СХ`/`ИО`; подмножеством набор не является) и снято
  «перезаписывается pull'ом К0-b» (К0-b — образец, в БД не пишется §3.3;
  состав проекта приводит К0-a). `DATABASE.md` — то же. `TASKS.md`/`CONTEXT.md`
  — фронтенд в пакете **менялся**, `EP` из `STAGE_TYPE_LABELS` удалён;
  заявление «`npm run build` зелёный» к этому пакету не относится и сборка
  после сужения union-типа **не проверялась** (M4).
- ✅ **S-8 — живой гвард в тестах.** Роут-кейсы `test_stages_pp_pd_rd.py`
  переписаны по образцу `test_rfis_isolation.py`: `enforce_ownership`
  реальный, подменяются только актор и репозитории. Модуль убран из реестра
  долга `test_auth_test_utils_debt.py` (21 → 20 модулей, 188 → 172
  тест-функции).
- ✅ **Долг (не правится в пакете):** расхождение ПД-пресета со справочником
  СОД (`СХ↔ПЗУ`, `ИО↔ИОС`, `ТК↔ТХ`, лишние `ЭОМ`/`ПОД`, `ВК` = `ВС`+`ВО`)
  записано в §4 со ссылкой на оба отчёта аудита; пресеты не менялись.
- ✅ **Тесты и линтер:** `pytest backend/tests/ -q` — **1537 passed** (было
  1516; +21 кейс, тестов не удалялось), 0 failed, 6 ERROR — sandbox-baseline
  `test_storage_adapters.py` (`PermissionError` на `backend/uploads/_pytest_tmp`).
  `ruff check backend/` — **23** (baseline 23, новых 0; по изменённым файлам 0).

### 13.12.2026 — стадии ПП/ПД/РД: `ЭП` удалён, ПП-пресет из пяти кодов, терпимое чтение стадии

Контракт спайна ред. 2.3 (`SPINE_CONTRACTS_K1_K5.md`), сторона ГИП: §1.3 (единый
перечень стадий), §1.3.1 (ПП-пресет), §3.3 (пресеты ГИП — зеркало пресетов
СОД). Решения владельца: Д4 (ПП-пресет — локальная копия зеркала, как 19/11),
Д2 (терпимое чтение неизвестной стадии безусловно), миграция данных `EP → PD`
**не делается**. Спека и репозиторий СОД не правились. Фронтенд **правился** в
этом же пакете (см. §2: `releaseStageApi.ts`, `spineDictionary.ts` — `EP`
удалён, `ProjectPage.tsx`, `ProjectsPage.tsx`); запись от 13.12.2026
исправлена 14.12.2026 по вердикту аудита Г12 (M2).

- ✅ **Шаг 0 (замер до правок):** `SELECT stage, count(*) FROM release_stages
  GROUP BY stage` на живой БД — `PD` 1 строка; `projects` — `PD` 26 строк;
  строк со `stage='EP'` **ноль**. Вопрос владельцу о миграции не потребовался.
- ✅ **`StageType` (домен):** `EP` удалён (удаление, не алиас), `PP` — смысл
  уточнён: «Предпроектная проработка» (концепция, эскиз). Перечень —
  `PP`/`PD`/`RD`, один-к-одному со стороной СОД.
- ✅ **ПП-пресет:** `PP_PRESET_5` — ровно пять кодов `ПЗ, ПЗУ, АР, КР, ИОС`
  (наименования согласованы с кодами СОД, порядок нормативный).
  `preset_for_stage()`: `PP` → ПП-пресет, `RD` → `RD_PRESET_11`,
  `PD`/неизвестная/пустая → `PD_PRESET_19` (прежний дефолт сохранён),
  `PD_STAGES` = `{PD}`. Пресет — локальная копия зеркала (Д4); перезапись
  pull'ом К0-b появится вместе с пресетом ПП в матрице СОД (§1.3.1 —
  планируемый). CLI `seed_project_sections.py`: `--preset auto|pp|pd|rd`.
- ✅ **Терпимое чтение (Д2):** `stage_from_db()` — единственная точка чтения
  стадии из БД (`release_stages`, `projects`); неизвестное значение даёт
  `UnknownStageError` с фактическим значением и объектом, API отдаёт **409**
  (`{"detail": ...}`, регистрация в `main.py`), а не `500` из валидатора схемы
  ответа. Подмены неизвестной стадии на `PD` нет. До правки
  `StageType(model.stage)` в `release_stage_repo.py` ронял чтение списка
  этапов, а `project_repo.py` отдавал в домен сырую строку (тот же дефект на
  сериализации).
- ✅ **Legacy `P` от СОД (§1.3 п. 4):** `normalize_incoming_stage()` —
  нормализация на границе чтения: `P` → `PD`, канонические `PP`/`PD`/`RD`
  как есть, всё прочее (`EP`, мусор) — отказ. Применено к обоим входящим полям
  стадии: К0-a `project_stage` и К0-b `stage` (`_parse_stage` в
  `spine_pull_validation.py`) → `422` (`rejected`, `diagnostics` с причиной
  `unknown_stage`) и ноль записи. В БД `P` не пишется, в СОД `P` не
  отправляется: К2 передаёт `stage.stage.value`, а он теперь только `PP/PD/RD`.
  **Применение стадии к проекту (`project_stage` не пишется в ГИП — известный
  дефект §5 п. 4 передачи) не реализовывалось: следующий шаг, вне пакета.**
- ✅ **Тесты:** новый `test_stages_pp_pd_rd.py` (16 функций, 22 кейса):
  `EP` отвергается (`StageType`, входящий конверт, БД), `P` от СОД = `PD`,
  неизвестная стадия из БД — доменный отказ + роут 409 (не 500), `PP`-этап
  читается штатно; пресеты — в `test_project_section_seed.py` (ПП ровно 5,
  ПД 19, РД 11, код `EP` → ПД как «неизвестная стадия»). Тестов не удалялось,
  `skip` не добавлялось. Реестр долга `test_auth_test_utils_debt.py` пополнен
  модулем (20 → 21, 172 → 188). Полный прогон: **1516 passed**, 0 failed,
  6 ERROR — sandbox-baseline `test_storage_adapters.py`
  (`PermissionError` на `backend/uploads/_pytest_tmp`). `ruff check backend/` —
  **23** (baseline 23, новых 0; по изменённым файлам — 0).
- ✅ **Доки в том же шаге:** `TASKS.md`, `CONTEXT.md`, `DATABASE.md` (перечень
  `StageType`, `projects.stage`, `release_stages.stage`, пресет по стадии),
  `API.md` (`stage` в `POST /api/projects`, 409 чтения этапов, К0-a/К0-b).

### 12.12.2026 — дефекты живого прогона К0 со стороны ГИП: устойчивый `object_type`, журнал на каждый исход, 404 отдельным классом, HTTP-триггеры К0

Ветка `feat/spine-mirror` (HEAD `0db9609`). Живой прогон с СОД показал пять
дефектов стороны ГИПа; правки — по каждому, чужой код и матрица прав не
менялись, фронтенд не тронут.

- ✅ **1. `object_type` больше не роняет снимок (BLOCKER смежной стороны).**
  СОД при незаполненном типе объекта присылал пустую строку, и
  `parse_k0_sections` отклонял **весь** пакет (`spine_pull_validation.py:393`).
  Разбор принимает три формы «не задано»: поля нет, `null`, пустая строка
  (`_optional_enum`); разделы применяются, `K0SectionsPullResult.object_type`
  остаётся `None`, поле проекта не перезаписывается (и не стирается), пресет
  по такому проекту недоступен, а замечание (пустая строка — дефект СОД)
  пишется в `diagnostics`, `logger.warning` и графу `error` строки `from_sod`.
  Неизвестное **непустое** значение (`bridge`) — по-прежнему отказ снимка.
- ✅ **2. Журнал на каждый исход.** Отказы (схема/разбор/чужой проект) не
  писали строку `from_sod`: по журналу было 7 отправок против 6 применений.
  `_mirror_rejected`/`_preset_rejected` (`spine_sync_service.py`) теперь
  пишут строку применения с причиной и `http_status` для отказа, ошибки и
  успеха; успех с замечанием разбора пишет замечание в `error`.
- ✅ **3. 404 — отдельный класс и исход.** `SpineNotFoundError`
  (`spine_port.py`), маппинг `404` в `SpineCallService._raise_for_status`;
  `pull_sections`/`pull_presets` обёрнуты в `try/except`, 404 → `not_found`,
  недоступность → `unavailable`, 401/403/400/409 → `rejected` с причиной.
- ✅ **4. Осмысленный текст ошибки HTTP.** `SpineClient._http_error` даёт
  `HTTP <код> <reason_phrase> <URL>: <краткая причина>` (поле конверта §2.2
  `error`/`detail`/`message`, затем тело, затем `reason_phrase`, затем «пустой
  ответ»), длина причины ≤ 200 символов, токен маскируется. Было
  `SpineUnavailableError("HTTP 503: ")` — причина потеряна.
- ✅ **5. HTTP-триггеры К0.** `POST /api/spine/pull/k0-sections`
  (body `project_code`; ГИП/`ADMIN` + членство в проекте — код проекта
  приходит телом, гвард изоляции его не видит) и `POST /api/spine/pull/k0-presets`
  (body `stage` + `object_type`; ГИП/`ADMIN`: пресет — глобальный образец
  СОД, не данные проекта). Отказы отдаются `JSONResponse` (без `raise`), иначе
  `get_db_session` откатил бы строку журнала: `404 not_found`, `422 rejected`,
  `503 unavailable` (фиксированный текст, причина — в журнале).
- ✅ **Миграции:** не нужны — схема не менялась (`projects.object_type` уже
  nullable, новые исходы живут в существующих графах `spine_call_log`);
  `alembic current` = head.
- ✅ **Тесты:** +31 кейс — 10 в `test_spine_mirror.py`, 4 в
  `test_spine_client.py`, 15 в новом `test_spine_k0_routes.py`, 2
  параметризованных кейса матрицы ролей. Инвентарь
  `test_route_access_guards.py` пополнен двумя маршрутами К0 (19 → 21), реестр
  `test_auth_test_utils_debt.py` — модулем К0-роутов (19 → 20 модулей,
  157 → 172 функции; изоляцию эти тесты не измеряют, как и учтённые
  `test_spine_pull_routes.py`). Полный прогон: **1482 passed**, 6 failed,
  6 ERROR — предсуществующее окружение: 18 накопленных строк `spine_call_log`
  от живого прогона (тесты `spine_client`/`spine_models`/`spine_artifacts`
  считают строки журнала глобально) и sandbox `test_storage_adapters.py`
  (baseline). ruff по изменённым файлам — 0.

### 11.12.2026 — контракт спайна ред. 2.1, шаги Г4/Г5: `object_type` в зеркале проекта, pull К0-a/К0-b

Ветка `feat/spine-mirror` (от `main` = `35eac1f`). Первые шаги стороны ГИП по
`SPINE_CONTRACT_REV2.md` ред. 2.1 (правка П1: состав разделов — источник истины
СОД, ГИП — **зеркало**). Пакет — ровно два шага контракта (§8): **Г4** (тип
объекта) и **Г5** (pull К0-a/К0-b), потому что остальные шаги без них не имеют
источника данных: Г1 (пресеты из СОД) требует К0-b, Г3 (миграция кодов) —
следствие Г1, а Г4/Г5 — вход.

- ✅ **Г4 — `projects.object_type`** (миграция `f0a1b2c3d4e5`, enum
  `object_type`: `residential`/`public`/`industrial`/`linear`, nullable).
  Пресет СОД адресуется парой «стадия + тип объекта» (§3.3), без типа объекта
  ГИП не может ни выбрать пресет из 8 комбинаций, ни объяснить различие
  наборов. Значение — **зеркало** значения СОД, пишет его только pull К0-a;
  `NULL` = «СОД тип ещё не сообщал». Стадия при этом **не** перезаписывается:
  у СОД шкала `P`/`RD`, у ГИП `EP`/`PP`/`PD`/`RD` — это поток 4A/К1, не К0.
- ✅ **Г5 — `pull_sections` (К0-a) и `pull_presets` (К0-b)** в
  `SpineSyncService` поверх `SpinePort` (миграции `f1b2c3d4e5f6` — значение
  `K0` в enum `spine_contract`, `f2c3d4e5f6a7` — `project_sections.mirror_state`).
  Применение снимка по §3.4: раздел из снимка перезаписывается
  (`name`/`order`, локальная правка не выживает), исчезнувший код **не
  удаляется** — `mirror_state='archived'`, а если на код ссылаются факты ГИП —
  `orphan_referenced` + диагностика «нужна миграция» (молча архивировать
  используемый код запрещено). Отклонённый конверт не меняет зеркало ни на
  строку; снимок, равный зеркалу, второй раз не применяется (`duplicate`).
  Разбор — чистые функции `parse_k0_sections`/`parse_k0_preset`
  (`spine_pull_validation.py`), домен без I/O.
- ✅ **Пресеты не тронуты:** К0-b — образец, не правда проекта (§3.3), поэтому
  снимок пресета **не** пишется в `project_sections` и локальный
  `section_presets.py` в этом пакете остаётся как есть. Замена локального
  пресета на данные СОД — шаг **Г1**, следующий.
- ✅ **Тесты:** +17 в `backend/tests/test_spine_mirror.py` (создание зеркала и
  `object_type`, перезапись локальной правки, `archived`, `orphan_referenced`,
  атомарность на неизвестной схеме/дублях кодов/чужом проекте, `duplicate`,
  возврат кода из архива, отсутствие записи от К0-b, `note` пресета,
  отказ чужой пары, `skipped` без репозитория). Полный прогон: **1457 passed,
  6 ERROR** (`test_storage_adapters.py` — sandbox без записи в
  `backend/uploads/`, baseline), ruff по изменённым файлам — 0.
  Цикл миграций `upgrade → downgrade → upgrade` проверен на живой БД
  (`gip_assistant`), `alembic check` — «No new upgrade operations detected».

### 11.12.2026 — шаг R2.5: управление составом проекта, смена владельца по HTTP, безопасный `--assign-legacy-projects`

Ветка `refactor/membership-isolation` (от `0491c59`). Закрыт блокер приёмки
аудита `_analysis/audit_gip_membership_isolation.md`: **F-1 (High)** —
членство нечем выдать, **F-2 (Medium)** — контракт 403 в документации,
**F-3 (Medium)** — нет теста с живым гвардом на `stage_id`/`decision_id`,
**F-4 (Medium)** — `--assign-legacy-projects` отдавал все проекты одному.

- ✅ **API состава проекта** (`routes/project_members.py`, новый роутер под
  `AUTH_GUARDED` + `ROLE_GUARD`): `GET/POST /api/projects/{project_id}/members`,
  `PATCH/DELETE /api/projects/{project_id}/members/{member_id}`. Добавление —
  по email **существующего** пользователя (учётки создаёт `POST /api/users`,
  R2.7), без дубля (`upsert` по паре «проект + пользователь»). Доменные
  правила — в `ProjectMemberService` (`add_member`/`change_role`/
  `remove_member`/`list_members`): владелец обязан оставаться `gip`, второй
  `gip` и снятие `gip` — 409, членство чужого проекта — 404.
- ✅ **`change_owner` доступен по HTTP:** `PATCH /api/projects/{project_id}/owner`
  (`{"new_owner_id": uuid}`) — существующий `ProjectService.change_owner` с
  его доменной проверкой актора, без дубля правила в роуте.
- ✅ **Матрица прав:** операция `MEMBERS` (`domain/value_objects/permissions.py`)
  — `ADMIN`, `GIP`, `ORG_HEAD` своей организации; `GROUP_LEAD`/`OBSERVER` —
  нет (выдача ролей в проекте — повышение, как и передача владения).
  Область «свой проект/своя организация» доводится доменом
  (`_ensure_can_manage`), а не матрицей.
- ✅ **`bootstrap_admin --assign-legacy-projects` безопасен (F-4):** без
  явного `--limit N` (1..100) команда **не выполняется** (argparse — код 2,
  функция — `ValueError`), назначается не больше `N` проектов, а остаток
  безвладельных проектов возвращается в `BootstrapResult.remaining_projects`
  и печатается. Выбор «граница пачки + отчёт» против «пара `--project`/`--email`»
  обоснован в докстринге скрипта: пара не даёт видеть суммарный эффект
  («один человек — все проекты»), а `--limit` требует назвать объём и всегда
  показывает остаток. Штатный путь раздачи — маршруты состава.
- ✅ **`docs/context/API.md`:** контракт отказа изоляции исправлен на
  фактический — `404 {"detail": "Объект не найден"}` вместо `403 «Нет доступа
  к проекту»` (§1.1); добавлен §2.1 (5 эндпоинтов состава и владельца).
- ✅ **Тесты:** новый `test_project_members_routes.py` (15 кейсов, живой гвард:
  добавление → участник видит проект; снятие → 404; `GIP` чужого проекта и
  `OBSERVER` → 403; инварианты 409; смена владельца по HTTP); живой гвард на
  `stage_id` (`/release-stages/{stage_id}/sync`) и `decision_id`
  (`/management-decisions/{decision_id}/approve`) в `test_membership_isolation.py`
  (F-3); 6 кейсов `--assign-legacy-projects` в `test_bootstrap_admin.py`
  (включая 3 параметризованных на границу пачки);
  обновлены `test_permission_gate.py` (счётчики 24/21), `test_route_access_guards.py`
  (`member_id` — адресуется вместе с `project_id`), `test_role_access_matrix.py`.

**⚠️ BREAKING CHANGE (F-2, объявляется здесь).** Отказ изоляции проекта
больше не `403 {"detail": "Нет доступа к проекту"}`, а **`404 {"detail":
"Объект не найден"}`** — тот же ответ, что и на несуществующий объект
(`fail-closed`, правило П-3; сделано коммитом `0491c59`, документация
отставала). Внешним потребителям API, различавшим «403 — нет прав» и «404 —
не найдено», нужно перейти на единый 404. Фронтенд не затронут (403 в
`client.ts` не редиректит), но пользователь увидит «не найдено» вместо «нет
доступа».

### 11.12.2026 — шаг R2.x: вытеснение легаси-флага `users.is_admin` и расхождений ролей

Ветка `refactor/drop-is-admin` (от `main` = `8924a8c`). Флаг остался полем
модели/БД и полем ответа `AuthUserRead`, но **ни одна проверка прав его не
читает**: привилегия администратора — роль `ADMIN`.

- ✅ **`access.py`:** `_project` переведён на доменную политику
  `project_access.ensure_access` (дубль I4 устранён, а не удалён — политика
  подключена к живому гварду); `require_admin_on_write` и `enforce_ownership`
  читают роль (`User.is_administrator`); `effective_role` больше не
  приравнивает флаг к `ADMIN`; добавлены `require_operation` (гейт по матрице
  в обработчике) и `require_gip_or_admin`.
- ✅ **Журнал без проекта (`GET /api/agents/rfi/log`):** ветка `not user.is_admin`
  заменена правом `READ_GLOBAL_JOURNALS` — `GIP` и `ADMIN` читают (200),
  `OBSERVER` — 403, без токена — 401 (`AUTH_GUARDED` не менялся). Право,
  которое матрица объявляла, наконец потребляется (аудит R3.1, F5).
- ✅ **`spine.py`/`release_stages.py`:** `_require_gip` заменён на
  `require_gip_or_admin` — `ADMIN` проходит 9 мутаций (sync/approve/send/PATCH/
  flush/pull K3–K5, rfi-links), `GIP` — по прежним правилам,
  `GROUP_LEAD`/`ORG_HEAD`/`OBSERVER` — 403. Журналы/health спайна
  (`_require_gip_or_admin`) читают `READ_GLOBAL_JOURNALS`; доступ к этапу —
  та же политика `ensure_access`. Дубль проверки в
  `management_decision_service._require_gip` тоже допускает `ADMIN`.
- ✅ **`projects.py:89`:** «вижу все проекты» — по роли `ADMIN`.
  **`project_service._is_admin`** — только роль.
- ✅ **Шим `bootstrap_admin` снят:** скрипт выставляет только роль; докстринг и
  лог обновлены. `--role GIP` по-прежнему не даёт админских прав.
- ✅ **API-контракт:** `AuthUserRead.is_admin` продолжает возвращаться, но
  вычисляется из роли (`model_validator`); снятие поля — отдельный шаг с
  фронтом. Фронтенд не тронут.
- ✅ **Тесты:** новый `test_admin_role_eviction.py` (29 кейсов) + кейс
  `test_admin_passes_all_spine_mutations`; обновлены
  `test_bootstrap_admin{,_end_to_end}.py`, `test_permission_gate.py`,
  `test_project_members.py` (флаг больше не даёт прав),
  `test_auth_coverage.py`, `test_ownership_routes.py`, `test_rfis_isolation.py`,
  `auth_test_utils.TEST_USER` (`role=ADMIN`, `is_admin=False` — возврат чтения
  флага роняет роут-тесты). Реестр `test_auth_test_utils_debt.py`: 156 → 157
  (следствие нового кейса, не долга).
- ✅ **Мутационная проверка:** возврат чтения флага в `_project` → падают
  `test_project_guard_*`, `test_admin_from_bootstrap_sees_foreign_project`,
  `test_admin_sees_foreign_project`; в `require_admin_on_write` →
  `test_admin_on_write_*`, `test_admin_from_bootstrap_passes_require_admin_on_write`;
  `effective_role` → `test_agent_journal_denies_flag_without_journal_right`,
  `test_effective_role_ignores_flag`,
  `test_admin_privilege_comes_from_role_not_flag`; «только ГИП» в
  `require_gip_or_admin` → `test_spine_mutations_allow_admin_and_gip[ADMIN]`,
  `test_admin_passes_all_spine_mutations`.
- ✅ **Полный прогон:** **1392 passed, 0 xfailed**, 6 ERROR в
  `test_storage_adapters.py` (песочница, baseline 1362+0). `ruff check
  --no-cache` по изменённым файлам — чисто.
- ⏭ Не вытеснено: колонка `users.is_admin` (модель/миграция/поле ответа) и
  гейт админки во фронте — снимаются вместе с фронтом отдельным шагом;
  изоляция по-прежнему по `owner_user_id` (переезд на членство — R2.3).

### 11.12.2026 — шаг R3.1, итерация 3: правка MAJOR F1 аудита (роль из БД — строка) и двух MINOR

Правки по отчёту аудита слоя авторизации (ветка `feat/authz-enforcement`,
`be60f9d..eeed329`): BLOCKER'ов нет, MAJOR один — отказ по роли в проде отдавал
500 вместо 403.

- ✅ **F1 (MAJOR):** `users.role` — `Mapped[str]`/`String(20)`, домен ждёт
  `UserRole`; мэппер репозитория отдавал роль «как есть». Итог:
  `PermissionDeniedError` падал на `role.value` → `AttributeError` → 500 на
  всех 60 отказах `ROLE_GUARD` (обхода прав нет, но контракт 403 нарушен).
  Нормализация добавлена на границе адаптера
  (`user_repo._to_domain` — единственная точка чтения пользователя):
  строка → `UserRole(...)`; неизвестное значение (CHECK в БД его не пускает)
  → `OBSERVER` + `warning`: наименьшие права, чтобы порча строки не давала 500
  и не повышала права. `PermissionService` нормализует роль сам, а текст
  отказа строится через `getattr(role, "value", role)` — строка/`None` дают
  403, мусор отвергается (fail-closed).
- ✅ **Регресс:** `test_permission_gate.py` — строка `users` → реальный
  `SqlAlchemyUserRepository.get_by_id` → `require_permission(POST)` = 403.
  На коде до правки падает
  `AttributeError: 'str' object has no attribute 'value'` (проверено прогоном и
  пробой на живой БД: до — `AttributeError`, после — `403`; строка пробы
  откачена).
- ✅ **MINOR F6:** предпросмотр `POST …/import-excel` — чистое чтение (разбор
  xlsx без записи), поэтому операция объявлена `READ`
  (`access.explicit_operation` читает её из эндпоинта), а `import-confirm`
  остаётся `CREATE`. Матрица меряет кейс как чтение
  (`READ_ONLY_POST_CASES`): 64 чтения / 71 мутация.
- ✅ **MINOR F7:** комментарий в `test_rfis_isolation.py` приведён к
  фактическому порядку зависимостей (`AUTH_GUARDED` → изоляция →
  `ROLE_GUARD`).
- ⏭ R2.x (не трогались): `_require_gip` в spine/release_stages, вытеснение
  `users.is_admin`, `enforce_ownership`, `domain/services/project_access.py`.

### 10.12.2026 — шаг R3.1, итерация 2: ролевой гейт на запись — остальные 30 кейсов, долг закрыт

Вторая итерация того же шага: механизм (матрица, сервис, `ROLE_GUARD`) введён
итерацией 1 и не менялся — расширен только охват роутеров. Цель — снять
остаток долга записи `OBSERVER` (31 кейс, 13 роутеров) и не потерять чтение.

- ✅ **Гейт объявлен ещё у 10 роутеров:** goals, entity-types/entities (6),
  results (3+1), rfis (5), actions/cross-tasks (4), projects (1), import (2),
  agents (1), matrix (1), tasks (1). Итого **20 из 23** роутеров под
  `AUTH_GUARDED` объявляют `dependencies=[*AUTH_GUARDED, *ROLE_GUARD]`.
- ✅ **Долг закрыт целиком:** `OBSERVER_MUTATION_DEBT` 31 → **0**,
  `BASELINE_MUTATION_DEBT = 0`, 31 маркер `xfail(strict=True)` снят.
  Инвариант сохранён и усилен: любая новая мутация, которую наблюдатель
  пройдёт, — `failure` (`test_no_new_mutation_debt`), а не xfail.
- ✅ **31-й кейс оказался дефектом измерения, а не доступа:**
  `POST /api/backlog-items/{item_id}/rfi-links` всегда имел `_require_gip` в
  обработчике (`routes/release_stages.py`), но пустое тело давало `422` от
  Pydantic раньше обработчика. Добавлено валидное тело в `BODY_SAMPLES`;
  роутер `release_stages` **не менялся** (его переезд на матрицу — R2.x).
- ✅ **Специфика доменов проверена отдельно:** `rfis` — изоляция по `rfi_id`
  не сломана (5 кейсов записи — 403 от роли, `GET` — 200; `test_rfis_isolation`
  зелёный, в нём роль актора явно `GIP`, иначе 403 от роли маскировал бы
  изоляцию); `agents` — `POST /rfi/run` закрыт (`CREATE`), `GET /overdue` и
  `GET /log` читаются как раньше, журнал без `project_id` по-прежнему
  admin-only через `enforce_ownership` (долг R2.x, не регресс); `projects` —
  `POST /projects` наблюдателю закрыт, список проектов по-прежнему фильтруется
  по владельцу (`projects.py:85` не тронут); `import` (Excel) — мутация
  `import-confirm` требует `CREATE`, а предпросмотр `import-excel` объявлен
  чтением (`READ`): он только разбирает xlsx (аудит R3.1, F6); `matrix` —
  генерация матрицы закрыта.
- ✅ **Чтение не сломано:** 64 читающих кейса замерены и зелёные — `GET`
  наблюдателю разрешён везде, кроме `READ_DENIED_BY_DESIGN`
  (`/spine/call-log`, `/spine/health`), плюс POST-чтение `import-excel`
  (`READ_ONLY_POST_CASES`); 71 мутирующий кейс — все 403.
- ✅ **Правки фикстур (не ослабление):** `test_agents_routes.py` — актор
  `GIP` (запуск агента — мутация); `test_rfis_isolation.py` — актор `GIP`
  (предмет теста — изоляция, а не роль). Каждая правка несёт комментарий.
- ✅ **Мутационная проверка (2 домена):** снятие `*ROLE_GUARD` у `rfis_router`
  и `results_router` роняет ровно 8 кейсов —
  `DELETE /api/rfis/{rfi_id}`, `PATCH /api/rfis/{rfi_id}`,
  `POST /api/projects/{project_id}/rfis`,
  `POST /api/projects/{project_id}/rfis/from-proposal`,
  `POST /api/rfis/{rfi_id}/escalate`, `DELETE /api/results/{result_id}`,
  `PATCH /api/results/{result_id}`, `POST /api/projects/{project_id}/results` —
  плюс два инварианта реестра; остальные 130 кейсов зелёные. Гейты возвращены.
- ✅ **Метрики:** 1315 passed + 31 xfailed → **1356 passed + 0 xfailed**
  (+31 снятый xfail, +10 параметров регресс-теста доменов; 6 ERROR в
  `test_storage_adapters.py` — песочница, baseline). `ruff check --no-cache`
  по изменённым файлам — 0 новых. Миграций нет: схема и данные не менялись.
- ✅ **Документы:** `docs/context/API.md` §1.1 (охват и практические следствия
  для клиента), `docs/context/ARCHITECTURE.md` §2.4 (счётчики 23/20/3,
  граница R2.x), этот журнал.

### 10.12.2026 — шаг R3.1: матрица прав «роль × операция» на запись (инфраструктура + 3 домена)

Самый рискованный шаг пакета «модель ролей»: до него `User.role` на границе
API не проверялся нигде, кроме трёх точечных гейтов, и 61 из 72 мутирующих
кейсов проходили авторизацию под `OBSERVER`. Изоляция при этом не менялась —
матрица стоит **поверх** `enforce_ownership`.

- ✅ **Матрица — данные в домене:** `backend/src/domain/value_objects/permissions.py`
  (`Operation`, `OPERATION_BY_METHOD`, `ROLE_OPERATIONS`). `ADMIN` — полный
  доступ; `GIP`/`GROUP_LEAD`/`ORG_HEAD` — все проектные операции +
  `READ_GLOBAL_JOURNALS` у ГИП; `OBSERVER` — только `READ`. Справочники и
  настройки LLM (`MANAGE_DICTIONARIES`, `MANAGE_LLM_SETTINGS`) — только `ADMIN`.
- ✅ **Сервис проверки:** `backend/src/domain/services/permission_service.py`
  (`PermissionService.can/require`, `PermissionDeniedError`) — домен не знает
  про HTTP, отказ переводит адаптер.
- ✅ **Гейт уровня роутера:** `adapters/api/access.py` — `ROLE_GUARD`
  (`Depends(require_permission)`), операция берётся из HTTP-метода
  (`Operation`), роль — из `CurrentUserDep`, флаг `is_admin` приравнивается к
  роли `ADMIN` (`effective_role`, перевод флага — R2.x). Неизвестный метод →
  403 (fail-closed). Роутер объявляет `dependencies=[*AUTH_GUARDED, *ROLE_GUARD]`.
- ✅ **Закрыто 3 домена / 10 роутеров / 30 кейсов:** documents, document-versions,
  document-links, revisions (11+1), decisions, norms, decision-norms,
  decision-links (9+2), premises, project-standards (7).
- ✅ **Долг уменьшен осознанно:** из `OBSERVER_MUTATION_DEBT` убраны 30 кейсов,
  `BASELINE_MUTATION_DEBT` 61 → 31, сняты соответствующие `xfail(strict=True)`
  маркеры (`test_role_access_matrix.py`). Остаток — 31 кейс в 13 роутерах.
- ✅ **Новый сторожевой тест `backend/tests/test_permission_gate.py` (38 тестов):**
  инварианты матрицы (полный доступ ADMIN, наблюдатель только читает,
  глобальные операции не достаются проектным ролям), fail-closed на
  неизвестный метод, и главное — **каждый роутер под `AUTH_GUARDED` обязан
  объявить `ROLE_GUARD` или быть в реестре `ROUTERS_WITHOUT_ROLE_GUARD` с
  причиной**; счётчики (23 под гвардом / 10 с гейтом / 13 в долге)
  зафиксированы, поэтому новый роутер без решения о гейте роняет прогон.
- ✅ **Не сломано:** `ADMIN` (в т.ч. флаг) — полный доступ, `GIP`/`GROUP_LEAD` —
  запись в своих проектах, `OBSERVER` — чтение (72 читающих кейса матрицы
  зелёные); `enforce_ownership` и `_project` по существу не менялись.
  Единственная правка существующего теста: `test_goals_routes.py` e2e-фикстура
  создаёт актора с ролью `GIP` (тест про `premise_ids`, не про права).
- ✅ **Метрики:** 1246 passed + 61 xfailed → **1315 passed + 31 xfailed**
  (+30 снятых xfail, +38 новых тестов, +1 адаптация фикстуры; 6 ERROR в
  `test_storage_adapters.py` — песочница без записи, baseline). Мутационная
  проверка: с отключённым `ROLE_GUARD` у `documents_router` падают 3 кейса
  документов (и регресс-тест домена), остальные остаются зелёными.
- ✅ **Без миграции:** данные и схема не менялись (alembic не запускался).
- ✅ **Документы:** `docs/context/API.md` §1.1 (контракт 403 по роли),
  `docs/context/ARCHITECTURE.md` §2/§6 (слой прав), этот журнал.

### 10.12.2026 — сторожевые тесты прав перед R3.1: матрица ролей, инвентаризация владения, реестр долга

Подготовка к R3.1 (изоляция переедет с `projects.owner_user_id` на членство
в проекте): после переезда любая непокрытая проверка доступа снова становится
дырой. Задача шага — увидеть эти места **до** переписывания.
`adapters/api/access.py` и любые проверки прав **не менялись**: только тесты.

- ✅ **`backend/tests/test_role_access_matrix.py` (новый).** Инвариант «под
  `AUTH_GUARDED` наблюдатель читает, но не мутирует»: 72 мутирующих и 63
  читающих кейса. `enforce_ownership` не подменяется (подменяются только
  `get_current_user` → `OBSERVER`, репозитории и сервисы), наблюдатель —
  владелец проекта в фейках, поэтому 403 может прийти только от ролевого
  гейта. Чтение: запрещено лишь в 2 глобальных журналах спайна (по замыслу,
  `_require_gip_or_admin`). **Запись: отказ только в 11 кейсах из 72** —
  `require_admin_on_write` (справочник ГОСТ, 3) и `_require_gip`
  (spine/release_stages, 8). В API **нет ролевой матрицы на запись**:
  `User.role` не проверяется ни `AUTH_GUARDED`, ни middleware.
- ✅ **Долг виден, но не маскирует новые регрессии.** 61 кейс — в реестре
  `OBSERVER_MUTATION_DEBT` и помечен `xfail(strict=True)` поимённо (в
  `reason` метод, путь и задача R3.1). Рост долга падает как failure
  (`test_no_new_mutation_debt`), починка — как `XPASS(strict)`
  (`test_mutation_debt_registry_is_actual`), то есть маркер нельзя снять
  молча. Проверено негативным контролем: ролевой отказ на один маршрут →
  прогон красный.
- ✅ **`backend/tests/test_route_access_guards.py` (расширен).** Второй
  инвариант: маршрут под гвардом обязан либо иметь path-параметр владения из
  `OWNERSHIP_PATH_PARAMS`, либо быть в `NO_OWNERSHIP_PARAM_ROUTES` с видом и
  причиной (query-параметр / справочник / сам-к-себе / тело-запроса /
  инфраструктура). Инвентаризация — **19 маршрутов**; 4 из них помечены
  «требует решения (R3.1)»: `GET /api/projects` (выборка по владельцу должна
  стать выборкой по членству) и `POST /api/spine/pull/k3|k4|k5` (владение
  проверяется по телу запроса, гварду не видно). Плюс тесты на актуальность
  allowlist (нет мёртвых пунктов и пунктов без причины) и фиксированный
  размер инвентаризации.
- ✅ **`backend/tests/test_auth_test_utils_debt.py` (новый).** Долг
  `auth_test_utils` (гвард глушится no-op'ом) стал метрикой: **19 модулей /
  156 тест-функций**, baseline закреплён реестром `GUARD_STUB_MODULES`. Новый
  модуль-заглушка или рост числа тестов под заглушкой → падение; уменьшение
  требует осознанного обновления реестра. Скан по AST — тестовые модули не
  импортируются.

### 10.12.2026 — закрытие находок приёмочных аудитов пакета «модель ролей» (F-1, F-2, P-1…P-6)

Источники: `_analysis/audit_gip_roles_security.md` (F-1…F-10) и
`_analysis/audit_gip_roles_package.md` (P-1…P-6). Без этих правок старт R3.1
блокирован: гвард `access.py` в R3.1 станет membership-based, и всё, что держалось
на «owner-only», станет доступно участникам. `access.py` в этой правке **не
менялся** (изоляция переписывается в R3.1).

**Приоритет 1 — безопасность:**

- ✅ **F-1 (HIGH):** `ProjectService.change_owner(project_id, new_owner_id, *,
  actor)` — актор обязателен, право проверяется доменом
  (`_ensure_can_change_owner`): `ADMIN` (роль/флаг), текущий владелец, участник
  с ролью `gip`; для безвладельного проекта — глобальные `GIP`/`ORG_HEAD`.
  `GROUP_LEAD`/`OBSERVER` не проходят (смена владельца выдаёт `gip` = повышение);
  `new_owner_id=None` **запрещён** (`ProjectOwnerRequiredError`); цель
  проверяется до записи (нет пользователя → `ProjectOwnerNotFoundError` 404,
  деактивирован → `ProjectOwnerInactiveError` 409). Сервис получил порт
  `UserRepository` (`dependencies.get_project_service`, `bootstrap_admin`).
  Тесты: наблюдатель/`group_lead` не могут, `ADMIN`/флаг/владелец/`gip` могут,
  безвладельный проект назначает `GIP`, но не наблюдатель, `None`/чужая цель
  отклоняются.
- ✅ **F-2 (HIGH):** `ProjectMemberService` принимает `project_id` в каждом
  методе и грузит членство парой (`ProjectMemberRepository.get_by_id_and_project`,
  новый метод порта); несовпадение проекта → `ProjectMemberNotFoundError`
  (404, не 403 — существование чужого не раскрываем). `unlink` и
  `list_member_ids` стали project-scoped в SQL. Тесты — на каждый мутирующий
  метод (assign/replace/revoke) плюс чтения и `unlink`.

**Приоритет 2 — качество:**

- ✅ **P-1 (MAJOR):** откат сида `d0e1f2a3b4c5` больше не удаляет по предикату:
  `upgrade` ведёт журнал реально вставленных строк (`alembic_seed_sections`),
  `downgrade` удаляет только их (плюс считает и логирует потерю дисциплин
  участников до удаления). Нет журнала → не удаляется ничего (предупреждение в
  логе). Журнал исключён из autogenerate (`alembic/env.py::include_object`).
- ✅ **P-2 (MAJOR):** `DATABASE.md` / `ARCHITECTURE.md` / докстринги: «окна
  TOCTOU больше нет» → честно «закрыто для **закоммиченных** фактов; факт,
  закоммиченный после начала инструкции, `NOT EXISTS` не видит; жёсткая гарантия
  — FK R1.6 или блокировки».
- ✅ **P-3 (MAJOR):** `project_sections.code` → `VARCHAR(50)` (ревизия
  `e1f2a3b4c5d6`), `SECTION_CODE_MAX_LENGTH` → 50, код факта в сиде
  нормализуется `btrim` (код `' АР '` больше не создаёт недостижимый раздел).
  Откат возвращает 20 и **отказывает**, если в данных есть код длиннее 20.
- ✅ **P-4 (MAJOR):** `backend/tests/test_section_reference_sources.py` — по тесту
  на каждый из пяти источников ссылок (вставка факта → `delete_if_unreferenced`
  и `rename_code_if_unreferenced` отказывают, `list_fact_codes` возвращает код,
  сервис даёт 409, сид создаёт раздел вне пресета) + инвентарный тест
  (`REFERENCE_SOURCES` присутствует во всех трёх SQL) + тесты на `btrim` и на
  «код пресета не дублируется».
- ✅ **P-5 (MAJOR):** `test_create_project_rolls_back_when_membership_write_fails`
  — репозиторий членства бросает `RuntimeError`, проект в БД не появляется.
  Мутация «проглотить ошибку членства» роняет именно этот тест.
- ✅ **P-6 (MAJOR, частично):** `test_revoked_token_repo.py` убирает за собой
  (фикстура с `finally`: `revoked_tokens` + `users`), исторический мусор
  `revoked-…@example.com` из dev-БД удалён (было 16 пользователей / 15 строк и
  15 токенов → 1 пользователь, 0 строк). Остальные негерметичные тесты
  (`test_project_members.py`, `test_project_sections.py`,
  `test_bootstrap_admin_end_to_end.py`) — очередь M4: перевод на общую
  fixture-транзакцию, зафиксировано в §4.

Миграции: `d0e1f2a3b4c5` (правка отката), `e1f2a3b4c5d6` (длина кода). Проверено
`current → upgrade head → alembic check (пусто) → downgrade -1 → upgrade head`,
плюс на одноразовой БД `test_gip_roles_audit`: журнальный откат удаляет 39
созданных миграцией разделов, ручной раздел остаётся, потеря дисциплины
логируется; без журнала не удаляется ничего.


### 10.12.2026 — гейт перед R3.1, TOCTOU: удаление/переименование раздела — атомарный DML

- ✅ **Закрыт MAJOR M-3 аудита R1.1–R1.3:** `ProjectSectionService.delete_section`
  и `update_section` считали ссылки отдельным `SELECT` (`count_references`), а
  потом писали — между проверкой и записью параллельная транзакция успевала
  вставить факт со строковым `section_code`, и правило П-5 (П-4) обходилось.
- ✅ **Выбран один запрос вместо блокировки:** `DELETE FROM project_sections ps
  WHERE ps.id = :id AND NOT EXISTS (…пять мест фактов…) RETURNING ps.id`
  (`ProjectSectionRepository.delete_if_unreferenced`) и симметричный
  `UPDATE … SET code = :code WHERE … NOT EXISTS (…) RETURNING id`
  (`rename_code_if_unreferenced`). Почему не `SELECT … FOR UPDATE`: писатель
  факта строку раздела не блокирует, поэтому блокировка окно не закрывает, а
  условие внутри DML закрывает его ровно в границах инструкции (один снимок
  READ COMMITTED) и не требует нового протокола блокировок между сервисами.
- ✅ **Сервис раздела:** проверка перед записью удалена; после отказа DML сервис
  различает «нет раздела» (404) и «есть ссылки» (409 с числом), а
  вырожденный случай «ссылки исчезли между попытками» ограничен
  `_DELETE_ATTEMPTS = 3` и заканчивается отказом — **используемый раздел не
  удаляется ни при каком чередовании** (лучше 409, чем висячий `section_code`).
- ✅ **Защита от обхода:** метод `delete(section_id)` удалён из порта и адаптера
  разделов (в рантайме и тестах не использовался) — удаление без условия
  обходило бы П-5; единственная точка удаления — `delete_if_unreferenced`.
- ✅ **`count_references` остался** только как источник числа для текста 409
  (docstring порта это фиксирует).
- ✅ **Тесты (+7, детерминированная гонка):** `test_project_sections.py` —
  `_StaleReferenceCheckRepo` отвечает «0 ссылок» (модель «факт вставлен после
  проверки»), и раздел всё равно не удаляется/не переименовывается; плюс
  проверки самого DML: используемый раздел — `False` и строка цела, свободный —
  `True` и строка удалена; отказ после исчерпания попыток («П-5»);
  переименование свободного раздела.
- ✅ **Остаточное окно — зафиксировано, не замазано:** до ревизии M4 (составные
  FK `(project_id, section_code)` в фактах, R1.6) запрет держится на DML-условии
  и **не видит** факт, вставленный параллельной **незакоммиченной**
  транзакцией; жёсткую гарантию даст FK. Записано в `DATABASE.md` §2.42 и
  `ARCHITECTURE.md` §7.8.
- ✅ **Полный прогон:** `pytest backend/tests -q -p no:cacheprovider` —
  **1127 passed**, 0 failed; 6 пре-существующих ERROR в
  `test_storage_adapters.py` (sandbox без записи в `backend/uploads/`, к гейтам
  отношения не имеют). Basline был 1110 passed → **+17 новых тестов** (9 в
  гейте П-1, 7 в гейте TOCTOU, 1 в `test_bootstrap_admin.py`).
- ✅ `ruff check --no-cache` по изменённым файлам — 0 замечаний.
- ✅ **Миграции нет:** схема БД не менялась; `alembic current` =
  `d0e1f2a3b4c5 (head)`, `alembic check` = «No new upgrade operations detected».
- ⚠️ `adapters/api/access.py` не менялся; составные FK M4 (R1.6) и
  `release_stages.section_codes` (JSONB) — по-прежнему вне пакета.
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).

### 10.12.2026 — гейт перед R3.1, П-1 «двойная запись владельца»: проект и членство `gip` вместе

- ✅ **Закрыт MAJOR M-1 аудита R1.1–R1.3** (`_analysis/audit_gip_roles_r1.md`):
  `POST /api/projects` писал только `owner_user_id`, строку
  `project_members(role_in_project='gip')` не создавал. Backfill M2 был разовым,
  поэтому после R3.1 (изоляция переезжает на членство, правило П-3 «нет
  членства — нет доступа») владелец нового проекта потерял бы доступ, а тест
  `test_backfill_invariant` падал бы от штатной работы, а не от дефекта.
- ✅ **Двойная запись реализована в домене, а не во вьюхе:** новый
  `domain/services/project_service.py` — `ProjectService.create_project(...)`
  (проект → членство владельца `gip`) и `ProjectService.change_owner(...)`.
  Оба запроса идут в одной транзакции сессии запроса (`commit` делает
  `get_db_session`), поэтому «членство не создалось» = «проект не создан».
- ✅ **Точка создания:** `routes/projects.py::create_project` больше не собирает
  сущность и не вызывает `repo.save` — вызывает сервис. DI:
  `get_project_service` + `ProjectServiceDep`
  (`adapters/api/dependencies.py`), экспорт `ProjectService` в
  `domain/services/__init__.py`.
- ✅ **Идемпотентность:** `ProjectMemberRepository.upsert` — `INSERT … ON
  CONFLICT (project_id, user_id) DO UPDATE` по бизнес-ключу членства (не по
  суррогатному `id`), поэтому повторная обработка, повторный бэкфилл и смена
  владельца на того же пользователя не создают дубль и не падают от
  `IntegrityError`. `updated_at` ставится в самом запросе (core-запрос не
  применяет `onupdate` модели).
- ✅ **Смена владельца (частичный `uq_project_members_one_gip` не ломается):**
  порядок «понизить прежнее `gip` до `observer` → записать `owner_user_id` →
  выдать `gip` новому владельцу»; `new_owner_id=None` снимает владельца.
  Выбран **понижение, а не удаление**: членство — факт участия в проекте, а
  после R3.1 удаление строки молча выкинуло бы человека из проекта (fail-closed);
  понижение сохраняет чтение и оставляет след. Ветка `group_lead`/`observer`
  прежнего владельца не трогается — она не следствие владения.
- ✅ **Второй путь записи владельца переведён на сервис:**
  `backend/scripts/bootstrap_admin.py --assign-legacy-projects` вызывает
  `ProjectService.change_owner`; без `member_repo` скрипт падает
  (`ValueError`, «П-1»), молча пропустить членство нельзя.
- ✅ **Инвариант вместо разового backfill:** любой проект с непустым
  `owner_user_id` обязан иметь членство **этого же** пользователя с
  `role_in_project='gip'` — проверка тестом
  `test_project_members.py::test_owner_membership_invariant_holds`. Штатное
  создание проекта инвариант больше не нарушает (`test_backfill_invariant`
  зелёный).
- ✅ **Существующие 25 проектов — миграция данных не нужна.** Выборка по живой
  БД 10.12.2026: проектов 25, с владельцем 0, членств 0, «владелец без
  `gip`-членства» 0. У легаси-проектов `owner_user_id IS NULL`, значит членства
  им не требуются (закреплено тестом
  `test_create_project_without_owner_creates_no_membership`). Схема БД не
  менялась: `alembic current` = `d0e1f2a3b4c5 (head)`, `alembic check` = «No new
  upgrade operations detected» — **ревизия не создавалась**.
- ✅ **Тесты (+9):** `test_project_members.py` (+8: двойная запись при создании,
  идемпотентность повторной обработки и `upsert`, проект без владельца,
  глобальный инвариант, смена владельца с понижением прежнего `gip`, снятие
  владельца, `ProjectNotFoundError`); `test_bootstrap_admin.py` (+1: отказ без
  `member_repo`) и его сценарий назначения дополнен проверкой записи членства;
  `test_projects_routes.py` (+1: роут создаёт владельца и членство `gip`);
  фикстура `test_bootstrap_admin_end_to_end.py` приведена к инварианту.
- ✅ `ruff check --no-cache` по изменённым файлам — 0 замечаний.
- ⚠️ `adapters/api/access.py` **не менялся** (изоляция переписывается в R3.1);
  проверки `is_admin` на роль не переводились (R2.x); фронтенд не тронут.
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).

### 10.12.2026 — пакет «модель ролей», R1.5: сид разделов пресетом по стадии, миграция `d0e1f2a3b4c5`

- ✅ **Стартовый набор разделов зависит от стадии проекта** (решение владельца):
  `section_presets.py` получил `RD_PRESET_11` (11 базовых марок РД — состав и
  порядок как `RD_SECTIONS` в СОД: АР, КР, КЖ, КМ, ОВ, ВК, ЭОМ, СПА, СС, АК, ТХ)
  и функцию `preset_for_stage(stage)`; стадии `EP`/`PP`/`PD` (и неизвестная)
  получают `DEFAULT_SECTION_PRESET` = `PD_PRESET_19`, `RD` — РД-пресет.
  Двух путей выбора нет: и создание проекта, и скрипт, и миграция идут через
  один и тот же пресет стадии (`--preset pd|rd` — явное принуждение).
- ✅ **Доменный сид** `domain/services/project_section_seed_service.py`:
  `ensure_project_sections(repo, project_id, preset, *, include_fact_codes=True,
  apply=True) -> SectionSeedResult` (счётчики `created/planned/existing/
  created_outside_preset/codes_created/applied`). Домен без I/O — всё через
  порт; новый метод порта `list_fact_codes(project_id)` (адаптер —
  `DISTINCT`-объединение шести мест: `backlog_items`, `tasks` ×2,
  `cross_tasks` ×2, `documents`, JSONB `release_stages.section_codes`).
- ✅ **Идемпотентность — выбранное поведение:** создаются только отсутствующие
  коды, существующие строки **не обновляются**, поэтому ручные правки `name` и
  `order` переживают повторный запуск (`0 created`); коды фактов вне пресета
  добавляются разделом `name = code` в конец состава. Покрыто тестами
  `test_rerun_creates_nothing`, `test_rerun_keeps_manual_rename_and_order`,
  `test_fact_codes_outside_preset_are_created`,
  `test_fact_codes_inside_preset_do_not_duplicate`, `test_dry_run_changes_nothing`.
- ✅ **Точка вызова при создании проекта:** `routes/projects.py::create_project`
  после `repo.save` вызывает `ensure_project_sections(section_repo, saved.id,
  preset_for_stage(saved.stage))` — новый проект сразу получает 19 (ПД) или
  11 (РД) разделов, потому что без разделов валидатор гранулярности не даст
  создать ни одной задачи.
- ✅ **CLI** `backend/scripts/seed_project_sections.py`: `--project <ID|CODE>`
  (можно повторять), `--all`, `--dry-run` (план без записи), `--preset
  auto|pd|rd`; вывод через `logging`. Смоук на живом контуре: РД-проект —
  `создано 11`, повторный запуск — `создано 0`.
- ✅ **Существующие 25 проектов наполнены миграцией** `d0e1f2a3b4c5`
  (`down_revision=c9d0e1f2a3b4`): пресет по стадии + фактические коды,
  `INSERT … ON CONFLICT (project_id, code) DO NOTHING`, счётчики в лог.
  Решение обосновано: оставить старые проекты без разделов нельзя — валидация
  требует код раздела проекта, а составные FK ревизии M4 (R1.6) упали бы на
  данных владельца. Состав пресета вморожен в файл ревизии (миграция не должна
  зависеть от будущих правок домена). `downgrade` удаляет ровно те пары
  `(project_id, code)`, которые создаёт (пресет ∪ коды фактов).
- ✅ **Проверка миграции на живой БД (`gip_assistant`, 7 шагов):** `current` =
  `c9d0e1f2a3b4` → `upgrade head` («создано 476, проектов без разделов было
  25») → `alembic check` = «No new upgrade operations detected» (только
  пре-существующий SAWarning о цикле FK `actions/documents/premises`) → данные:
  разделов 476, проектов без разделов 0, дублей `(project_id, code)` 0,
  «сирот» в `backlog_items` и `release_stages.section_codes` 0, на проект
  19 (20 у демо — `СП` из фактов, `name = code`, `order = 20`) → `downgrade -1`
  (удалено 476; таблицы разделов пусты, факты целы: `backlog_items` 4,
  `release_stages` 1) → `upgrade head` (снова 476) → `current` =
  `d0e1f2a3b4c5 (head)`.
- ✅ **Тесты:** новый `tests/test_project_section_seed.py` — **9 passed**
  (пресеты по стадии EP/PP/PD/RD; сид ПД = 19 и РД = 11; повторный запуск
  `0 created`; сохранение ручного `name`/`order`; dry-run не пишет и совпадает
  с планом; коды фактов вне пресета создаются, внутри пресета не дублируются;
  `include_fact_codes=False`). `tests/test_projects_routes.py` переписан под
  новый DI-аргумент и дополнен 3 кейсами сида (ПД/РД/стадия по умолчанию).
  Обновлён `test_project_sections.py::test_same_code_in_two_projects_allowed` —
  счёт по двум тестовым проектам, а не глобально (после сида код `КР` есть у
  реальных проектов). Полный прогон: **1092 → 1103 passed**, 0 failed; 6
  пре-существующих ERROR в `test_storage_adapters.py` (sandbox).
- ✅ `ruff check --no-cache` затронутых файлов — 0 замечаний (18 замечаний в
  `backend/src` — пре-существующие, не в файлах R1.5).
- ⚠️ `adapters/api/access.py` **не менялся** (изоляция переписывается в R3.1);
  фронтенд не тронут; чужие untracked (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) не тронуты.
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).
- ⚠️ **Долг:** составные FK `(project_id, section_code)` → `project_sections`
  в `backlog_items`, `tasks`, `cross_tasks`, `documents` — ревизия **M4**
  (R1.6); нормализация `release_stages.section_codes` — вне пакета.

### 10.12.2026 — пакет «модель ролей», R1.4: дисциплины участника (порт, репозиторий, сервис)

- ✅ **Связь «участник ↔ раздел» доведена до рабочего контура** (план §2.2,
  R1.4). Таблица `project_member_sections` создана в M3 (R1.3); теперь под неё
  есть порт, адаптер и доменный сервис — **схема БД не менялась, миграции в
  R1.4 нет**.
- ✅ **Порт** `ProjectMemberSectionRepository`
  (`domain/ports/repositories.py`): `link` (→ `False`, если связь уже была),
  `unlink` (→ `False`, если связи не было), `list_sections` (разделы участника
  в порядке `order`, затем `code`), `list_member_ids` («кто отвечает за
  раздел X»), `count_sections` (для предупреждений).
- ✅ **Адаптер** `SqlAlchemyProjectMemberSectionRepository`
  (`adapters/db/repositories/project_member_section_repo.py`): вставка
  `INSERT … ON CONFLICT DO NOTHING` по `uq_project_member_sections_member_section`
  — повторная выдача дисциплины не падает и не создаёт дубль даже при гонке
  (БД — последний рубеж идемпотентности, как у `StageProgressRepository`);
  удаление — `DELETE … RETURNING` (идемпотентно). `list_sections` — JOIN по
  `project_section_id`, а не массив кодов: селективнее и без «висячих» кодов.
- ✅ **Доменный сервис** `ProjectMemberService`
  (`domain/services/project_member_service.py`): `list_sections`,
  `list_member_ids`, `warnings`, `assign_sections`, `revoke_section`,
  `replace_sections`. Правила:
  **раздел чужого проекта** — `ProjectMemberSectionConflictError` (409) до
  записи, набор проверяется целиком (частичной выдачи нет);
  **повторная выдача** идемпотентна; **`group_lead` без дисциплин допустим**,
  но `warnings` возвращает `GROUP_LEAD_WITHOUT_SECTIONS_WARNING` (у `gip` и
  `observer` предупреждений нет — у них права на проект, а не на дисциплину).
  Новые доменные ошибки `ProjectMemberNotFoundError`,
  `ProjectMemberSectionConflictError` — `domain/entities/project_member.py`.
- ✅ **Выбранное поведение при удалении раздела** (П-5, зафиксировано в коде и
  тесте): раздел, на который ссылаются **факты**, сервис не удаляет (409); а
  если ссылок из фактов нет — раздел удаляется, и связи
  `project_member_sections` уходят каскадом БД. Двух вариантов в коде нет.
- ✅ **DI:** `get_project_member_section_repo`, `ProjectMemberSectionRepoDep`,
  `get_project_member_service`, `ProjectMemberServiceDep`
  (`adapters/api/dependencies.py`); экспорт `ProjectMemberService` в
  `domain/services/__init__.py` и адаптера в `adapters/db/repositories/__init__.py`.
  Роуты участников проекта (`GET/POST/PATCH/DELETE /api/projects/{id}/members`,
  где дисциплины отдаются списком `{id, code, name}`, а `warnings` — в ответе) —
  подзадача **R2.5**.
- ✅ **Тесты:** новый `tests/test_project_member_sections.py` — **13 passed**:
  идемпотентность выдачи (одна строка в БД), порядок дисциплин, отказ на раздел
  чужого проекта, 404 на отсутствующее членство/раздел, проверка набора целиком
  до записи, идемпотентное снятие, `replace_sections` (точный набор и пустой
  список), каскад при удалении участника и свободного раздела через сервис,
  предупреждение `group_lead` без дисциплин (и его отсутствие у `observer`),
  404 в `warnings`.
- ✅ `ruff check --no-cache` затронутых файлов — 0 замечаний.
- ⚠️ `adapters/api/access.py` **не менялся** (изоляция переписывается в R3.1);
  фронтенд не тронут; чужие untracked (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) не тронуты.
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).

### 10.12.2026 — пакет «модель ролей», R1.3: разделы проекта (таблица, домен, порт, сервис), миграция M3

- ✅ **Раздел — сущность проекта, а не константа кода** (план §1.4/§1.5).
  Новая таблица `project_sections` (`adapters/db/models/project_section.py`):
  `id UUID PK`, `project_id` FK→`projects` CASCADE, `code VARCHAR(20) NOT NULL`,
  `name VARCHAR(255) NOT NULL`, `order INTEGER NOT NULL default 0`,
  `created_at`/`updated_at`; `uq_project_sections_project_code`
  (`UNIQUE(project_id, code)`), технический `uq_project_sections_id_project`
  (`UNIQUE(id, project_id)`) для составных FK, индекс
  `ix_project_sections_project_order` (`(project_id, order)`), CHECK
  `ck_project_sections_code_not_blank` / `ck_project_sections_name_not_blank`.
  `full_code`, `folder_template`, `is_active` не вводятся (причины — §1.4).
- ✅ **Связь участник ↔ раздел — join-таблица** `project_member_sections`
  (`models/project_member_section.py`): `id`, `project_id`,
  `project_member_id`, `project_section_id`, `created_at`;
  `UNIQUE(project_member_id, project_section_id)`, индекс `(project_section_id)`,
  составные FK `(project_member_id, project_id)`→`project_members(id, project_id)`
  и `(project_section_id, project_id)`→`project_sections(id, project_id)`, оба
  `ON DELETE CASCADE`. DDL — в M3 (одна ревизия на обе таблицы, §4.1 плана);
  репозиторий/сервис выдачи дисциплин — подзадача R1.4.
- ✅ **`SECTION_CODE_REGISTRY` переехал и сменил роль.** Из
  `domain/services/backlog_item_service.py` удалён `frozenset` 19 кодов; новый
  `domain/value_objects/section_presets.py`: `PD_PRESET_19` (те же 19 кодов
  с названиями и порядком 1–19), `DEFAULT_SECTION_PRESET`, `preset_codes()`,
  `normalize_codes()`. Это **стартовый набор** для сида (R1.5), а не источник
  истины: `grep -rn "SECTION_CODE_REGISTRY" backend/src` → 0.
- ✅ **Сигнатура валидатора:** `validate_granularity(formulation,
  estimate_norm_hours, priority, section_code, allowed_section_codes,
  order_index=0)`. Коды раздела теперь приходят **аргументом** — домен без I/O.
  Пустой список = «раздел ПП № 87 не задан: справочник разделов проекта пуст»,
  код вне списка = «неизвестный код раздела». Вызовы:
  `domain/services/backlog_item_service.py` (`_validate`, два места —
  `create_from_premise` и `create_from_decision`); BacklogItemService получил
  пятый аргумент `section_repo` (`ProjectSectionRepository`), DI —
  `adapters/api/dependencies.py:get_backlog_item_service`.
- ✅ **Домен/порт/адаптер/сервис:** сущность `ProjectSection` +
  `ProjectSectionConflictError`/`ProjectSectionNotFoundError`
  (`domain/entities/project_section.py`); порт `ProjectSectionRepository`
  (+`list_codes`, `next_order`, `count_references`) в
  `domain/ports/repositories.py`; `SqlAlchemyProjectSectionRepository`
  (`adapters/db/repositories/project_section_repo.py`); `ProjectSectionService`
  (`domain/services/project_section_service.py`) — правила П-4 (переименование
  `name`/`order` свободно, `code` — только без ссылок) и П-5 (используемый
  раздел не удаляется, свободный удаляется физически); DTO
  `application/dto/project_section.py`; DI `get_project_section_repo`,
  `ProjectSectionRepoDep`, `get_project_section_service`,
  `ProjectSectionServiceDep`. Роуты справочника — R2.6.
- ✅ **Выбранное поведение при удалении раздела:** доменный конфликт (409) в
  сервисе, если на код ссылаются факты (`count_references` считает
  `backlog_items.section_code`, `tasks.section_code`/`to_section_code`,
  `cross_tasks.from_/to_section_code`, `documents.section_code` и JSONB-массив
  `release_stages.section_codes`); связи `project_member_sections` уходят
  каскадом БД. Причина: строковый `section_code` — ключ стыковки со спайном,
  поэтому FK на него появится только в M4 (R1.6) после сида R1.5; до M4
  единственная защита от «висячих» кодов — правило сервиса. Поведение
  зафиксировано тестом `test_section_code_columns_untouched_by_section_delete`.
- ✅ **Миграция M3** `c9d0e1f2a3b4` (`down_revision=b8c9d0e1f2a3`): только DDL
  двух таблиц и индексов, **без данных** — наполнение разделов делает
  идемпотентный сид R1.5, поэтому ревизия не зависит от данных владельца.
  `downgrade` удаляет `project_member_sections` и `project_sections`; колонки
  `section_code` в фактах не затрагиваются.
- ✅ **Проверка на живой БД (`gip_assistant`, 7 шагов):** `current`
  `b8c9d0e1f2a3` → `upgrade head` ок → `alembic check` — «No new upgrade
  operations detected» (только пре-существующий SAWarning о цикле FK
  `actions/documents/premises`) → данные: обе таблицы, оба UNIQUE, обе CHECK,
  оба составных FK и индекс на месте, `section_code`-колонки целы
  (`backlog_items` 4 строки) → `downgrade -1` ок (таблицы удалены) →
  `upgrade head` ок повторно → `current` = `c9d0e1f2a3b4 (head)`.
- ℹ️ **Разделы у существующих проектов пока не заполнены:** `project_sections`
  = 0 строк, у всех 25 проектов разделов нет — это ожидаемое состояние до
  сида **R1.5** (по заданию R1.3 сид не создаётся).
- ✅ **Тесты:** новый `tests/test_project_sections.py` — 23 passed
  (`UNIQUE(project_id, code)`; один код в двух проектах допустим; имена
  ограничений/индексов в БД; CHECK пустого кода; каскад при удалении проекта;
  round-trip и идемпотентность связи участник↔раздел; отказ FK на раздел и на
  участника **чужого** проекта; каскад связей при удалении раздела и
  участника; дефолты/дубли/пустой и длинный код/переименование/смена кода со
  ссылками/удаление свободного и используемого раздела; три случая валидатора).
  Обновлён `tests/test_backlog_item_service.py` (проект получает разделы
  в `_seed_project`, новый аргумент `allowed_section_codes`, пятый аргумент
  сервиса). Полный прогон: **1056 → 1079 passed**, 0 failed; 6
  пре-существующих ERROR в `test_storage_adapters.py` — sandbox запрещает
  запись в `backend/uploads/` (к R1.3 отношения не имеют).
- ✅ `ruff check --no-cache` затронутых файлов — 0 замечаний.
- ⚠️ `adapters/api/access.py` **не менялся** (изоляция переписывается в R3.1);
  фронтенд не тронут; чужие untracked (`.dsh/`, `frontend/src/lib/utils.ts`,
  `gip-assistant_plan_waves_M1-M5.md`) не тронуты.
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).
- ⚠️ **Долг для M3/R1.4:** составные FK `(project_id, section_code)` в
  `backlog_items`, `tasks`, `cross_tasks`, `documents` — ревизия **M4**
  (подзадача R1.6); нормализация `release_stages.section_codes` — вне пакета.

### 10.12.2026 — пакет «модель ролей», R1.2: организации, членство в проекте, backfill владельцев, миграция M2

- ✅ Новая таблица `organizations` (`adapters/db/models/organization.py`):
  `id UUID PK`, `name VARCHAR(255) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`.
  Решение D1 (1b): в пакете только схема, UI-справочника нет.
- ✅ `users.organization_id` и `projects.organization_id` — `UUID NULL`,
  FK → `organizations.id` `ON DELETE RESTRICT`, индексы
  `ix_users_organization_id` / `ix_projects_organization_id`. Домен и
  репозитории (`domain/entities/user.py`, `project.py`, `user_repo.py`,
  `project_repo.py`) получили поле в маппинге — иначе `merge()` в `save()`
  затирал бы колонку NULL'ом.
- ✅ Новая таблица `project_members` (`adapters/db/models/project_member.py`):
  `id`, `project_id` (CASCADE), `user_id` (CASCADE),
  `role_in_project VARCHAR(20) NOT NULL` (`gip`/`group_lead`/`observer`),
  `created_at`, `updated_at`; `UNIQUE(project_id, user_id)`, технический
  `UNIQUE(id, project_id)` для составных FK следующих шагов, частичный
  `UNIQUE(project_id) WHERE role_in_project='gip'`, индекс `(user_id)`.
  Колонки `section_codes` **нет** — дисциплины будут join-таблицей (R1.4).
- ✅ Домен/порт/адаптер: `ProjectMemberRole` (`domain/value_objects/enums.py`),
  сущность `ProjectMember`, порт `ProjectMemberRepository`
  (`domain/ports/repositories.py`), `SqlAlchemyProjectMemberRepository`,
  DI `get_project_member_repo` / `ProjectMemberRepoDep`.
- ✅ Миграция **M2** `b8c9d0e1f2a3` (`down_revision=a7b8c9d0e1f2`): DDL трёх
  объектов + backfill `projects.owner_user_id → project_members(role='gip')`,
  счётчики в лог и отказ, если остались владельцы без членства или число
  ГИПов не совпало с числом владельцев. `projects.owner_user_id` не меняется
  (П-1); колонка — **deprecated** (D2).
- ✅ **Проверка на живой БД (`gip_assistant`, 7 шагов):** `current`
  `a7b8c9d0e1f2` → `upgrade head` ок → `alembic check` — «No new upgrade
  operations detected» → данные → `downgrade -1` ок (таблицы и колонки
  удалены, 25 проектов/владельцы целы) → `upgrade head` ок повторно →
  `current` = `b8c9d0e1f2a3`.
- ✅ **Backfill:** в dev-БД на момент шага было **0 проектов с
  `owner_user_id`** — backfill создал 0 строк. Проверка механики выполнена на
  2 проектах с временно назначенным владельцем: создано 2 членства, `gip`=2,
  владельцев=2, сирот=0; затем данные возвращены в исходное состояние
  (`owner_user_id = NULL`, 2 строки членства удалены). Итог: 25 проектов,
  0 владельцев, 0 членств.
- ✅ Тесты: новый `tests/test_project_members.py` — 8 passed (UNIQUE
  «проект+пользователь», «один `gip` на проект», наличие технического
  `UNIQUE(id, project_id)` в БД, каскад при удалении проекта и пользователя,
  `RESTRICT` организации, backfill-инвариант «нет владельца без членства»,
  round-trip репозитория). Полный прогон: **1048 → 1056 passed**, 0 failed;
  6 пре-существующих ERROR в `test_storage_adapters.py` — sandbox запрещает
  запись в `backend/uploads/` (были и до изменения, к R1.2 отношения не имеют).
- ✅ `ruff check --no-cache` затронутых файлов — 0 замечаний.
- ⚠️ `adapters/api/access.py` **не менялся**: изоляция остаётся на
  `owner_user_id` до подзадачи R3.1 (правка гварда в R1.2 не требовалась).
- ⏳ Ветка `refactor/roles-model`; push не выполнялся (по правилу свода).

### 10.12.2026 — пакет «модель ролей», R1.1: роли ORG_HEAD/GROUP_LEAD/ADMIN, удаление DESIGNER, миграция M1

- ✅ `UserRole`: `DESIGNER` удалён (решение владельца D7); добавлены `ORG_HEAD`,
  `GROUP_LEAD`, `ADMIN`. Набор ролей: `GIP`, `ORG_HEAD`, `GROUP_LEAD`, `ADMIN`, `OBSERVER`.
- ✅ Четыре дефолта `DESIGNER` → `OBSERVER`: `adapters/db/models/user.py:47`,
  `domain/entities/user.py:15`, `application/dto/user.py:15`, регистрация
  `adapters/api/routes/auth.py:60`.
- ✅ `users.role` → `VARCHAR(20)`; `CHECK ck_users_role_valid` по пяти кодам объявлен
  в `__table_args__` модели `adapters/db/models/user.py`.
- ✅ `require_admin` (`adapters/api/dependencies.py`) читает роль `ADMIN`; флаг
  `users.is_admin` — **deprecated**, проверкой не используется (остальные потребители
  флага — подзадачи R2.x, в R1.1 не переводились).
- ✅ `scripts/bootstrap_admin.py`: выдаёт роль `ADMIN` (или `--role GIP`), остаётся
  идемпотентным. **Правка по аудиту `audit_gip_roles_r1.md` (B-1):** вместе с ролью
  скрипт снова выставляет deprecated-флаг `is_admin = true` — совместимость до R2.x,
  где все проверки прав перейдут на роль; без этого админ с чистой установки получал
  403 на чужие проекты и на запись справочников (`access.py:88`, `:361`).
- ✅ Миграция `a7b8c9d0e1f2` (M1, `down_revision=e6a7b8c9d0e1`): `ALTER` типа,
  `CHECK` по пяти кодам, данные `DESIGNER → OBSERVER` и `is_admin → role='ADMIN'`;
  перед `CHECK` — счётчик и отказ, если остались значения вне пяти кодов.
- ⚠️ **Откат M1 и данные (честно):** `DESIGNER → OBSERVER` необратим — строки
  неотличимы от исходных `OBSERVER`; `ORG_HEAD`/`GROUP_LEAD` в старом наборе
  отсутствуют и схлопываются в `GIP`; `is_admin` восстанавливается для `ADMIN`.
  Серверного default у `users.role` нет (default задаётся моделью), поэтому
  `DESIGNER` как дефолт возвращается только откатом кода модели.
- ✅ Тесты: минимальные правки под новый набор ролей (`test_auth_routes`,
  `test_admin_llm_routes`, `test_bootstrap_admin`, `test_user_repo_save_password`,
  `test_management_decision_service`, `test_release_stage_read_routes`, `test_spine_*`).
  Прогоны затронутых файлов: **175 + 22 + 27 passed**, 0 failed.
- ✅ `ruff check` затронутых файлов — 0 замечаний; `grep -rn "DESIGNER" backend/src` — 0.
- ⏳ Ветка `refactor/roles-model` (от `main`@`6e3b910`). Push не выполнялся;
  хеш коммита проставляется при коммите подзадачи.
- ⏳ `alembic upgrade/downgrade` не выполнялся (нет доступа к БД) — команды у владельца.

### 09.12.2026 — шаг 6.1: полный Auth (JWT на всех роутерах, refresh, роли, изоляция)

- ✅ Миграция `e6a7b8c9d0e1`: `users.is_admin`, `projects.owner_user_id`, `revoked_tokens`; backfill первого ГИПа и legacy-проектов.
- ✅ Refresh/logout: access 15 мин, refresh 30 дней, атомарная single-use ротация; `revoked_tokens`.
- ✅ `require_admin` (`/api/admin/llm/*`, мутации `document_types`), изоляция по владельцу проекта (403/404), admin видит всё.
- ✅ 20 роутеров (117 операций) + `agents`/`release_stages`/`spine` под JWT/owner; `/api/ai/ping` защищён.
- ✅ UI: `LoginPage`, регистрация, `AuthContext`, single-flight refresh, `ProtectedRoute`, logout, подписи.
- ✅ Telegram: `/link`, `/status`, digest-воркер отключены флагом (остаток — `TASKS.md` §3).
- ✅ Тесты: 810 → **1015 passed** (+205: 401 по 117 операциям, 200 по 20 роутерам, 403/404, refresh/logout, bootstrap, fail-fast, cross-project refs); `ruff check backend/` — **23** (baseline 184; `ruff --fix` включён в 6.1, логика не менялась; регресс `application/dto/revision.py` найден и откачен).
- ⚠️ `npm run build`: `tsc -b` зелёный, Vite падает `spawn EPERM` в песочнице — проверить в обычной консоли.
- ⏳ Отложено: email-подтверждение (до пилота), cookie-refresh (до снятия инварианта), Telegram-сервис.

### 09.12.2026 — шаг 5.3: контракты вверх К3/К4/К5 (pull), API и UI релиз-этапа

- ✅ **Решение владельца (правка №6): PULL вместо push.** `/api/spine/ingest/*`, `SpineIngestTokenDep`, `SPINE_INGEST_TOKEN` не вводились; Ассистент читает СОД через `SpinePort`. Пути/схемы К3/К4/К5 — PROVISIONAL (до спеки Ф3.2/Ф3.3 СОД), `SPINE_CONTRACTS` не менялся.
- ✅ **Модели/миграция:** `stage_progress`, `presentation_outcomes`, `backlog_item_rfi_links`; enum `increment_status`, `presentation_outcome_status`; additive `decision_state.proposed`; миграция `d5f6a7b8c9d0` (`down_revision=c3d4e5f6a7b8`), up/down/up и `alembic check` — чисто.
- ✅ **Сервисы:** `pull_k3/k4/k5` (идемпотентность `source+external_id+payload_version`, откат версии → 422 без частичного применения, журнал попыток + применения), `remark_mapping` (Task/Decision proposed, факты не правятся), `BacklogItemRfiLinkService`, `ReleaseStageViewService` (привязка к элементам, агрегация «последний/худший», без своего прогноза).
- ✅ **API:** `POST /api/spine/pull/k3|k4|k5` (JWT+GIP), чтение/health — `get_current_user`; `docs/context/API.md` §21e.
- ✅ **UI:** `ReleaseStagePage` (сводка К4, burn-up recharts, вехи, элементы с К3/RFI-SLA, исходы К5 read-only), панель «Решения», health-панель; `releaseStageApi.ts`, `useReleaseStage`, `useManagementDecision`, `spineDictionary.ts`; роут `projects/:id/stages/:stageId` и секция в `ProjectPage`. Подписи статусов — provisional (решение №8).
- ✅ **Косметики 5.2 (первый коммит):** jitter ≤ `BACKOFF_MAX`; фиксированный `detail` без токена для 400/403/409/502/202; `claim_due` в `try/except`.
- ✅ **Проверки:** `pytest backend/tests -q` — **810 passed** (748 + 62), 0 failed; `ruff check backend/` — **184** (дельта 0); `npm run build` — зелёный; миграция up/down/up + `alembic check`; push не выполнялся.
- ✅ **Правки по аудиту 5.3:** уточнена формулировка критерия журнала (pull: одна строка на HTTP-вызов `to_sod` + одна строка применения `from_sod`; ingest: одна строка на сообщение); версия/хеш считаются **на факт** (инкрементальный ответ не дублирует неизменные); решение/счётчик задач К5 резолвятся по реестру `ExternalIdLink` (новая версия протокола не теряет след); нейтральный `detail` для общего `SpineError`; пустой список фактов → `duplicate`; health-счётчики с нулями; диагностика отсутствия К3-снимка.
- ⚠️ **Долги:** PROVISIONAL пути/схемы к СОД до Ф3.2/Ф3.3; seed демо-данных — скрипт (эндпоинтов создания этапа/элементов нет); циклы (Wave) К3 не моделируются; аудит 5.3 — следующий шаг.

### 09.12.2026 — шаг 5.2: спайн-клиент, К1/К2 вниз, решения со следом

- ✅ **Спайн-клиент:** `SpinePort` (транспорт), `SpineCallService` (журнал на каждую попытку + `record_skipped`), `SpineClient` (httpx, Bearer из `.env`, scopes-префлайт, ретраи `base·2^n` + jitter с лимитом, маскирование токена). `PROVISIONAL`: пути/scopes К1/К2 вниз (`k1-backlog-v1`/`k2-frame-v1`, `K1→backlog:sync`, `K2→release-stage:sync`) — блокер-долг §4.
- ✅ **Очередь `spine_outbox`:** 4 статуса, дедуп `call_key`, supersede по режиму/решению (включая `in_flight`), `reset_dead`, `registry_updates`; `process_due` с backoff; статусы решения/плана догоняются после доставки.
- ✅ **К1 вниз/вверх:** `push_backlog_items(mode="all"|"trace")` (стабильные `external_id`, приоритет SOD, два ключа идемпотентности, повтор без дублей, 409 при другом `payload_hash`); `pull_k1_base_structures` + `ingest_k1_base_structures` (реестр `ExternalIdLink`, идемпотентно; `deliverable`/`increment` — `unsupported`).
- ✅ **К2:** `push_release_stage_calendar`; стабильные `spine_external_id` этапа/вех (additive-колонки, генерируются до HTTP); кандидат цели — только утверждённый ГИПом; неизменная рамка → `SKIPPED` (`last_ok`).
- ✅ **Решения со следом:** `ManagementDecision`/`ImplementationPlan`/`ImplementationPlanItem`; `ManagementDecisionService` (create/approve/send/mark_implemented/mark_verified); «решение без следа вниз не передаётся»; частичный успех К1/K2.
- ✅ **Enum Decision:** `DecisionType` + `decisions.decision_type` (default `decision`), существующие значения не переименованы; маппинг `DecisionRepository`.
- ✅ **Миграция `c3d4e5f6a7b8`:** 4 таблицы, 5 типов, 3 additive-колонки, частичный `uq_external_id_links_idempotency`; `upgrade → downgrade → upgrade`; `alembic check` — чисто.
- ✅ **Эндпоинты:** `POST /api/release-stages/{id}/sync` («утвердить и отправить состав/рамку», ГИП), `approve`/`send`/`PATCH`, `GET /api/spine/call-log`, `POST /api/spine/outbox/flush`.
- ✅ **Долги 5.1 закрыты:** `payload_hash` в `_is_same_link`, guard `supersede` по `object_id`, `deactivate -> bool`; 2 косметики drift-fix (TASKS.md:335, докстринг миграции `8f3c1a7d2b64` — ACCESS EXCLUSIVE).
- ✅ **Проверки:** `pytest backend/tests -q` — **748 passed** (689 + 59: 56 новых + 3 долгов), 0 failed; `ruff check backend/` — **184** (baseline 184, дельта 0); миграция up/down/up; `alembic check` чисто. Новых зависимостей нет (`httpx` уже был). Push не выполнялся.
- ✅ **Правки по аудиту 5.2 (CHANGES REQUIRED) закрыты:** единый маппинг ошибок
  `adapters/api/errors.py` (409/400/403/502/202, блокер), K2 гасит устаревшие
  pending-строки, `process_due` не выпускает исключения, `source=sod`
  сохраняется при доставке из outbox, jitter ±20% в ретраях, I001 и ruff 184;
  +10 тестов (748 всего).

### 09.12.2026 — fix/type-drift: pre-existing дрейф типов закрыт (`alembic check` = 0)

- ✅ **Сверка фактических типов в БД (§0):** `project_standards.value` — в БД `json`, в модели `JSONB`; `result_goals.created_at` и `standard_goals.created_at` — в БД `timestamp with time zone`, в моделях был `DateTime` (naive); `NULL` в `value` нет (`NOT NULL`), на dev-БД строк 0.
- ✅ **Миграция `8f3c1a7d2b64`** (одна, `down_revision=97e9e6e85214`): `project_standards.value` `json → jsonb` (`USING value::jsonb`) + default `'{}'::jsonb`; downgrade симметричен (`jsonb → json`, `USING value::json`). `result_goals.created_at` / `standard_goals.created_at` — только метаданные моделей (`DateTime(timezone=True)`), БД уже timestamptz, `ALTER` не требовался. Другие таблицы/колонки не затрагивались.
- ✅ **Проверки:** `alembic upgrade head → downgrade -1 → upgrade head` — ОК; `alembic check` → «No new upgrade operations detected»; `pytest backend/tests -q` — 689 passed; `ruff check backend/` — 184 (дельта 0).

### 09.12.2026 — шаг 5.1: модели состава работ, реестр ExternalId, каркас журнала спайна

- ✅ **Enum'ы (8):** `ReleaseStageStatus` (plan/in_progress/accepted/closed/cancelled, без `draft` — правка №3 владельца), `MilestoneType` (acceptance/expertise), `BacklogItemState` (draft/ready/in_progress/done/cancelled), `ExternalIdObjectType` (backlog_item/task/increment/deliverable/decision/rfi), `ExternalIdSource` (sod/assistant), `SpineContract` (K1…K5), `SpineDirection` (to_sod/from_sod), `SpineCallStatus` (ok/failed/timeout/skipped) — `domain/value_objects/enums.py`, значения — lowercase.
- ✅ **Домен:** `ReleaseStage` (плюс `result_ids` M:N), `ReleaseStageMilestone`, `BacklogItem` + `GranularityIssue(field, message, severity)`, `ExternalIdLink`, `SpineCallLog` — датаклассы, без fastapi/sqlalchemy/pydantic; правило «внутренние UUID не сериализуются как идентификаторы обмена» — в докстрингах `external_id_link.py` и `spine_call_log.py`.
- ✅ **Порты (4 новых):** `ReleaseStageRepository` (`save`, `get`, `list_by_project`, `add_result_link`, `result_ids`), `BacklogItemRepository` (`save`, `get`, `list_by_stage`, `premise_ids`), `ExternalIdLinkRepository` (`save`, `get_or_none(source, external_id)` — только активная, `list_by_object`), `SpineCallLogRepository` (`save`, `list_recent`).
- ✅ **Модели (7) + миграция `97e9e6e85214` (ручная):** `release_stages`, `release_stage_results` (M:N ↔ results), `release_stage_milestones`, `backlog_items`, `backlog_item_premises` (M:N ↔ premises), `external_id_links` (полиморфный `object_type` + `object_id` без FK), `spine_call_log`; 8 enum-типов создаются явно, `downgrade` симметричен (DROP таблиц в обратном порядке + DROP типов). `stage` — `String(10)` с именами членов `StageType` (как `tasks.status`, отдельный PG-тип не вводится). Индексы — в `__table_args__`: GIN на `release_stages.section_codes` и `spine_call_log.external_ids`, частичный `uq_external_id_links_active (source, external_id) WHERE is_active`, `uq_external_id_links_idempotency`.
- ✅ **Репозитории (4):** `_to_domain`/`_to_model`, `save` через `session.merge()` + `refresh`, M:N — delete+insert, `add_result_link` — merge ассоциации; `ExternalIdLinkRepository.save`: сверка `idempotency_key` + `(object_type, object_id)` — совпадение → возврат существующей записи, расхождение → `ExternalIdLinkConflictError` (требуется явная деактивация); `deactivate`/`supersede` — явные операции; `try/except IntegrityError` (SAVEPOINT) — только гонка вставки.
- ✅ **DTO/сервис:** `application/dto/spine.py` (`ReleaseStageCreate/Read`, `ReleaseStageMilestoneCreate/Read`, `BacklogItemCreate/Read`, `ExternalIdLinkRead` без `object_id`, `SpineCallLogRead`); `BacklogItemService.create_from_premise` (критерий «действующая вводная»: `premise.actual is True`; формальное поле утверждения — решение 7.x, `Premise` не менялась) и `create_from_decision` (строго `DecisionState.ACCEPTED`), проверки проекта/статуса этапа — `ValueError`; `validate_granularity` по DOMAIN §3.8 (ошибки: формулировка < 10 симв., оценка ≤ 0, раздел вне справочного перечня ПП № 87, приоритет вне 1–5, `order_index < 0`; предупреждение: > 1200 н/ч — «делить (критерий 5 — срок)»). Предупреждения возвращаются в `BacklogItem.granularity_warnings` (транзиентное поле домена, в БД не пишется) — сигнатура методов осталась как в плане (`-> BacklogItem`).
- ✅ **Тесты (+15 в шаге 5.1, +2 в follow-up аудита):** `test_spine_models.py` (6: persist/read, M:N этап↔результат, вехи, элемент состава, M:N вводные, JSONB+GIN журнала), `test_backlog_item_service.py` (5), `test_external_id_link_repository.py` (6: `get_or_none`, частичный UNIQUE + идемпотентность, supersede, `test_external_id_link_no_uuid_export`, конфликт v2 при активной v1 + другой объект, `deactivate` → сохранение новой версии). Все — интеграционные на реальной БД с savepoint-откатом, без зависимости от демо-данных.
- ✅ **Метрики:** 672 → **687 passed**, 0 failed; `ruff check backend/` — **184** (дельта 0, новые файлы чистые); миграция `upgrade head → downgrade -1 → upgrade head` — 3 успешных шага, между шагами проверено наличие/удаление 7 таблиц и 8 enum-типов. Голова БД — `97e9e6e85214`.
- ✅ **`alembic check`:** новых операций по шагу 5.1 нет; 3 pre-existing расхождения существующих таблиц **закрыты 09.12.2026 шагом `fix/type-drift`** (`project_standards.value` → JSONB миграцией `8f3c1a7d2b64`; `created_at` — метаданные моделей, БД уже timestamptz), `alembic check` чистый.
- ℹ️ Коммит и push **не выполнялись** (ветка `feat/spine-models`, по указанию координатора). Новых зависимостей, эндпоинтов, UI и изменений существующих сущностей нет.

### 09.12.2026 — шаг 4.3: `gip-mcp-gateway` (6.12f) — MCP-шлюз агентов, фиксированные Tool, песочница

- ✅ **Сервисный токен gateway→backend:** `adapters/security/gateway_token.py` (`issue_gateway_token`, `verify_gateway_token`, `GatewayPrincipal(sub, scopes)`, доменный `InvalidGatewayTokenError`; JWT HS256, клеймы `sub`/`scope`/`iat`/`exp`, TTL 90 дней), `GATEWAY_TOKEN_SECRET` в `Settings` (пусто → сервисная поверхность выключена). Служебный CLI `backend/scripts/issue_gateway_token.py` (секрет — только из env, в приложение не импортируется).
- ✅ **Внутренняя поверхность backend** (`routes/agent_gateway.py`, `prefix="/api/agent-gateway"`, регистрация в `routes/__init__.py` + `main.py`): `GET /rfis/overdue` (`rfi:read` → `RfiAgentService.list_overdue`), `GET /agent-log` (`agentlog:read` → `RfiAgentService.list_log`), `POST /rfis` (`rfi:write` → `RfiService.create`, 201/400/409), `POST /agent-log` (`agentlog:write` → `AgentLogService.record`, 201). DI: `get_gateway_principal` (нет токена/битая подпись/истёк/секрет пуст → 401 через `_unauthorized`), `require_gateway_scope` (нет scope → 403 `scope required: <scope>`), `get_agent_log_service`/`AgentLogServiceDep`, `SettingsDep`.
- ✅ **`AgentLogService`** (`domain/services/agent_log_service.py`): тонкий `record(action, agent_name, project_id, entity_type, entity_id, result, error, evidence)` поверх существующего `AgentLogRepository.save` — по решению владельца 09.12.2026; `RfiService` и `RfiAgentService` не изменены ни на строку, `ACTION_NOTIFY` живёт в gateway-профиле.
- ✅ **Пакет `gip-mcp-gateway/`:** `pyproject.toml` (fastapi, uvicorn, httpx, pydantic-settings, `mcp==1.30.0`), `settings.py`, `backend_client.py` (httpx + Bearer сервисного токена, `BackendError(status, detail)`, токен не попадает в исключения/логи), `tools.py` (три Tool как чистые async-функции, UUID-валидация до backend), `profiles.py` (`agent_rfi`, `ALLOWED_TOOLS`, `ACTION_NOTIFY`), `logging_json.py` (одна JSON-строка на вызов, маскирование token/secret/password/authorization), `mcp_server.py` (FastMCP, 3 Tool, профиль + лог), `app.py` (`/healthz` без auth; `/mcp*` под `GATEWAY_AGENT_TOKEN` через `secrets.compare_digest`; MCP смонтирован в `/` → URL `/mcp`), `Dockerfile` (python:3.12-slim, `USER 10001:10001`, без build-essential/БД-драйверов), `README.md`.
- ✅ **Инфраструктура:** `docker/docker-compose.yml` — сервис `gateway` (`env_file`, `BACKEND_BASE_URL`, `depends_on: backend`, `read_only`, `tmpfs /tmp`, `cap_drop: ALL`, `no-new-privileges`, `user 10001:10001`, сеть `agent_net` без host-портов, лимиты 0.5 CPU / 256M); `backend` — `default` + `agent_net`; `networks.agent_net: internal: true`; `db`/`worker` не тронуты. `.env.example` — блок `GATEWAY_*` (пустые плейсхолдеры). CI — `pip install -e "gip-mcp-gateway"` рядом с `backend[dev]`.
- ✅ **Тесты:** 639 → **672 passed** (15 роутов `/api/agent-gateway/*`: 401/403/201/400, `RfiService.create` не вызван при отказе, `action="notify"` + evidence; 18 gateway-тестов: healthz ровно 3 Tool, реестр, mock-backend на `httpx.MockTransport`, payload 1:1, 400/409, отказ профиля без вызова backend, 401 на `/mcp`, JSON-лог с маскированием). Установлены `gip-mcp-gateway` + `mcp==1.30.0`. `ruff check backend/` — **184** (дельта 0; новые файлы чистые).
- ⚠️ **Отклонение от буквы задания, требующее фиксации:** `RfiCreate` в проекте **не содержит** `project_id` (spec_week_4 §4: проект в path). Чтобы не менять существующий DTO/контракт RFI-роутов, для gateway введён `GatewayRfiCreate(RfiCreate)` + `project_id` в `application/dto/agent.py`; поля RFI — 1:1 с `RfiCreate`. Вопрос: оставить схему отдельной (как сделано) или расширять `RfiCreate` — решение владельца.
- ℹ️ Docker-проверки (compose up, health в контейнере, egress, uid/read-only) не выполнялись: docker в сессии недоступен. Коммит — в ветке `feat/mcp-gateway`, push не делался.

### 08.12.2026 — шаг 4.2: агент RFI (6.12e) — list_overdue, эскалация, AgentLog

- ✅ **Домен/БД:** `AgentLogEntry` (`domain/entities/agent_log.py`), порт `AgentLogRepository` (`save`, `list_recent`), модель `AgentLogModel` (`agent_logs`, индексы в `__table_args__`: `idx_agent_logs_project_created`, `idx_agent_logs_entity`, `idx_agent_logs_agent`), репозиторий `SqlAlchemyAgentLogRepository`, миграция `4a2e7c9f1b63` (ручная: autogenerate тянет pre-existing дрейф типов, §4).
- ✅ **`RfiAgentService`** (`domain/services/rfi_agent_service.py`): `list_overdue` (`rfi_due_date < today`, `rfi_state` не в `closed`/`answered`/`registered`/`escalated`) поверх проекции `RfiService.list_by_project` — без SQL и без доступа к репозиторию RFI; `run` — эскалация через `RfiService.escalate` + записи в `AgentLog` (`run` + `escalate_rfi`, ошибки — `failed`/`partial`); идемпотентность повторного запуска (эскалированные RFI не попадают в просрочку); границы автономии — константа `ALLOWED_ACTIONS`.
- ✅ **Эндпоинты** (`routes/agents.py`, регистрация в `routes/__init__.py` + `main.py`): `POST /api/agents/rfi/run`, `GET /api/agents/rfi/overdue`, `GET /api/agents/rfi/log` — все под `get_current_user` (401 без Bearer); `ValueError` → 400, `IntegrityError` → 409. DI: `AgentLogRepoDep`, `RfiAgentServiceDep`.
- ✅ **UI:** `api/rfiAgentApi.ts` (+словари подписей), `hooks/useRfiAgent.ts` (3 хука), `components/RfiAgentPanel.tsx` — кнопка «Запустить агент», список просрочек, журнал последних записей; вставлен в `RfiPage.tsx`. Инвалидация `["rfis"]`, `["rfi-proposals"]`, `["rfi-agent-overdue"]`, `["rfi-agent-log"]`.
- ✅ **Тесты:** 616 → **639 passed**, 0 skipped (+23: 13 unit `RfiAgentService` + 10 роутов, включая 401 на 3 эндпоинтах). `ruff check backend/` — **184** (0 новых; новые файлы чистые). `tsc -b` — зелёный; `npm run build` заблокирован sandbox-ограничением (`spawn EPERM` в vite при загрузке конфига), не дефект кода.
- ℹ️ **Ограничения шага:** сторонних MCP и сетевых вызовов нет (gateway — шаг 4.3); планировщика нет — только ручной запуск; UI-секция требует Bearer-токен до появления UI логина (веха 6).
- ℹ️ Коммит в ветке `feat/rfi-agent`, push не делался.

### 08.12.2026 — шаг 4.1: завершение RFI-слоя (домен, сервисы, репозитории)

- ✅ **Дедупликация предложений (сервер):** `RfiProposalService._deduplicate` — `create` не возвращается, если по той же причине уже есть открытый RFI (`rfi_state` не в `closed`/`registered`; `None` = открытый), `escalate` не возвращается для уже эскалированного RFI. Выбран фильтр по существующим RFI: без поля `processed_at` и без миграции. Отклонение от `spec_week_4.md` §6 («без дедупликации») — по заданию шага 4.1, зафиксировано в `API.md` §14.
- ✅ **`RfiRead.description`:** поле добавлено в DTO (`application/dto/rfi.py`), отдаётся в `GET /rfis/{id}` и в списке, у старых RFI — `null`. OpenAPI diff — только это поле в схеме `RfiRead`.
- ✅ **N+1 закрыт:** `task_mapping.py` (`to_domain`, `fetch_premise_ids`, `fetch_premise_ids_batch`); все list-методы `TaskRepository` (`get_by_project`, `get_by_pair`, `get_overdue`, `get_upcoming`, `bulk_save`) грузят premise_ids батчем `WHERE documents.rfi_id IN (...)`. `SqlAlchemyRfiRepository` больше не зависит от `SqlAlchemyTaskRepository` (нет private-членов), его списки тоже батчевые; DI `get_rfi_repo` упрощён.
- ✅ **B027:** `TaskRepository.get_by_pair` — `@abstractmethod` в порте.
- ✅ **Fixture:** `TestGoalPremiseIdsIntegration` — без `session.begin()`/COMMIT, изоляция через `try/finally: rollback`.
- ✅ **Тесты:** 604 → **616 passed**, 0 skipped (+12: дедупликация 4 сервисных + 2 сквозь роут + 1 сквозной с БД, `description` 3, батч `get_by_project`/`get_overdue` 2). `ruff check backend/`: 185 → **184** (новых замечаний нет; −1 pre-existing после рефакторинга).
- ⚠️ **Эскалация §11:** расхождение спеки (§7 «только `rfi_state`» vs §11 «+ Action «Эскалировать»») не разрешалось догадкой — вынесено в §4 с двумя вариантами для владельца. Решение принято 08.12.2026 (вариант «а») — см. запись «шаг 4.1: приёмка» ниже.
- ℹ️ `DATABASE.md` §2.17–2.19: дублей в файле нет (проверено) — долг был закрыт ранее.
- ℹ️ Коммит(ы) в ветке `feat/rfi-pipeline-cleanup`, push не делался.

### 08.12.2026 — шаг 4.1: приёмка, решение по §11 и долги аудита

- ✅ **Шаг 4.1 принят владельцем.** Аудит кода: `APPROVE` (блокеров нет, 8 замечаний уровня «косметика»). Перепроверено лидом: `pytest backend/tests/ -q` — 616 passed, 0 skipped; `ruff check backend/` — 184 (baseline 185, новых 0).
- ✅ **Эскалация §11 — решение владельца: вариант (а).** `spec_week_4.md` §11 приведён к §7: эскалация — только переход `rfi_state = escalated`, Action «Эскалировать» не создаётся; поведение эндпоинта не менялось. `API.md` §14 обновлён.
- ⚠️ **В §4 зафиксированы два долга:** `TaskRepository.bulk_save` — `refresh` в цикле (остаточный N+1, не по `premise_ids`); `POST /rfis/from-proposal` неидемпотентен (повторное утверждение создаёт второй открытый RFI).
- ℹ️ **Остальные 6 замечаний аудита (ORDER BY в батч-запросе, docstring `test_rfis_routes.py`, тесты на `registered`/goal-причину, строка `CONTEXT.md`, чекбоксы `4.1_plan.md`, N+1 в `decision_repository`/`goal_repository`) — оставлены по решению владельца** как невлияющие на работу; делать при наличии времени.
- ℹ️ Ветка `feat/rfi-pipeline-cleanup` запушена в origin; мерж в `main` — владельцем.

### 08.12.2026 — fix: три «важно» из аудита Волны 3 (N1, N2, N8)

- ✅ **N1 (слой валидации):** правило «`openai_compatible` требует `base_url`» перенесено из роута `admin_llm.py` в `LLMSettingsService._require_base_url` и вызывается в `create()` и `update()` (проверяется итоговая пара `provider/base_url`, а не только присланные поля). Роут оставляет только маппинг `ValueError → 400`; `HTTPException` из адаптера убран.
- ✅ **N2 (StoragePort для вложений):** `POST /api/projects/{id}/premises/upload` и `GET /api/premises/{id}/file` переведены на `StoragePort`: блокирующий `open(..., "wb")` в async-роуте убран, ключ `premises/{project_id}/{uuid}_{имя}` (имя санитизируется через `Path(...).name`), в `data` — `storage_key`/`file_name`/`file_size`/`mime_type`; скачивание — `StreamingResponse`; легаси-строки с `data.file_path` продолжают читаться (fallback). Ошибка сохранения метаданных удаляет объект (нет сирот).
- ✅ **N8 (лимит загрузки):** `MAX_DOCUMENT_SIZE_BYTES = 50 МБ` в `DocumentVersionService.upload` (`ValueError` → 400) + ранний отказ по `UploadFile.size` в роуте до чтения файла в память. Как у файлов-исходников premises.
- ✅ Тесты: 591 → 604 passed (+13: 4 на инвариант `base_url`, 2 на лимит размера версии, 7 на файлы-исходники через StoragePort). `premises.py` и его тест почищены от pre-existing lint: ruff 192 → 185. Схемы/типы OpenAPI не изменились (только summary/description параметра загрузки файла-исходника).

### 08.12.2026 — Волна 2: каркас Auth (M3 + m4)

- ✅ **БД:** `users.password_hash VARCHAR(255) NULL` (telegram-пользователи без пароля валидны) + частичный уникальный индекс `uq_users_email` (`WHERE email IS NOT NULL`) — в `__table_args__` модели. Миграция `b3f7c1d94a20`; `upgrade head` → `downgrade -1` → `upgrade head` прошли, таблица `users` пуста (конфликтов индекса нет).
- ✅ **Домен:** `User.password_hash: str | None = None`; маппинг `_to_domain/_to_model` обновлён. **Регрессия закрыта:** `save()` перед `merge` читает существующую строку и сохраняет прежний `password_hash`, если в домене `None` (иначе `merge` затирал хэш) — 3 теста в `test_user_repo_save_password.py`.
- ✅ **Порты:** `PasswordHasherPort` (`hash`/`verify`), `TokenServicePort` (`create_access_token`/`decode_access_token` + `InvalidTokenError`) — домен чистый, без инфра-импортов.
- ✅ **Адаптеры:** `Argon2PasswordHasher` (passlib, argon2id) и `JoseTokenService` (python-jose, HS256, payload `sub/iat/exp/type=access`, `settings.JWT_*`); исключения jose → `InvalidTokenError`.
- ✅ **DI:** `get_user_repo`/`UserRepoDep`, `get_password_hasher`/`PasswordHasherDep`, `get_token_service`/`TokenServiceDep`, `get_current_user` (`HTTPBearer`, 401 при отсутствии/невалидности токена, неактивном или несуществующем пользователе), `get_current_user_optional`, `CurrentUserDep`/`OptionalCurrentUserDep`.
- ✅ **Роуты:** `/api/auth/register` (201; дубль email → 409; пароль < 8 → 422), `/api/auth/login` (200; неверный email/пароль/пустой хэш/неактивен → 401 с единым detail), `/api/auth/me` (200; Bearer). `password_hash` не попадает ни в DTO, ни в OpenAPI.
- ✅ **Fail-fast:** `main.py` — при `APP_ENV=prod` и `JWT_SECRET=="change_me"` → `RuntimeError`; в dev старт не блокируется.
- ✅ **Тесты:** +26 (`test_password_hasher` 3, `test_token_service` 7, `test_auth_routes` 13, `test_user_repo_save_password` 3) — **547 passed**, 0 skipped. Baseline до волны — 521 passed.
- ℹ️ `ruff check backend/`: 194 до волны → 193 после (дельта −1: удалён pre-existing W292 в `user_repo.py`, который правился; новых замечаний нет). Alembic-версии исключены из линтера конфигом.
- ℹ️ Вне каркаса (веха 6): UI логина, защита остальных 119 эндпоинтов, изоляция по `user_id`, refresh-токены, роли/permissions, подтверждение email, сброс пароля.

### 08.12.2026 — fix: `decision_links.link_type` — единая enum-конвенция (отдельная задача)

- ✅ **Модель:** `DecisionLinkModel.link_type` (`backend/src/adapters/db/models/decision_link.py`) получила `values_callable=lambda e: [x.value for x in e]` — теперь колонка хранит `.value` члена `DecisionLinkType`, как остальные 12 enum-колонок.
- ✅ **Миграция `d1f3a7c95e42`:** `ALTER TYPE decision_link_type RENAME VALUE` — `SEQUENTIAL`→`sequential`, `PARALLEL`→`parallel`, `NESTED`→`nested`; `down()` обращает список. До миграции репозиторий писал `.value` в UPPER-тип и INSERT падал (`invalid input value for enum decision_link_type: "sequential"`); таблица была пуста, потери данных нет.
- ✅ **Тест:** `test_decision_link_mapping.py` — новый `test_decision_link_column_stores_enum_values_not_names` проверяет `DecisionLinkModel.__table__.c.link_type.type.enums == ["sequential", "parallel", "nested"]`; старый тест закреплял только Python-атрибут и не видел несовместимость с БД.
- ✅ Тесты: 521 passed (было 520), 0 skipped. `ruff check backend/` — 194 ошибки до и после (pre-existing, дельта 0; `alembic/versions` исключён из линтера). Alembic: `upgrade head` → `current` = `d1f3a7c95e42`; метки проверены в dev-БД — только lowercase.

### 08.12.2026 — Волна 1 Гигиены: M1 (чистый домен) + M2 (единая enum-конвенция)

- ✅ **M1:** `PremiseDataField` (`backend/src/domain/value_objects/premise_data.py`) переписан с Pydantic-модели на `@dataclass(frozen=True, slots=True)`; поля и семантика («owner не указан — нет данных») сохранены, поведение DTO не изменилось. `grep pydantic backend/src/domain/` — 0 совпадений.
- ✅ **M2 (модели):** `values_callable=lambda e: [x.value for x in e]` добавлен в 6 колонок: `goals.state`, `decisions.state`, `premises.category`, `actions.state`, `norms.norm_type`, `changes.status`. Имена и значения доменных enum не менялись.
- ✅ **M2 (литералы):** `rule_based_goal_validator.py:118` — сравнение `premise.category.value == "contract"` заменено на `premise.category == PremiseCategory.CONTRACT`. Прочих литералов имён enum против enum-колонок в `backend/` нет (UPPER_CASE-литералы относятся к String-колонкам `tasks.status`/`cross_tasks.status` и не тронуты).
- ✅ **M2 (миграция):** `b7c1e9a4d3f8` — `ALTER TYPE ... RENAME VALUE` для `goal_state`, `decision_state`, `premise_category`, `norm_type` (21 пара имя→значение); `action_state` и `change_status` уже были lowercase — не тронуты (отмечено в комментарии миграции); `down()` обращает список. Проверено: upgrade → downgrade -1 → upgrade, данные (5 goals, 8 premises) сохранились, все 6 `unnest(enum_range(...))` возвращают только lowercase.
- ✅ Тесты: 520 passed, 0 skipped. OpenAPI (`app.openapi()`) до/после — идентичен (контракты не изменились).
- ⚠️ Расхождения с планом волны (для решения владельца): (1) `values_callable` в моделях стало 12, а не 10 — в плане не учтены уже конформные `project_standards.type` и `revision_decisions.decision`, зато не учтён `decision_links.link_type` (не конформен; исправлен отдельной задачей 08.12.2026, миграция `d1f3a7c95e42`); (2) `ruff check backend/` не чист: 194 ошибки на main и 194 после правок (дельта 0) — это pre-existing долг, не связанный с волной.

### 08.12.2026 — docs: правки по сквозному аудиту документации Stream Harness

- ✅ §2: структура подсессий 6.14a/6.14b разведена (итоги: 6.14a — 481, 6.14b — 520 passed).
- ✅ §3: XML снят с вехи 4 — XML-выгрузка по ГОСТ — сторона СОД (решение №11 ТЗ 8.0); в деплой добавлен инвариант «нет публичного контура до Auth».
- ✅ §4: «API.md без раздела RFI» закрыто — добавлен раздел 14 API.md (8 эндпоинтов 6.12c).
- ✅ §6: тесты 520, эндпоинты 119 (сверено с кодом).
- ✅ Счётчики приведены к 520: HANDOFF.md (статус), README.md (корневой).

### 27.10.2026 (сессия 6.14a — слой данных LLM)

- ✅ Домен: `LLMSettings` (только ciphertext + last4), `LLMProvider`, `DataSecurityLevel`; `Project.data_security_level`.
- ✅ Порты: `LLMProviderPort`, `SecretCipherPort`, `LLMSettingsRepository` (+`deactivate_all`).
- ✅ БД: `llm_settings` (PG enum `llm_provider`, JSONB `params`, BYTEA `api_key_encrypted`, CHECK key-pair, partial unique index) + `projects.data_security_level`.
- ✅ Миграция `65999c8dbf97`; идемпотентные `CREATE TYPE` через `DO $$`.
- ✅ `FernetCipher`, `SqlAlchemyLLMSettingsRepository`, `LLMSettingsService` (валидации, активация, `get_api_key`).
- ✅ `cryptography>=43` — прямая зависимость; `LLM_ENCRYPTION_KEY` в настройках.
- ✅ Тесты: +31 (mapping 8, cipher 7, service 11, persist 4, projects 1); pytest — 481 passed.
- ✅ По аудиту: минимум ключа 8 символов, `last4` только при длине > 4; `deactivate_all()` в persist-тесте; копия `params` в `_to_model`.

### 25.10.2026 (сессия 6.12d — UI RFI)

- ✅ `rfiApi.ts` — типы `Rfi`/`RfiCreate`/`RfiUpdate`/`RfiProposal`/`RfiProposalApprove`, словари состояний, `proposalKey`, 8 методов.
- ✅ `useRfis.ts` — 8 хуков; `useUpdateRfi` инвалидирует `["rfis", projectId]` и `["rfi", rfiId]`.
- ✅ Компоненты: `RfiCard` (просрочка по ISO-строкам, связи до 3 + «+N»), `RfiForm` (XOR причины, diff-payload на edit, `maxLength=1000`), `RfiProposalList` (create/escalate, `approving`).
- ✅ `RfiPage` — список, предложения, dialog-форма, delete, локальное скрытие обработанных предложений, `onError` у всех мутаций.
- ✅ `App.tsx` — маршрут `projects/:id/rfis`; `ProjectPage.tsx` — секция «RFI (N)» со словарём состояний.
- ✅ `npm run build` / `npm run lint` — зелёные; pytest — 450 passed.

### 25.10.2026 — docs: реорганизация документации

- ✅ `docs/README.md` — карта документации (4 уровня: Закон / Спеки / Статус / Рабочее).
- ✅ `GIGACODE.md` влит в `AGENTS.md` v1.4 (периметр данных, русский текст, три роли); `GIGACODE.md` — заглушка.
- ✅ `docs/context/AUDIT_PROMPTS.md` → `docs/tools/AUDIT_PROMPTS.md`.
- ✅ `docs/context/README.md` удалён (дубль); полезное перенесено в `docs/README.md`.
- ✅ `docs/tasks/6.12b_plan.md`, `6.12c_plan.md` → `docs/tasks/archive/`.
- ✅ `CONTEXT.md` v2.17 — сокращён (убрана история вех, ссылки на несуществующий `docs/archive/`).
- ✅ `HANDOFF.md` — актуализирован (6.12a/b/c закрыты, следующий шаг — 6.12d).
- ✅ `.gitignore` — добавлены `!docs/README.md`, `!docs/tools/**`; убраны мёртвые исключения.
- ✅ Удалён пустой артефакт `$(python` (0 байт).

### 25.10.2026 — docs: MASTER_PIPELINE (сквозной пайплайн)

- ✅ `docs/context/MASTER_PIPELINE.md` — 7 шагов (загрузка → парсинг → извлечение LLM → связывание → валидация → агент → ревизии).
- ✅ `TASKS.md §3` — 6.13a–d (дельта-подсессии), 6.12e / 6.12f (агент RFI + gip-mcp-gateway).
- ✅ `TASKS.md §4` — known issue (6.13a–d / 6.12f — очередь).

### 25.10.2026 — docs: LLM admin spec (6.14)

- ✅ `ARCHITECTURE.md §7.5` — «LLM-адаптеры и админка» (`RuntimeLLMAdapter`, Fernet, светофор).
- ✅ `DATABASE.md §2.21` — `llm_settings` (`api_key_encrypted` + `api_key_last4`).
- ✅ `RULES.md §12.5.6` — «LLM-настройки и ключи».
- ✅ `TASKS.md §3` — 6.14 (4 подсессии: 6.14a–d).
- ✅ `CONTEXT.md` — §5 (порядок: 6.12d → 6.14a–d → 6.12e) + §7 (принцип 16).

### 24.10.2026 (сессия 6.12c — RFI эндпоинты + DI)

- ✅ `routes/rfis.py` — 8 эндпоинтов: GET/POST /projects/{id}/rfis, GET/PATCH/DELETE /rfis/{id}, GET /projects/{id}/rfis/proposals, POST /projects/{id}/rfis/from-proposal, POST /rfis/{id}/escalate.
- ✅ Порядок: /proposals и /from-proposal ПЕРЕД /{id}.
- ✅ Ошибки: ValueError → 400, IntegrityError → 409, not found → 404.
- ✅ Маппинг: RfiProposalApprove.formulation → title, rationale → description.
- ✅ Регистрация: routes/__init__.py + main.py.
- ✅ 14 тестов роутов (httpx.AsyncClient + ASGITransport).
- ✅ **Итого в проекте: 450 тестов pytest.**

### 24.10.2026 — docs: agent security pattern

- ✅ ARCHITECTURE.md §7.5 — «Слой изоляции агентов (Agent Gateway + MCP)».
- ✅ DOMAIN.md §9.2.1 — «Периметр агента» (проекция данных).
- ✅ RULES.md §12.5 — «Безопасность агентов» (5 подразделов).

### 22.10.2026 (сессия 6.12a — RFI: модель + миграция + DTO + репо)

- ✅ `RfiState` enum (6 значений: open/sent/answered/registered/closed/escalated).
- ✅ TaskModel: +5 колонок (is_rfi, rfi_cause_decision_id, rfi_cause_goal_id, rfi_due_date, rfi_state) + 2 CHECK + 4 partial-индекса.
- ✅ ActionModel: +result_document_id + индекс.
- ✅ DocumentModel: +trigger_action_id + индекс.
- ✅ Domain Task: +5 полей (is_rfi, rfi_cause_*, rfi_due_date, rfi_state).
- ✅ Domain Action: +result_document_id.
- ✅ Domain Document: +trigger_action_id.
- ✅ DTO: rfi.py (RfiBase, RfiCreate, RfiUpdate, RfiRead).
- ✅ TaskRepository: _to_domain/_to_model + 5 полей + _fetch_premise_ids placeholder.
- ✅ ActionRepository: +result_document_id.
- ✅ DocumentRepository: +trigger_action_id.
- ✅ Миграция: `c0a9ff2f6038` (upgrade + downgrade OK).
- ✅ 12 тестов: test_task_rfi_mapping (5), test_action_document_mapping (4), test_rfi_repository_persist_end_to_end (3).
- ✅ **Итого в проекте: 404 теста pytest.** Ruff чисто по новым файлам.

### 22.10.2026 (сессия 6.11e — UI вехи 3)

- ✅ 4 API-клиента: decisionApi.ts (7 методов), normApi.ts (5), decisionLinkApi.ts (5), decisionNormApi.ts (4).
- ✅ 3 хука: useDecisions.ts (7 хуков), useNorms.ts (5), useDecisionLinks.ts (5).
- ✅ 7 компонентов: DecisionCard, DecisionForm, DecisionProposalList, NormCard, NormForm, DecisionLinkCard, DecisionLinkForm.
- ✅ 3 страницы: DecisionsPage (с блоком предложений), NormsPage (CRUD), DecisionLinkPage (CRUD).
- ✅ Роутинг: App.tsx (+3 маршрута), ProjectPage.tsx (секция «Решения» через useDecisions).
- ✅ `npm run build` — без ошибок.
- **Веха 3 закрыта: 6.11a → 6.11b → 6.11c → 6.11d → 6.11e.**

### 22.10.2026 (сессия 6.11d — эндпоинты вехи 3)

- ✅ 4 роутера: decisions.py (7), norms.py (5), decision_links.py (5), decision_norms.py (4).
- ✅ 21 эндпоинт: CRUD + proposals/from-proposal + связи + link/unlink.
- ✅ Ошибки: ValueError → 400, IntegrityError → 409, not found → 404.
- ✅ Порядок: /proposals и /from-proposal ПЕРЕД /{id}.
- ✅ DTO: DecisionProposalApprove (без state, по образцу GoalProposalApprove).
- ✅ API.md обновлён (v1.1): +4 раздела, 60 эндпоинтов + системные.
- ✅ 26 тестов роутов (httpx.AsyncClient + ASGITransport).
- ✅ **Итого в проекте: 392 теста pytest.** Ruff чисто. Миграций нет.

### 22.10.2026 (сессия 6.11c — сервисы вехи 3)

- ✅ 5 сервисов: DecisionService, NormService, DecisionLinkService, DecisionNormService, DecisionProposalService.
- ✅ Домен: `DecisionProposal` entity (эфемерная, uuid5-ids для UI).
- ✅ DTO: `DecisionProposal` в decision.py.
- ✅ Порт: `NormRepository.get_by_code` + реализация в SqlAlchemyNormRepository.
- ✅ DI: DecisionServiceDep, NormServiceDep, DecisionLinkServiceDep, DecisionNormServiceDep, DecisionProposalServiceDep.
- ✅ repositories/__init__.py — экспорт 4 репозиториев 6.11a/b (не были экспортированы).
- ✅ DecisionNormService — дополнение к §6 спеки (DOMAIN.md §7.2), по образцу DocumentLinkService.
- ✅ 56 unit-тестов (AsyncMock, pytest-asyncio).
- ✅ **Итого в проекте: 366 тестов pytest.** Ruff по новым файлам чисто.

### 20.10.2026 (Веха 2 — Action + Task adaptation)

- ✅ 6.10a: Action model + migration `f9eba6941cdf`. Коммит `953b558`.
- ✅ 6.10b: Task.is_complex. Коммит `f5a527d`.
- ✅ 6.10c: ActionService + TaskService + 10 тестов. Коммит `07ea2c3`.
- ✅ 6.10d: Action endpoints + 7 тестов. Коммит `ddnf57c`.
- ✅ 6.10e: Action UI (ActionsPage, ActionCard, ActionForm) + ProjectPage integration. Коммит `4b1a50d`.
- ✅ 288 passed. Веха 2 закрыта.

### 20.10.2026 (сессия 6.8f — Result + ProjectStandard)

- ✅ `ProjectStandardType` enum (deadline, composition, format).
- ✅ Domain entities: Result, ProjectStandard.
- ✅ Порты: ResultRepository, ProjectStandardRepository.
- ✅ SQLAlchemy-модели: ResultModel, ResultGoalModel, ProjectStandardModel, StandardGoalModel.
- ✅ DTO: ResultCreate/Read/Update, ProjectStandardCreate/Read/Update.
- ✅ Репозитории: SqlAlchemyResultRepository, SqlAlchemyProjectStandardRepository.
- ✅ Миграция `b8f3a1c2d9e0` (4 таблицы + enum + 4 индекса).
- ✅ 16 файлов, +643 строки. Коммит `9c98717`.
- ⏳ Alembic upgrade head (БД недоступна).

### 20.10.2026 (сессия 6.8g — ResultService + ProjectStandardService)

- ✅ ResultService — CRUD + валидация formulation.
- ✅ ProjectStandardService — CRUD + валидация existence.
- ✅ 15 unit-тестов (AsyncMock, pytest-asyncio).
- ✅ 5 файлов, +441 строки. Коммит `5e0a7c9`.
- ✅ 240 тестов pytest (225 + 15). Ruff чисто.

### 20.10.2026 (сессия 6.8i — эндпоинты Result + ProjectStandard)

- ✅ Result + ProjectStandard CRUD-эндпоинты.
- ✅ Тесты роутов (httpx.AsyncClient + ASGITransport).
- ✅ Коммит `19d37c7`.

### 20.10.2026 (сессия 6.8j-1 — UI Result + ProjectStandard)

- ✅ ResultPage, ProjectStandardPage — страницы CRUD.
- ✅ ResultCard, ProjectStandardCard — карточки.
- ✅ ResultForm, ProjectStandardForm — формы.
- ✅ ResultGoalsPanel, StandardGoalsPanel — панели связей с целями.
- ✅ API-клиенты + хуки.
- ✅ Коммит `1d57292`.

### 20.10.2026 (сессия 6.8j-2 — UI Revisions)

- ✅ RevisionsPage — страница ревизий.
- ✅ RevisionCard — карточка ревизии.
- ✅ RevisionForm — форма создания ревизии.
- ✅ RevisionDiffPanel — просмотр diff между версиями.
- ✅ API-клиенты + хуки.
- ✅ Коммит `65f943b`.

### 20.10.2026 (сессия 6.10e — UI для Action)

- ✅ `actionApi.ts` — типы + 6 API-методов.
- ✅ `useActions.ts` — 6 хуков (useActions, useAction, useActionsByTask, useCreateAction, useUpdateAction, useDeleteAction).
- ✅ `ActionCard.tsx` — карточка с state-бейджами.
- ✅ `ActionForm.tsx` — форма (formulation, measurable_result, deadline, state).
- ✅ `ActionsPage.tsx` — CRUD-страница с фильтрацией по `?task=...`.
- ✅ `App.tsx` — роут `/projects/:id/actions`.
- ✅ `ProjectPage.tsx` — секция "Действия" со счётчиком.
- ✅ Frontend build успешен. Коммит `4b1a50d`.

### 20.10.2026 (сессия 6.8f-2 — source_goal_id в Premise)

- ✅ PremiseModel: source_goal_id FK → goals, ondelete SET NULL.
- ✅ Premise entity: source_goal_id: UUID | None.
- ✅ DTO: PremiseSchema/Update/Read — source_goal_id.
- ✅ PremiseRepository: mapping _to_domain/_to_model.
- ✅ Миграция `8fc3a69b4247` (upgrade + downgrade).
- ✅ 6 файлов, +49 строк. Коммит `481e6e5`.
- ✅ 240 тестов pytest. Ruff чисто.

### 22.10.2026 (сессия 6.11b — Norm + DecisionLink + DecisionNorm)

- ✅ `NormType` enum (5 значений: gost, snip, npa, xml_schema, other).
- ✅ `DecisionLinkType` enum (3 значения: sequential, parallel, nested).
- ✅ Domain: `Norm`, `DecisionLink` entities.
- ✅ SQLAlchemy-модели: `NormModel`, `DecisionLinkModel`, `DecisionNormModel`.
- ✅ Таблицы: `norms`, `decision_links`, `decision_norms`.
- ✅ Порты: `NormRepository`, `DecisionLinkRepository`, `DecisionNormRepository`.
- ✅ Репозитории: `SqlAlchemyNormRepository`, `SqlAlchemyDecisionLinkRepository`, `SqlAlchemyDecisionNormRepository`.
- ✅ DTO: `NormBase/Create/Update/Read`, `DecisionLinkBase/Create/Read`.
- ✅ Миграция: `c52a3c176d47` (upgrade + downgrade OK).
- ✅ 12 smoke-тестов (mapping, enums, link/unlink, idempotency).
- ✅ **Итого в проекте: 310 тестов pytest.**

### 22.10.2026 (сессия 6.11a — Decision model + migration + ports + repo)

- ✅ Домен: `Decision` entity, `DecisionState` enum (5 значений).
- ✅ Модели: `DecisionModel`, `DecisionGoalModel`, `DecisionPremiseModel`.
- ✅ Таблицы: `decisions`, `decision_goals`, `decision_premises`.
- ✅ Колонка: `tasks.decision_id` (FK SET NULL) + индекс.
- ✅ Порт: `DecisionRepository`.
- ✅ Репозиторий: `SqlAlchemyDecisionRepository` (с _fetch_goal/premise_ids).
- ✅ DTO: `DecisionBase`, `DecisionCreate`, `DecisionUpdate`, `DecisionRead`.
- ✅ Миграция: `8aad8fd713f0`.
- ✅ Тесты: 10 smoke-тестов (mapping, M:N, task.decision_id).
- ✅ **Итого в проекте: 298 тестов pytest.**

### 19.10.2026 (сессия 6.8d — UI вехи 1)

- ✅ 6.8d закрыт (UI вехи 1 восстановлен).
- ✅ goalApi.ts — +3 типа DTO, +3 метода (validateGoal, getSimilarityMatrix, run3Times).
- ✅ useGoals.ts — +3 хука (useValidateGoal, useSimilarityMatrix, useRun3Times).
- ✅ PremiseCard.tsx — owner-бейджи в data.
- ✅ PremiseForm.tsx — data + schema_ textarea (JSON parsing с валидацией).
- ✅ GoalCard.tsx — verification_status бейдж + кнопка «Проверить» + evidence popup.
- ✅ GoalForm.tsx — schema_ textarea + readonly verification_status.
- ✅ SimilarityMatrixPanel.tsx — новый компонент (список связей from_section ↔ to_section).
- ✅ ProtocolSummaryPanel.tsx — новый компонент (кнопка запуска + unanimous/majority/split).
- ✅ GoalsPage.tsx — встроены блоки матрицы и протокола.
- ✅ Frontend build успешен, TypeScript — без ошибок.

- ✅ 6.8b-1: `GoalValidatorService` (правила 1–6) + `ValidationResult` + `PremiseDataField` в домене + фикс Rule 4/5. Коммиты `130c334`, `fe894d0`.
- ✅ 6.8b-2: `SimilarityMatrixService` — 10 связей. Коммит `21880b7`.
- ✅ 6.8b-3: рефактор `GoalValidatorService` → ABC + `RuleBasedGoalValidator`; `ProposalProtocolService` (unanimous/majority/split). Коммиты `964579d`, `411932f`.
- ✅ 219 passed, ruff чисто. 6.8b закрыт.
- 🔄 Переход на 6.8c (эндпоинты).

### 18.10.2026 (сессия 6.7 — онтология + спека)

- ✅ Онтология обновлена (8 вставок в DOMAIN.md, 8 в Дорожную карту 7.0).
- ✅ Создан `docs/specs/spec_week_1.md` — финальная (15 подразделов).
- ✅ Добавлены: `verification_status`, `owner`, агент-валидатор, матрица смежников, протокол 2–3 прогонов, 3 эндпоинта.
- ✅ Спека готова к кодингу. Код не начат.
- 🔄 Переход на 6.8a (модель БД).

### 16.10.2026 (веха 1d — DI + эндпоинты + тесты роутов)

- ✅ DI: `dependencies.py` — PremiseServiceDep, GoalServiceDep, GoalProposalServiceDep.
- ✅ Роуты: `premises.py` (5 эндпоинтов CRUD) + `goals.py` (7 эндпоинтов: CRUD + proposals + from-proposal).
- ✅ 17 тестов роутов: `test_premises_routes.py` (7) + `test_goals_routes.py` (10).
- ✅ httpx.AsyncClient + ASGITransport — обход проблемы FastAPI 0.143.x + TestClient.
- ✅ Все 187 тестов pytest проходят (170 старых + 17 новых).
- ✅ `AGENTS.md` обновлён: правила для тестов роутов и «не удалять тесты».
- ✅ Ветка `feat/week-1d-di-routes` запушена.

### 17.10.2026 (сессия 6.5)

- ✅ Загрузка исходников (drop zone → файл → БД).
- ✅ Канвас (React Flow): вводные, цели, связи.
- ✅ Удаление: связей, целей, вводных (с подтверждением).
- ✅ Правила вывода из вводных (4 правила).
- ✅ 187 тестов backend (зелёные).
- ✅ Frontend build успешен.
- ✅ Веха 1 закрыта.

### 17.10.2026 (сессия 6.7: fix canvas edge)

- ✅ Fix: persist premise_ids в GET/PATCH Goal (canvas edge bug).
- ✅ `goal.py` — добавлена `premise_links` relationship.
- ✅ `goal_premise.py` — добавлен `goal` back_populates.
- ✅ `goal_repository.py` — `_to_domain` без staticmethod, `_fetch_premise_ids`, `get_by_id`, `list_by_project`, `save` (перечитывание premise_ids напрямую из goal_premises).
- ✅ Alembic миграция `de7ac71d9ae0` (пустая, ORM-level relationship).
- ✅ Integration-тест `test_goal_premise_ids_persist_end_to_end` (httpx.AsyncClient + реальная БД).
- ✅ 193 теста pytest (зелёные).
- ✅ Ветка `fix/canvas-approve-refetch`.

### 18.10.2026 (сессия 6.8a — verification_status + PremiseDataField)

- ✅ `VerificationStatus(StrEnum)` — CONFIRMED, NOT_CONFIRMED, REQUIRES_CHECK, NO_DATA.
- ✅ Goal entity: поле `verification_status` (после state, default REQUIRES_CHECK).
- ✅ GoalModel: колонка + индекс `idx_goals_verification_status`.
- ✅ GoalRepository: mapping `_to_domain` / `_to_model` (с защитой от None).
- ✅ DTO: `GoalSchema` + `GoalProposal` — verification_status; `GoalUpdate` — не трогать.
- ✅ `PremiseDataField` — типизированное поле data с owner/source + field_validator (coerce plain values).
- ✅ Миграция `cd056578f798` (upgrade + downgrade).
- ✅ Тесты: test_goal_mapping.py, test_goals_routes.py — обновлены моки.
- ✅ 192 passed (1 integration test требует запущенный PostgreSQL).
- ⏳ Переход на 6.8b (сервисы).

### 18.10.2026 (сессия 6.9, шаг 1, итерация 9)

- ✅ Жёсткая структура графа: 2 корня + разделы.
- ✅ IDs детерминированы: `goal-pd`, `goal-rd`, `ar-pd`, `ar-rd`…
- ✅ Nodes и edges используют **одинаковые** IDs — линии видны.
- ✅ 10 узлов: goal-pd, goal-rd + 4×2 раздела.
- ✅ 12 связей: 4 (goal-pd→x-pd) + 4 (goal-rd→x-rd) + 4 (x-pd→x-rd).
- ✅ Парсер: regex `/^[А-ЯA-Z]{2,6}$/` — только аббревиатуры.
- ✅ Fallback: если «Разделы:» не найден → ["АР", "КР", "ВК", "ЭОМ"].

### 18.10.2026 (сессия 6.9, шаг 1, итерация 8)

- ✅ Мок-договор — чистый текст (без инструкций в коде).
- ✅ Кнопка «Мок-договор» — вставляет готовый текст в textarea.
- ✅ `data-gramm="false"` — Grammarly не мешает.
- ✅ `onPaste={() => {}}` — не блокирует Ctrl+V.
- ✅ Парсер: regex `/^[А-ЯA-Z]{2,6}$/` — только аббревиатуры.

### 18.10.2026 (сессия 6.9, шаг 1, итерация 7)

- ✅ Парсер договора: regex-извлечение ПД/РД + разделов из текста.
- ✅ Динамический граф: узлы и связи строятся из парсенных данных.
- ✅ UI: textarea с мок-текстом, кнопки «Загрузить договор» / «Построить» / «Сброс».
- ✅ Цвета: ПД — синий бейдж, РД — оранжевый бейдж.
- ✅ 369 строк (было 37).

### 18.10.2026 (сессия 6.9, шаг 1, итерация 6)

- ✅ CanvasDemoPage.tsx — минимальный граф с React Flow.
- ✅ 8 узлов: «Сдать ПД», «Сдать РД», АР/КР/ВК × ПД/РД.
- ✅ 9 связей: 6 чёрных (Сдать → АР/КР/ВК) + 3 красных пунктирных (ПД → РД).
- ✅ `GoalGraph` — чистый компонент без Layout.
- ✅ `markerEnd: MarkerType.ArrowClosed` — стрелки видны.
- ✅ `fitView` + контейнер 600px.
- ✅ Frontend build успешен.

### 17.10.2026 (сессия 6.4)

- ✅ Веха 1 — не работает end-to-end.
- Решение: не чинить — пересобрать UI.
- 19 веток — смержены, удалены.
- AGENTS.md — правило «мержить после подсессии».
- Новый UX: канвас.

### 16.10.2026 (сессия 6.1)

- ✅ Уточнение онтологии ядра.
- ✅ Второй столп: «Система знает вводные → предлагает → ГИП утверждает».
- ✅ Формула ядра: трёхэлементная (вводные + логика + механизм вывода).
- ✅ Механизм вывода двухуровневый: правила (вехи 1–5) + LLM (веха 6).
- ✅ ГИП — редактор, не «кнопка ок».
- ✅ DOMAIN.md обновлён до v1.1.
- ✅ HANDOFF.md обновлён.
- ✅ CONTEXT.md обновлён до v2.1.
- ✅ TASKS.md обновлён до v2.1.
- 🔄 Написание дорожной карты 7.0.
- 🔄 Написание дорожной карты 7.0.

### 16.10.2026 (сессия 6.0)

- ✅ Пересборка ядра продукта.
- ✅ Создан `docs/context/DOMAIN.md` v1.0 — онтология.
- ✅ Формула: вводные + логика = структура управления проектом.
- ✅ Отменены: «6 шаблонов документов», «Реестры», «вкладки как папки».
- ✅ Ветка `feat/entity-type-templates-domain` — в паузе.
- ✅ CONTEXT.md обновлён до v2.0.
- ✅ TASKS.md обновлён до v2.0.
- 🔄 Дорожная карта и ТЗ — будут пересобраны.

### 16.10.2026 (сессия 5.4e)

- ✅ Роутинг версий/связей + кнопки на форме.
- ✅ 2 маршрута в App.tsx.

### 16.10.2026 (сессия 5.4d)

- ✅ DocumentLinksPage + LinkCard + LinkForm.

### 16.10.2026 (сессия 5.4c)

- ✅ DocumentVersionsPage + VersionCard + VersionForm.

### 16.10.2026 (сессия 5.4b-3)

- ✅ Роутинг + секция «Документы» в ProjectPage.

### 16.10.2026 (сессия 5.4b-2)

- ✅ DocumentConstructorPage.

### 16.10.2026 (сессия 5.4b-1)

- ✅ DocumentsPage + DocumentCard.

### 16.10.2026 (сессия 5.4a)

- ✅ 4 API-клиента + 4 хуковых файла + enum-файл.
- ✅ 22 хука.

### 15.10.2026 (сессия 5.2f-2)

- ✅ unit-тесты DocumentVersionService + DocumentLinkService (26 тестов).
- ✅ 122 теста pytest. Уровень 1.5 backend закрыт полностью.

### 15.10.2026 (сессия 5.2f-1)

- ✅ unit-тесты DocumentTypeService + DocumentService (23 теста).
- ✅ 96 тестов pytest.

### 14.10.2026 (сессия 5.2e-3)

- ✅ Регистрация роутеров в main.py.
- ✅ 39 эндпоинтов.

### 14.10.2026 (сессия 5.2e-2)

- ✅ 4 роутера: 22 эндпоинта.

### 14.10.2026 (сессия 5.2e-1)

- ✅ DI-инфраструктура для ГОСТ-документов.

### 14.10.2026 (сессия 5.2d)

- ✅ 4 сервиса для ГОСТ-документов.

### 14.10.2026 (сессия 5.2c-2)

- ✅ 8 smoke-тестов маппинга.

### 14.10.2026 (сессия 5.2c-1)

- ✅ 4 SQLAlchemy-репозитория.

### 14.10.2026 (сессия 5.2b)

- ✅ 4 DTO-файла (13 Pydantic-классов).

### 14.10.2026 (сессия 5.2a)

- ✅ 4 порта репозиториев.

### 13.10.2026 (сессия 5.1)

- ✅ Домен + модели + миграция для ГОСТ-документов.
- ✅ 4 новые таблицы.

### 13.10.2026 (сессия 5)

- ✅ AGENTS.md: правило авто-синхронизации контекста.
- ✅ Создан HANDOFF.md.

### 12.10.2026 (сессия 4)

- ✅ Уровень 1 UI закрыт.

### 11.10.2026

- ✅ Дорожная карта 6.4 — обновлён раздел 15.
- ✅ ТЗ 4.4 — обновлены разделы 1.4, 1.5, 2.5, 2.6, 12, 15.
- ✅ `.gitignore` — исключение для `docs/context/`.
- ✅ `CONTEXT.md` — создан.

### 10.10.2026

- ✅ Уровень 1 backend: EntityType + Entity (26 тестов).

### 09.10.2026

- ✅ Уровень 1: миграция `78ada0d52056`.

### 08.10.2026

- ✅ Этап 1 закрыт.
- ✅ 39 тестов.

### 07.10.2026

- ✅ initial 7 tables (миграция f9f9bed0be0f).

## 6. Метрики проекта

| Метрика | Значение | Цель |
|---------|----------|------|
| Тесты pytest (backend) | 2052 passed (17.12.2026, `feat/rfi-suggestion`: 2040 → 2052 = +12: 6 в `test_rfi_proposal_service.py`, 5 в `test_rfis_routes.py`, 1 сквозной в `test_rfi_proposal_dedup_end_to_end.py`; 0 failed, 0 errors, 3:31. Ранее: 1931 passed — правки по вердикту аудита refresh-httponly) | — |
| `ruff check backend/` | 23 (baseline 23; в изменённых файлах чистого старта — 0) | 0 |
| Тесты (frontend) | 0 | — (UI сброшен) |
| Таблиц в БД | 55 = 53 прикладных + `alembic_version` + `alembic_seed_sections` (15.12.2026, сверено с живой базой; правки по аудиту Г11: +1 — `spine_assignment`) | — |
| `sa.Enum`-колонок с `values_callable` | 18 из 18 (09.12.2026: +5 enum шага 5.2); 15.12.2026 добавлены ещё 2 колонки (`spine_assignment.kind`/`outcome`) — обе с `values_callable` | — |
| Эндпоинтов API | +9 операций шага 5.3 (3 pull + 5 чтения + health; OpenAPI — пересчитать при приёмке) | — |
| Клиентов | 0 | 1 пилот |
| MRR | 0 ₽ | 5 000 ₽ |
| `docs/context/` готовность | 9/9 файлов + `docs/README.md` | 9/9 |
| UI Уровня 1 | 100% | — |
| UI Уровня 1.5 | 100% | — |
| Портов репозиториев | 42 (сверено `grep` 10.12.2026; R1.4: +1 — `ProjectMemberSectionRepository`) | — |
| Репозиториев SQLAlchemy | 42 (10.12.2026; R1.4: +1 — `SqlAlchemyProjectMemberSectionRepository`) | — |
| Сервисов | 24 (10.12.2026; R1.4: +1 — `ProjectMemberService`; гейт П-1: +1 — `ProjectService`) | — |
| API-клиентов | 12 (+`rfiAgentApi`) | — |
| Хуков TanStack Query | 56 (+3: `useRfiAgent*`) | — |
| **DOMAIN.md** | **v1.1** | — |
| **Таблиц в БД** | **41 = 40 прикладных + alembic_version (сверено с DATABASE.md §2, 09.12.2026)** | — |
| **React Flow страницы** | **3** (canvas-demo, timeline-demo, skeleton-demo) | — |
| **Новых сущностей (Goal/Decision/Action/Norm/RFI)** | **2** | **5** |
| **Агентов** | **1** (`rfi_agent`, шаг 4.2) | **5** |
| **UI вехи 3** | **100%** | — |
| **Веха 4 6.12a–e** | **ЗАКРЫТЫ**; **6.12f** — код готов 09.12.2026, приёмка в работе (install + docker) | — |
| **Веха 5, шаг 5.1** | **код готов 09.12.2026** (7 таблиц, 8 enum, +15 тестов); шаг 5.2 — следующий | — |

---

## 7. Как обновлять этот файл

**Правила:**

1. **Перед новым чатом с ИИ** — проверь актуальность.
2. **После завершения крупной задачи** — перенеси её из «В работе» в «Сделано».
3. **Каждый день работы** — добавь запись в «Журнал» (1-2 строки).
4. **Раз в неделю** — проверь блокеры и метрики.
5. **Не удаляй старые записи** из журнала — это история.

**Формат даты:** `DD.MM.YYYY`.

**Документация:** карта — `docs/README.md`; промпты аудита — `docs/tools/AUDIT_PROMPTS.md`; закрытые планы — `docs/tasks/archive/`.

**Порядок разделов (не меняй):**

1. Что сделано (Done)
2. В работе (In Progress)
3. Дальше (Next)
4. Блокеры (Blockers)
5. Журнал (Changelog)
6. Метрики проекта
7. Как обновлять этот файл

---

**Конец TASKS.md v2.10.**

### Приём конверта К4/К5 ред. 2.7 — 13.12.2026 (ветка `feat/spine-k4-k5-new-contract`)

| ✅ | Сделано | Ветка / коммиты |
|---|---|---|
| ✅ | Приёмник ГИП читает схемы К4/К5 ред. 2.7: `summary`, `cycles[]`, `not_implemented[]` (Г-1, Г-2, Г-3, Г-4); сводка и строки циклов сохранены в снимке и отдаются в `StageProgressRead` (Г-5) | `feat/spine-k4-k5-new-contract` |
| ✅ | К5: объявленные `number`/`set_status`/`increments[]`, `remarks[].is_open` (Г-6, Г-7); счётчик «на согласовании» в панели (Г-8) | там же |
| ✅ | К4: приближение (`approximation: true`) показано рядом с числом, таблица циклов в панели (Г-9) | там же |
| ✅ | Тесты: `backend/tests/test_new_contract_k4_k5.py` (полный / частичный / пустой конверт, старые и неизвестные поля) | там же |

Записка: `C:\Users\abelo\Stream Harness\_analysis\gip_new_contract.md`.
Миграций нет (`summary`/`cycles` — в существующей JSONB `stage_progress.raw`).

### Планирование исполнителей по разделам — 16.12.2026 (ветка `feat/executors-planning`)

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

| ✅ | Сделано | Где |
|---|---|---|
| ✅ | Расчёт количества исполнителей: `ceil((V_total − V_accepted) / (рабочие дни К2 × 8 ч))`; нехватка данных — `not_available` с причиной (`no_contract_dates`/`no_volume`/`deadline_expired`), а не ноль | `domain/services/executor_demand_service.py`, `domain/value_objects/executor_demand.py` |
| ✅ | Объяснение формулы подстановкой (`explanation`) в карточке и в ответе API | там же, `explain_demand` |
| ✅ | Руководитель раздела видит **свой** раздел (дисциплины `project_member_sections`), ГИП — все; остальные — `403` | `domain/services/section_executor_plan_service.py` |
| ✅ | Решение «свои силы / субподряд» с валидацией `sum ≤ объём` (домен → `409`, БД → CHECK) | `routes/executor_plans.py` (`PUT`) |
| ✅ | История решений с автором и временем, append-only, по образцу `task_status_history` | `section_executor_plan_history` |
| ✅ | Тесты: формула (19 кейсов), сервис (12), роуты (9) — включая отказы `403/404/409/422` и «ничего не записано при отказе» | `backend/tests/test_executor_demand_calc.py`, `test_section_executor_plan_service.py`, `test_executor_plan_routes.py` |
| ✅ | Доки: API §25 (формула и контракт), DATABASE §2.46 (таблицы и ограничения) | `docs/context/API.md`, `docs/context/DATABASE.md` |

Миграция — только файлом: `backend/alembic/versions/c7d3e5f9a1b2_section_executor_plans.py`
(revision `c7d3e5f9a1b2`, revises `e4b7c1a9d2f6`); базы не пересоздавались,
накат — отдельным шагом (`alembic upgrade head` из `backend/`).

Записка: `C:\Users\abelo\Stream Harness\_analysis\gip_executors_planning.md`.

---

### Фронтенд-редизайн: шаги 1–8 Спеки, ветка `feat/frontend-design-system` — 17–18.12.2026 (НА ПРИЁМКЕ)

Основание: `docs/ТЗ_Фронтенд_ред0.2.md` и `docs/specs/FRONTEND_SPEC_ред0.2.md`
(отчёт `docs/audit/2026-12-17-frontend-tz-spec.md`); подняты до ред. 1.0 шагом 8.

| ✅ | Сделано | Где |
|---|---|---|
| ✅ | Шаги 1–2 (17.12.2026): токены §2, маппинг §3.1, Tailwind 3.4, Geist, `lang="ru"`, title, словарь ролей; исправления по ревью — color-mix для alpha-утилит, `--radius-md`, easing | `18cbc0e`, `5a1320f`, `6936148` (доки); `frontend/src/index.css`, `tailwind.config.js`, `main.tsx`, `index.html`, `api/authDictionary.ts` |
| ✅ | Шаг 3 (17.12.2026): примитивы под v3.4 (`053f841`), новые skeleton/toast/меню/overlay/tabs/sheet/form (`19dff15`), правки по ревью (`bebd50b`); `cn` → `@/lib/utils` | `frontend/src/components/ui/*` |
| ✅ | Шаг 4 (17.12.2026): оболочка — хедер 48px, `ProjectSectionNav`, skip-link, live-регион, `NotFoundPage` + catch-all, провайдеры (`cc17630`); фокус на тёмном хедере `--c-accent-on-header`, роль на `<md`, скролл ленты (`37c948c`, доки `71a7166`) | `Layout.tsx`, `App.tsx` |
| ✅ | Шаг 5 (17.12.2026): паттерн-слой (`StatusBadge`, `EmptyState`, `ErrorState`, `RegistrySkeleton`, `CardSkeleton`, `ToastHost/useToast`, `ConfirmDialog`, `lib/permissions.ts`, `lib/apiError.ts`) + проекты/хаб/вводные/цели/действия/RFI (`fc2c31a`, `b7a35b2`, `cdcb6ea`, `b4bd368`, `0488f45`, `838acb1`). Ревью `frontend-step5-review.md` — «частично» (M1–M11); исправления: `3e8fc02` (роли, подтверждения, контраст, 403/404), `3d5ab32` (греп-гейт, тоны, хуки), `2b68440` (формы на RHF+zod), `ce1d8b1` (OBSERVER: протокол/статус задач). Повторное ревью `frontend-step5-fix-review.md` — M1–M11 закрыты, остатки R1/R2 закрыты последним коммитом | `frontend/src/**`, `frontend/src/lib/validation/*` |
| ✅ | Шаг 6 (18.12.2026, 10 коммитов): документы (`ec472d8`), ревизии (`069eb43`), конструктор документа (`9e6e4d1`), решения (`b375821`), нормы/результаты/стандарты (`1458307`), матрица/импорт/исходники (`9425fde`), сущности (`806008d`), релиз-этап/спайн (`1214d73`), админка/вход (`16e5207`), канвас/таймлайн (`f3fbd92`) | `frontend/src/pages/**`, `components/**` |
| ✅ | Шаг 7 (18.12.2026): демо-маршруты за `VITE_ENABLE_DEMO_ROUTES` (только строкой `"true"`), `frontend/.env.example` со значением `false`; `af31b3c` | `frontend/src/App.tsx`, `frontend/.env.example` |
| ✅ | Шаг 8 (18.12.2026): `docs/ТЗ_Фронтенд_ред1.0.md`, `docs/specs/FRONTEND_SPEC_ред1.0.md`, `docs/UX_GUIDE.md`; пометки «Заменено ред. 1.0» в 0.2; версии стека в `AGENTS.md`/`ARCHITECTURE.md`/`CONTEXT.md`; синхронизация `TASKS.md`/`README.md`; «Дополнение по реализации» в отчёте | `docs/**`, `AGENTS.md`; коммит шага 8 |
| ✅ | Проверки на `af31b3c` (18.12.2026): `npm run build` — успешно (чанк `index-*.js` 1 720 КБ — предупреждение Vite > 500 КБ остаётся, ленивые маршруты не внедрены); `npm test` — 10/10; `npm run lint` — 0 ошибок, 12 предупреждений; греп-гейт §3.2.2 — совпадения только в `CanvasDemoPage.tsx` (13), `SkeletonDemoPage.tsx` (29), `TimelineDemoPage.tsx` (14) | — |

Статус: пакет **на приёмке**; пуш и мерж в `main` **не выполнялись**.
Открытые пункты: ленивые маршруты/бюджет чанка (Спека §8.1);
`shadcn`/`cn` в `dependencies` (Р-12); тёмная тема (В-6);
браузерный прогон чек-листа §10 не выполнялся (статическая проверка).
Worklog: `C:\Users\abelo\Stream Harness\frontend-step8-worklog.md`.

---

### MPI wave 0: G-B01/G-B02 — светофор данных и журнал LLM — 21.12.2026 (ветка `fix/mpi-wave0-gip`, на приёмке)

Основание: план MPI, пакеты P0 G-B01/G-B02 (FR-13/152-ФЗ, FR-9/FR-24);
ревью `_analysis/mpi_wave0_review.md` (MAJOR-1/2, MINOR-4/5/7).

| ✅ | Сделано | Где / коммит |
|---|---|---|
| ✅ | **G-B01 — fail-closed светофор данных.** `evaluate_llm_call_policy`: уровень только `DataSecurityLevel` (NULL/неизвестный → `unknown_classification`); локальный контур (петлевой хост или `LLM_LOCAL_ALLOWED_HOSTS`) — `red` только `qwen`, `yellow`/`green` любой локальный провайдер; внешний — только `green` + https + хост из `LLM_EXTERNAL_ALLOWED_HOSTS` (пустой allowlist = запрет). `placement` (`local`/`external`) явный или из endpoint; расхождение/неизвестность/невалидный endpoint → отказ. Отказ — до ключа/адаптера/сети | `backend/src/domain/services/llm_data_security_policy.py`, `runtime.py`; `4a4083f` |
| ✅ | **G-B01 — схема:** `llm_settings.placement` (PG enum `llm_provider_placement`), `projects.data_security_level` nullable без default, существующие `green` → NULL (fail-closed; нужен бэкап/переклассификация до наката — см. DATABASE §2.1) | миграция `8f2a4c6d1b90` |
| ✅ | **G-B02 — журнал `LLMCallLog`:** таблица `llm_call_logs` (PG enum `llm_call_status`: `success`/`error`/`denied`/`stopped`; `llm_call_cost_status`: `known`/`unknown`), append-only, только метаданные без сырых prompt/ответа/ключей/текста ошибок; запись на каждую попытку в `finally` `RuntimeLLMAdapter.generate`, отдельной сессией с commit; сбой записи на успехе → `call_log_write_error` (успех не отдаётся) | `domain/entities/llm_call_log.py`, `adapters/db/models/llm_call_log.py`, `repositories/llm_call_log_repository.py`, `bootstrap.persist_llm_call_log`; миграция `b7c1d2e3f4a5`; `a3b7bde` |
| ✅ | **G-B02 — MAJOR-1 (ревью):** реальный `usage` ответа провайдера разбирается в `OpenAICompatibleAdapter.generate` (`prompt_tokens`/`completion_tokens`/`total_tokens`, необязательные; отсутствует/частичный/невалидный → `None`) и возвращается `LLMResult`; `QwenAdapter` наследует. Runtime пишет токены в журнал и считает `cost_est`/`cost_status` по `LLM_PRICE_TABLE`. Стоимость считается отдельно от токенов: нет usage → отсутствующие токены NULL (частичный usage → пришедшие поля записаны, `total_tokens` выводится из `input_tokens + output_tokens` при обоих известных); нет тарифа/цены → `cost_est=NULL`, `cost_status=unknown`, токены остаются записанными (не 0 как факт) | `adapters/llm/openai_compatible.py`, `adapters/llm/runtime.py`, `domain/ports/llm_provider.py` (`LLMResult`) |
| ✅ | **G-B02 — MINOR-5 (ревью):** молчаливый пропуск журнала убран. `RuntimeLLMAdapter(..., allow_no_journal: bool = False)`; без recorder и без явного флага вызов падает `LLMProviderError(code='call_log_not_configured')` до обращения к провайдеру. Тестовый режим — только `allow_no_journal=True`; `bootstrap` всегда передаёт `persist_llm_call_log` и `allow_no_journal=False` | `adapters/llm/runtime.py`, `bootstrap.py` |
| ✅ | **Тесты (MAJOR-1, MINOR-4/5):** новые `test_llm_call_log.py` (unit runtime/journal) и `test_llm_call_log_support.py` (оценщик, маппинг, реальный adapter JSON → Runtime → журнал); обновлены `test_openai_compatible_adapter.py`, `test_qwen_adapter.py`, `test_runtime_llm_adapter.py`. Целевой прогон 6 файлов — 144 passed; ruff/compileall чисты | `backend/tests/test_llm_call_log*.py`, `test_openai_compatible_adapter.py`, `test_qwen_adapter.py`, `test_runtime_llm_adapter.py` |
| ✅ | **Доки:** `DOMAIN.md` §9.6, `DATABASE.md` §2.1/2.23/2.47/3/5, `ARCHITECTURE.md` §7.5, `CONTEXT.md`, `TASKS.md`, `docs/ai-harness-requirements.md` синхронизированы с кодом ветки | `docs/context/*`, `docs/ai-harness-requirements.md` |

**Границы:** G-B01/G-B02 — это светофор и журнал вызовов уровня порта LLM, **не полный LLM-ассистент**: прикладные сценарии, скиллы, ContextPack, промпты и оркестрация — вне пакета. Журнал фиксирует факт попытки, токены и оценку стоимости; **токены пишутся по факту `usage` ответа провайдера (отсутствующие поля → NULL); стоимость считается отдельно: без цены в `LLM_PRICE_TABLE` — `cost_est=NULL`, `cost_status=unknown`, записанные токены сохраняются** (таблица по умолчанию пуста). Прямые адаптеры вне `RuntimeLLMAdapter` минуют светофор/журнал (INFO-2, закрытие — G-B12).

**Миграции только файлом** (`8f2a4c6d1b90`, `b7c1d2e3f4a5`): на dev-базе не накатывались, реальный `alembic upgrade`/DB-тесты (`test_llm_call_log_persist.py` и др.) не выполнялись — БД в окружении исполнителя недоступна. До наката G-B01 на рабочую БД обязательны бэкап `projects(id, data_security_level)` и план переклассификации: `green` → NULL необратимо (MINOR-6). Статус: пакет на приёмке, пуш/мерж в `main` не выполнялись.

---

### MPI wave 0: G-B03/G-B04 — MCP-безопасность: субъекты, отзыв, durable-журнал, лимиты — 21.12.2026 (ветка `fix/mpi-wave0-gip-mcp`, на приёмке)

Основание: план MPI P0 G-B03/G-B04 (FR-8/FR-21/FR-24, И7/И8); аудит backend §4–5, §11 P0-03/P1-01.

- **G-B03:** вместо static `GATEWAY_AGENT_TOKEN` — подписанные проектно-привязанные agent-токены (HS256: `jti`, `iss`, `aud`, `exp`, `project_id`, `organization_id`, `owner_user_id`, `profile=agent_rfi`, `scope`), реестры `mcp_service_subjects`/`mcp_agent_tokens`; service-токен gateway→backend — `jti`/`iss`/`aud`/`exp` + реестр `gateway_service_tokens`. Backend на каждом data-роуте проверяет оба токена, отзыв, проект, профиль, scope, организацию, фактическое членство и полномочия владельца; `agent-log` без `project_id` для сервиса — 403; `create_rfi` только в своём проекте. Выпуск/отзыв — `backend/scripts/manage_mcp_access.py`. Gateway проверяет agent JWT на `/mcp` и пробрасывает `X-Agent-Token`.
- **G-B04:** durable `tool_call_logs` через backend-collector `POST /api/agent-gateway/tool-calls` (service-токен, `audit:write`; gateway к БД не подключён). Пишутся success/error/denied, включая неизвестный Tool (перехват до SDK), нарушение профиля/scope/проекта, backend 401/403/404, ошибки валидации SDK; аргументы — только объём/хэш/сводка type+length+sha256, stdout-диагностика маскирует ПД/секреты. Квоты (субъект/проект/Tool) и таймауты Tool настраиваются env; превышение — deny/error с записью в журнал.
- **Схема:** миграция `c8d1e2f3a4b5` (PG enum `mcp_subject_status`, `tool_call_decision`, `tool_call_status`), обратимая; проверена offline-SQL, на реальной БД не накатывалась.
- **Тесты:** целевой прогон 10 файлов — 106 passed (backend routes/collector/token unit, gateway MockTransport, ASGI-интеграция gateway→backend, isolation-config, agents routes); ruff по 35 изменённым/новым Python-файлам — чисто; compileall — exit 0. DB-тесты не выполнялись: тестовая PostgreSQL в окружении не настроена.

Статус: на приёмке; пуш/мерж не выполнялись. Отчёт: `_analysis/mpi_wave0_mcp_report.md`.

---

### MPI wave 0: G-B05/G-B06 — RFI-эскалация как предложение; журнал решений и отклонений — 22.12.2026 (ветка `fix/mpi-wave0-gip-rfi-ui`, от `fix/mpi-wave0-gip` HEAD 400d6b9)

Основание: план MPI G-B05/G-B06 (FR-7, И1/И5), frontend-аудит P0-01/P0-02, backend-аудит §2–4/§11.

| ✅ | Сделано | Где |
|---|---|---|
| ✅ | **G-B05:** `RfiAgentService.run` — только предложение (`rfi_escalation_proposals`) с основанием/последствием/`proposal_id`, без мутации `rfi_state`; `AgentLog` + `decision_journal`. `confirm` (ГИП/ADMIN) валидирует актуальность всех RFI, эскалирует, идемпотентен, пишет кто/когда/основание/результат; `reject` не меняет RFI, сохраняется, идемпотентен; устаревшее/отклонённое/подтверждённое → 409 | `domain/services/rfi_agent_service.py`, `routes/agent_proposals.py`, `routes/agents.py`, DTO `application/dto/agent.py`, `decision_journal.py` |
| ✅ | **G-B06:** отклонения предложений целей/решений/RFI сохраняются (`decision_journal`, `reject_proposal`), списки помечают отклонённые (`status="rejected"`, `rejected_by/rejected_at/rejection_reason`), повтор идемпотентен; `from-proposal` пишет `approve_from_proposal` и след `source_proposal_id/proposal_approved_by/proposal_approved_at` в `GoalRead/DecisionRead/RfiRead`; отклонённое утвердить нельзя (409) | `services/goal|decision|rfi_proposal_service.py`, `goal|decision_service.py`, `routes/goals|decisions|rfis.py` |
| ✅ | **Единый журнал и история:** `decision_journal`, `GET /api/projects/{id}/decision-journal`; `GET /api/management-decisions/{id}/transitions`; approve/send/PATCH ManagementDecision пишут `status_transition` (кто/когда/из/в/основание) и принимают необязательный `reason`; права/статусы прежние | `management_decision_service.py`, `routes/spine.py`, `routes/release_stages.py`, `routes/decision_journal.py` |
| ✅ | **Миграция** `d9e0f1a2b3c4` (PG enum, 2 таблицы, колонки следа в goals/decisions/tasks) — обратима, downgrade/upgrade проверены на изолированной тестовой БД | `backend/alembic/versions/d9e0f1a2b3c4_gb05_gb06_proposal_journal.py` |
| ✅ | **Тесты:** `test_rfi_agent_service.py` переписан под новые требования; новые `test_proposal_journal_service.py`, `test_proposal_journal_routes.py`, `test_proposal_journal_persist_db.py`; обновлены `test_agents_routes.py`, `test_goals_routes.py`, `test_decisions_routes.py`, `test_permission_gate.py` (счётчики роутеров). Затронутый прогон — 565 + 37 + 239 passed (DB-тесты — на `test_mpi_wave0_rfi`, не dev-БД) | `backend/tests/` |
| ✅ | **Контракт/отчёт:** `_analysis/mpi_wave0_rfi_api_contract.md`, `_analysis/mpi_wave0_rfi_backend_report.md` | вне репозитория |

**Границы:** ИИ не подключался (правило детерминированное вне ИИ); frontend не менялся; пуш/мерж не выполнялись. Изменение поведения: `POST /api/agents/rfi/run` больше не эскалирует RFI (эскалация — только `confirm`). Миграция на dev-базе не накатывалась — накат владельцем (`alembic upgrade head` из `backend/`, после бэкапа).

---

### MPI wave 0: интеграция веток G-B01…G-B06 + G-F01/G-F02 — 22.12.2026 (ветка `fix/mpi-wave0-gip-integrated`, на приёмке)

- База `fix/mpi-wave0-gip` @`400d6b9`; merge `fix/mpi-wave0-gip-mcp` @`975917d` и `fix/mpi-wave0-gip-ui` @`e214591` (включает backend G-B05/G-B06 `0a1fbef`). Исходные ветки/worktree не изменялись, push не выполнялся.
- Конфликты разрешены по существу: `dto/agent.py` (импорт обоих наборов), `DATABASE.md` (§2.48 MCP и §2.49 G-B05/G-B06), `TASKS.md` (обе записи). Авто-слияние `dependencies.py`, `models/__init__.py`, `repositories/__init__.py`, `API.md` сохранило изменения обеих веток.
- Alembic: линейная цепочка `b7c1d2e3f4a5` → `c8d1e2f3a4b5` (MCP) → `d9e0f1a2b3c4` (G-B05/G-B06; `down_revision` переназначен с `b7c1d2e3f4a5`); один head `d9e0f1a2b3c4`, таблицы/типы не дублируются.
- Проверки: ruff по изменённым Python-файлам — чисто (включая исправленный предсуществующий F821 `GoalPremiseModel` через `TYPE_CHECKING`); compileall — 0; целевые pytest (unit + PostgreSQL на `test_mpi_wave0_integrated`, БД удалена) — зелёные; frontend `tsc -b`, `npm run test` (15/15), `npm run lint` (0 ошибок, 12 предсуществующих предупреждений), `npm run build` — зелёные; `alembic upgrade/downgrade/upgrade`, `alembic check` — чисто.
- Auth-покрытие: `test_auth_coverage.py` — счётчик 20 роутеров 118 → 121 (G-B06: `goals|decisions|rfis/proposals/reject`), функция переименована в `test_collected_121_operations`; новые маршруты волны 0 (agent_proposals, decision_journal, transitions, ручной escalate) сведены в явный реестр `WAVE0_ROUTES` с классами `member_read`/`member_write`/`gip_admin` и проверкой guard'ов.
- Отчёт: `_analysis/mpi_wave0_gip_integration.md`. Push/merge в `main` не выполнялись.

---

### MPI P2: G-B07 — изоляция Organization/Company поверх членства — 23.12.2026 (ветка `feat/mpi-gip-p2-org-isolation`, от `fix/mpi-wave0-gip-integrated` @d64054c)

Основание: план MPI P2 G-B07 (FR-8, P1-02 backend), аудит backend P1-02.

- **Политика:** `domain/services/project_access.py` — `same_organization` + `can_access_project`: не-администратору нужна заданная и совпадающая организация пользователя и проекта (`NULL` → отказ, fail-closed), затем членство; `ORG_HEAD` — все проекты своей организации и без членства; `ADMIN` — прежняя глобальная роль владельца (осознанное исключение, задокументировано).
- **Маршруты:** та же политика в `enforce_ownership`/`_project`/`_project_by_code`/`raise_unreadable_stage` (организация проекта читается без декодирования стадии — `ProjectRepository.get_organization_id`), в `_ensure_project_access`/`_ensure_stage_access` спайна; список проектов — `get_by_member` фильтрует организацию в SQL, `ORG_HEAD` → новый `get_by_organization`, `ADMIN` → `get_all`; `POST /api/projects` берёт `organization_id` только из актора; `ProjectRead.organization_id` — аддитивно.
- **Сервисный субъект MCP:** `GatewayAccessGuard.authorize` — организация субъекта, проекта и владельца обязана быть задана и совпадать (`NULL` больше не равен `NULL`); проверки G-B03 (профиль/scope/членство/роль) сохранены.
- **Миграция:** `e0b7c1d2a3f4` (down `d9e0f1a2b3c4`, один head) — data-backfill `projects.organization_id` из организации владельца (`owner_user_id`) только при `NULL`; без выдуманных организаций; downgrade — no-op по данным/схеме. Проверена upgrade/downgrade на отдельной `test_*` БД.
- **Тесты:** новые `backend/tests/test_organization_isolation.py` (политика, HTTP cross-org/NULL/ORG_HEAD/ADMIN, список, создание проекта, дефект стадии, журнал агента), `test_organization_gateway_isolation.py` (gateway: NULL/чужая org/положительный), `test_organization_isolation_db.py` (SQL на тестовой БД); существующие фикстуры живого гварда приведены к общей организации (без ослабления проверок). LLM-настройки (`/api/admin/llm/*`) — глобальный ADMIN-only контур, организации не имеют.
- Отчёт: `_analysis/mpi_gip_GB07_report.md`. Push/merge не выполнялись.

### MPI P2: G-B08 — полный API-контур ManagementDecision + ImplementationPlan — 24.12.2026 (ветка `feat/mpi-gip-p2-decisions`, от `fix/mpi-wave0-gip-integrated` HEAD d64054c, на приёмке)

Основание: план MPI P2 G-B08 (FR-7, ТЗ ГИП 8.0 §7.2/§5.7.3, backend-аудит P2-02).

| ✅ | Сделано | Где |
|---|---|---|
| ✅ | **HTTP-контур решения:** `POST /api/projects/{project_id}/management-decisions` (всегда `proposed`; `CREATE` по матрице, `OBSERVER` → 403), `GET /api/projects/{project_id}/management-decisions` (фильтры `status`/`release_stage_id`), `PATCH .../management-decisions/{decision_id}` (черновик только в `proposed`, иначе 409). `proposal_id?` — след «из предложения» только при переданном id (G-B06), отклонённое предложение → 409. `ManagementDecisionRead.created_by` аддитивно | `routes/release_stages.py`, `management_decision_service.py`, DTO `application/dto/management_decision.py` |
| ✅ | **План реализации:** создание версии только у `approved` (иначе 409), список/детали, правка `payload_version`, `ready` (валидация следа; идемпотентно), строки: добавление/правка/удаление (план-периоды, часы, DoD, приоритет, порядок; `BacklogItem` того же проекта/этапа; дубль → 409). Ведёт только ГИП/ADMIN (403 иначе); после `send` план заморожен (409). `get_item`/`delete_item` в порту и SQLAlchemy-репозитории | `routes/release_stages.py`, `management_decision_plan.py` (mixin), `dto/management_decision.py`, `ports/repositories.py`, `implementation_plan_repo.py` |
| ✅ | **Переходы и идемпотентность:** `send` повторно по `sent`/`implemented`/`verified` — `200 skipped` без вызовов СОД/перехода/журнала/дубля плана; `approve` только ГИП/ADMIN (как раньше); `mark_implemented` требует переданный план (`plan.status=sent`), иначе 400; `mark_implemented`/`mark_verified`/`approve`/`send` пишут `details.result` в журнал. Исправлена потеря строк плана при `repo.save()` в `send` (DRAFT→READY) | `management_decision_service.py`, `routes/spine.py`, `decision_journal.py` |
| ✅ | **Журнал G-B08:** действия `update_decision_draft`, `create_plan`, `update_plan`, `add_plan_item`, `update_plan_item`, `remove_plan_item`, `mark_plan_ready` (`entity_type=implementation_plan`), актор/роль/основание/статус/результат; `ManagementDecisionTransitionRead` + `proposal_id`/`details` (аддитивно) | `decision_journal.py` (entity/constants), `dto/decision_journal.py`, сервисы |
| ✅ | **Гвард:** `plan_id` в `OWNERSHIP_PATH_PARAMS` + ветка `plan → decision → project` в `enforce_ownership` (маршруты плана project-scoped; project_id проверяется раньше) | `adapters/api/access.py` |
| ✅ | **Тесты (PostgreSQL, `test_gb08_decisions`):** `test_management_decisions_api.py` (16), `test_management_decision_plan_api.py` (5), harness `decision_api_utils.py` — HTTP-создание, чтение/список/детали/история, approved только ГИП/ADMIN, участник/ИИ-роль 403 на approve/send/implemented/verified, happy path 5 статусов, недопустимые переходы 4xx, журнал (кто/когда/основание/результат), from-proposal с/без `proposal_id`, `send` повторно без дублей, план для `proposed` → 409, статус без плана → 400, IDOR/чужой проект → 404. Обновлены `test_role_access_matrix.py` (валидные тела для двух новых маршрутов с гейтом в обработчике) и `test_admin_role_eviction.py` (фейк `plan_repo` в прямом вызове гварда) | `backend/tests/` |

**Границы:** миграций нет (alembic head `d9e0f1a2b3c4` один); новых зависимостей нет; dev-БД не трогались; пуш/мерж не выполнялись. Отчёт: `_analysis/mpi_gip_GB08_report.md`.


---

### MPI P2: интеграция G-B07 × G-B08 — 24.12.2026 (ветка `feat/mpi-gip-p2-integrated`, на приёмке)

- Ветка `feat/mpi-gip-p2-integrated` создана от `feat/mpi-gip-p2-org-isolation` @`9df180e`; в неё влита `feat/mpi-gip-p2-decisions` @`76b2ffd` (merge-commit `db3bfd9`). Исходные ветки/worktree, `main` и dev-БД не трогались; push не выполнялся.
- Конфликт — только `docs/context/TASKS.md` (сохранены обе записи G-B07 и G-B08). Авто-слияние `access.py`, `routes/spine.py`, `routes/release_stages.py`, `ports/repositories.py`, `test_role_access_matrix.py`, `test_admin_role_eviction.py`, `API.md` проверено по существу: политика G-B07 (`can_access_project`) применяется к новым project-scoped маршрутам решений/планов через ветку `project_id` в `enforce_ownership` (раньше `decision_id`/`plan_id`); глобальные `approve`/`send`/`PATCH /api/management-decisions/{id}` — через ветку `decision_id` (решение → проект → политика G-B07); `plan_id` добавлен в `OWNERSHIP_PATH_PARAMS` с переходом `plan → decision → project`.
- Совместимость: harness `backend/tests/decision_api_utils.py` приведён к G-B07 (проект и не-административные акторы — в одной явно созданной организации; `ADMIN` без организации — глобальная роль). Новый модуль `backend/tests/test_organization_decisions_isolation.py` (6 тестов, реальная БД + живые гварды): чужая организация с членством → 404 на всех новых и прежних маршрутах решения/плана/журнала, `NULL`-организация → 404, `ORG_HEAD` своей организации без членства читает и создаёт черновик, но план/`approve`/`send` → 403, `ADMIN` без организации проходит весь контур, IDOR через чужой `project_id` → 404, членство не ослаблено.
- Alembic: G-B08 миграций не добавляет; один head `e0b7c1d2a3f4` (G-B07, after `d9e0f1a2b3c4`). На отдельной `test_gip_p2_integrated` (одноразовый контейнер PostgreSQL 15) пройден цикл `upgrade head` (с нуля) → `downgrade d9e0f1a2b3c4` → `upgrade head`.
- Проверки: ruff по изменённым/новым Python-файлам, `compileall`, `git diff --check` — см. отчёт `_analysis/mpi_gip_p2_integration.md` (там же полные списки модулей и итоговые счётчики pytest).
- Отчёт: `_analysis/mpi_gip_p2_integration.md`. Push/merge в `main` не выполнялись.

### MPI P2: G-B12 — контрактные матрицы и живой CI/live smoke — 24.12.2026 (ветка `feat/mpi-gip-p2-b12-contract`, от `feat/mpi-gip-p2-ui2-integrated` @ b1d6e37)

Основание: план MPI P2 G-B12 (FR-13/FR-21/FR-9; аудит backend P3-01), пакеты G-B01…G-B04. Отчёт: `_analysis/mpi_gip_GB12_report.md`.

- ✅ **Контрактные матрицы G-B12** (pytest, без новых зависимостей): `test_gb12_llm_policy_matrix.py` — 39 кейсов G-B01-01…39 «уровень × провайдер × URL-класс × placement × allowlist» × (чистая политика + runtime до ключа/фабрики) = 78 тестов; `test_gb12_llm_call_log_matrix.py` — 9 исходов G-B02 (success/usage/cost known|unknown/error/timeout/invalid/cancel/denied) с проверкой отсутствия сырых текстов/ПД/ключей и состава полей; `test_gb12_mcp_authz_matrix.py` — 52 теста: scope × 4 data-роута (403/2xx), service JWT (401/403), чужой проект 404 / чужая организация 403, отзыв agent/subject/service → 401, поддельный project-клейм, collector только service JWT; `test_gb12_mcp_journal_matrix.py` — 4 сквозных ASGI-сценария gateway→backend collector: success всех 3 Tool и неизвестный Tool → durable `tool_call_logs` без ПД в аргументах/сводке/токенах.
- ✅ **Найден и исправлен дефект:** `read_rfi_remarks(include_log=True)` формирует `required_scope="rfi:read,agentlog:read"`, но gateway `safe_code` вырезал запятую → пустой `required_scope` → collector 422 → durable-запись вызова терялась (`mcp_audit_write_failed`). Исправлено: `gip_mcp_gateway/audit.py:safe_scope_list` + `mcp_server.py:build_audit_payload`; DTO `ToolCallLogCreate.required_scope` принимает список scope через запятую (`_SAFE_SCOPE_LIST`). Регрессия закреплена матрицей `G-B04-journal-read_rfi_remarks`.
- ✅ **Живой smoke (выполнен локально 24.12.2026):** одноразовый контейнер PostgreSQL `test_gb12_smoke` (127.0.0.1:5599, `gb12_smoke_db`, после прогона остановлен), `alembic upgrade head` (head `e0b7c1d2a3f4`), backend 18000 / gateway 18080 запущены процессами из worktree; `smoke_mcp_live.py prepare` → `run`: **passed 14/14** (дата 2026-12-24, коммит `5debb51`): 401 без токена, 3 Tool, deny по scope и чужому проекту, неизвестный Tool → `tool_call_logs` denied/unknown_tool, create_rfi success без ПД (title только length/sha256), backend 401/200/401/404/403, немедленный отзыв → backend_401, `llm_call_logs` denied/red_external_forbidden без сырых колонок, stdout gateway без маркера ПД. Дополнительно на этой же test_*-БД: `test_llm_call_log_persist.py` + `test_llm_settings_persist.py` — 7 passed. Dev-БД `gip_db`, `.env` и другие worktree не трогались.
- ✅ **Live smoke скрипт:** `backend/scripts/smoke_mcp_live.py` + `smoke_mcp_live_checks.py` + `smoke_live_common.py`; `prepare` отказывается работать с БД не `test_*` (проверено: exit 2, файл не создан), без конфигурации `run` печатает `status: blocked` (exit 2); destructive wipe внутри скрипта отсутствует.
- ✅ **CI/документация:** `.github/workflows/ci.yml` — job `live-mcp-smoke` (эфемерный compose-проект `gip_ci_smoke`, БД `test_gip_smoke`, `.env` только в раннере, `down -v` только своего проекта); `docker/docker-compose.smoke.yml` — loopback-порты 15555/18000/18080 (базовый compose не изменён, gateway в обычном запуске host-порт не публикует). Локально job целиком в GitHub Actions не запускался — проверены YAML и `docker compose config`; живой контур проверен процессами с той же test_*-БД. README и `gip-mcp-gateway/README.md` дополнены командами. Push/merge не выполнялись.

---

### MPI P2: G-B08 остаточные блокировки, аудит NULL-организаций, маска DSN — 24.12.2026 (ветка `feat/mpi-gip-p2-final`, от `eb69057`)

- ✅ **Блокировки всех мутаций G-B08:** `approve`, `mark_implemented`, `mark_verified`, `update_decision_draft` и все операции плана (`update_plan`, `mark_plan_ready`, `add/update/remove_plan_item`, `create_plan`) читают решение через `get_for_update` (`SELECT ... FOR UPDATE` + `populate_existing`) до конца транзакции запроса; план/строки перечитываются `get_for_update`/`get_item_for_update` после ожидания. Единый порядок захвата «решение → план → строка». Второй параллельный запрос видит новый статус: неверный статус → `400` (прежний контракт), правка после смены статуса → `409`, повторный `send` → `200 skipped`; дублей переходов/журнала/K1/K2 нет. Ошибка K2 после успешной K1 не откатывает `sent` (`k2_status=failed` + диагностика). Тесты: `test_management_decision_concurrency.py` — approve, mark_implemented, mark_verified, две правки черновика без потери, гонка update/approve, дубль add_plan_item, две правки строки плана, гонка update_plan/send (реальная PostgreSQL, две независимые сессии) | `management_decision_service.py`, `management_decision_plan.py`, `ports/repositories.py`, `implementation_plan_repo.py`, `backend/tests/test_management_decision_concurrency.py`
- ✅ **Аудит NULL-организаций (G-B07):** новый read-only CLI `backend/scripts/audit_unscoped_organizations.py` (`SET TRANSACTION READ ONLY`, без commit): пользователи/проекты с `organization_id IS NULL`, членство с NULL-стороной, членство с несовпадающими организациями, что остаётся fail-closed/только ADMIN; `--verify` проверяет инварианты по `can_access_project`; `--json`. README — раздел «Легаси-данные без организации (G-B07)» с ручным порядком исправления; авто-назначения нет | `backend/scripts/audit_unscoped_organizations.py`, `README.md`
- ✅ **CI маска эфемерного DSN:** `SMOKE_DSN` и пароль тестовой БД маскируются `::add-mask::` до записи в `GITHUB_ENV` (INFO-11 ревью) | `.github/workflows/ci.yml`
- ✅ **Документация:** API.md — подраздел «Конкурентные изменения решения и плана (G-B08, блокировки)».
- **Проверки:** целевые decision/plan/route/org/smoke тесты на отдельной `test_*` БД (одноразовый контейнер), ruff/compileall, `git diff --check`, status clean — см. отчёт `_analysis/mpi_gip_p2_final_fixes2.md`. Push/merge не выполнялись.

---

### Деплой на VPS <SERVER_HOST> — 25.12.2026 (ветка-кандидат `feat/mpi-gip-p2-final3` @ `f0cf254`)

- ✅ **Минимальный прод-контур на существующем VPS** (без Docker и без локальной LLM — на сервере 2 vCPU, 3.7 GiB RAM, свободно ~1.7 GiB и ~3.9 GiB диска; уже работают SOD, Витро, MySQL):
  - релиз `<GIP_DEPLOY_ROOT>/releases/f0cf254` (симлинк `<GIP_DEPLOY_ROOT>/current`);
  - backend — systemd `gip-assistant.service`, `uvicorn backend.src.main:app` на `127.0.0.1:8000`, пользователь `gip`, `MemoryMax=900M`;
  - PostgreSQL 16 — существующий кластер, отдельная БД `gip_assistant` и роль `gip_app`;
  - фронтенд — статика `frontend/dist` (сборка `fada371`, дерево совпадает с `f0cf254`);
  - nginx-сайт `/etc/nginx/sites-available/gip-assistant.ru` (TLS Let's Encrypt после удаления AAAA парковки).
- ✅ **Код (деплой-правки):** `backend/src/main.py` — в prod отключены `/api/docs` и `/api/redoc`, маршрут `/api/openapi.json` удалён из роутера (FastAPIOffline требует строку в конструкторе); добавлен `GET /api/ready` (БД + запись в хранилище обязательны, LLM справочно; 503 при отказе ядра).
- ✅ **Данные:** администратор `abelov67@yandex.ru` (роль ADMIN, email подтверждён), демо-проект `DEMO-2026` (13 разделов, 2 релиз-этапа); пароль в репозитории не хранится. Первичный `owner@gip-assistant.ru` деактивирован (`is_active=false`) по решению владельца.
- ✅ **Фикс входа (25.12.2026):** `frontend/src/pages/LoginPage.tsx` — убран ошибочный guard `if (form.formState.isSubmitting) return` внутри `onValid` (RHF выставляет `isSubmitting` до вызова `onValid`, поэтому вход молча завершался без запроса); добавлен `useRef`-лок. Фронтенд пересобран (`assets/index-DmbW20Vy.js`); 159/159 frontend-тестов; headless Chrome с реальным вводом и кликом: `POST /api/auth/login` 200 → `/api/projects` 200 → редирект на `/`. Причина найдена по логам nginx (ни одного `POST /api/auth/login` от браузера) и CDP-трассировке.
- ✅ **Эксплуатация:** `<GIP_DEPLOY_ROOT>/.env` (600, только на сервере); бэкапы `pg_dump` + uploads в `/var/backups/gip-assistant` (cron 03:30, хранение 14 дней); healthcheck `/api/ready` каждые 2 мин (cron, запись в syslog); восстановление из бэкапа проверено на `test_gip_restore_20261225001123` (65 таблиц, head `e0b7c1d2a3f4`, 1 пользователь; БД удалена). Подробности — `docs/DEPLOY_VPS_217.md`.
- ✅ **Smoke:** `/api/health` 200 (`env=prod`), `/api/ready` 200, `/api/docs|redoc|openapi.json` 404, `/api/projects` и `/api/auth/me` без токена 401; вход `owner@gip-assistant.ru` 200, `/api/auth/me` 200, `/api/projects` → `DEMO-2026`.
- ✅ **GigaChat включён (25.12.2026):** `gigachat-proxy.service` (gpt2giga 0.3.0, `127.0.0.1:8090`, PROD + API-key auth, ключ СОД `AI_GIGACHAT_AUTH_KEY`, модель `GigaChat-2-Max`, scope `GIGACHAT_API_PERS`, TLS с `russian_trusted_root_ca.pem`); nginx `/gigachat-proxy/` → loopback (без ключа 401). В GIP создана и активна настройка `openai_compatible / GigaChat-2-Max / https://gip-assistant.ru/gigachat-proxy/v1 / placement=external`; `LLM_EXTERNAL_ALLOWED_HOSTS=gip-assistant.ru`; `DEMO-2026.data_security_level=green`. Проверено: реальный вызов через runtime → «Да», `/api/admin/llm/status` `healthy=true`, `/api/ready` `checks.llm=ok`. Внешняя модель разрешена политикой только для green; жёлтые/красные — только локальная Qwen (её нет).
- ⚠️ **Не входит в контур:** Docker Compose, S3/MinIO (зоны/SSE/versioning), локальная Qwen 2.5 7B, MCP gateway, Telegram-сводка. SMTP настроен и проверен (25.12.2026: `smtp.timeweb.ru:587` STARTTLS, `noreply@gip-assistant.ru` — login 235, IMAP 993 OK, тестовое письмо через приложение отправлено). Приложение не поддерживает неявный TLS 465; рабочий канал — 587 STARTTLS. Регистрация открыта; перед публичным пилотом — решение владельца (allowlist/инвайты). AAAA-записи удалены, DNS переключён на VPS.
- **Статус:** минимальный контур работает; push/merge в `main` не выполнялись.
