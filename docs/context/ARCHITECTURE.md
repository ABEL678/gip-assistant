# ARCHITECTURE.md — архитектура ГИП-Ассистента

> **Назначение:** описание структуры проекта, слоёв, стека и правил.
> Для ИИ-агентов: что где лежит, куда класть новый код, что нельзя нарушать.

**Версия:** 1.5
**Обновлено:** 17.12.2026 (пакет 2 управленческих методик: дерево причин, корректирующие действия, разбор цикла — раздел «Пакет 2 управленческих методик»; ранее 17.12.2026 — раздел «Пакет 1»; 1.4 — 10.12.2026, шаг R3.1: слой прав «роль × операция» — §2.1, §2.4, §6; охват гейта расширен до 20 из 23 роутеров, долг записи `OBSERVER` закрыт целиком; `users.role` — `VARCHAR(20) + CHECK` вместо enum, §7.4; миграция M1 `a7b8c9d0e1f2`)

---

## 1. Общая картина

**Гексагональная архитектура** (порты и адаптеры):

    ┌─────────────────────────────────────────────────────────┐
    │                    Adapters (внешний мир)                │
    │  HTTP (FastAPI) │ БД (SQLAlchemy) │ S3 (MinIO) │ Telegram│
    └──────────────────────────┬──────────────────────────────┘
                               ↓ (зависит от ↓)
    ┌─────────────────────────────────────────────────────────┐
    │              Application (use cases, DTO)                │
    └──────────────────────────┬──────────────────────────────┘
                               ↓ (зависит от ↓)
    ┌─────────────────────────────────────────────────────────┐
    │         Domain (сущности, порты, сервисы)                │
    │         Не зависит НИ ОТ ЧЕГО внешнего!                  │
    └─────────────────────────────────────────────────────────┘

**Правило:** зависимости идут **внутрь** (адаптеры → application → domain).
Домен **не знает** про FastAPI, SQLAlchemy, HTTP.

---

## 2. Слои Backend

### 2.1. Domain (`backend/src/domain/`)

**Что:** бизнес-логика, сущности, интерфейсы портов.

**Зависимости:** только `stdlib` + `typing` + `dataclasses`.

**Что нельзя:** импортировать FastAPI, SQLAlchemy, Pydantic, asyncpg.

**Структура:**

    domain/
    ├── entities/           # Dataclass-сущности
    │   ├── project.py
    │   ├── project_section.py   # раздел проекта (R1.3)
    │   ├── task.py
    │   ├── cross_task.py
    │   ├── entity_type.py
    │   ├── entity.py
    │   ├── document.py 
    │   ├── document_version.py
    │   ├── document_link.py
    │   ├── document_type.py
    │   ├── xml_schema.py
    │   ├── xml_document.py
    │   └── ...
    ├── value_objects/      # Enum'ы, VO
    │   ├── enums.py
    │   ├── permissions.py  # матрица «роль × операция» (R3.1)
    │   └── section_presets.py   # пресеты — зеркало СОД (Г1): PRESETS[(stage, object_type)], preset_for()
    ├── ports/              # ABC-интерфейсы
    │   ├── repositories.py # Репозитории (TaskRepository, ...)
    │   ├── ai_port.py      # AI-порт (заглушка)
    │   └── storage_port.py # S3-порт (MinIO)
    └── services/           # Доменные сервисы
        ├── matrix_service.py
        ├── import_service.py
        ├── entity_type_service.py
        ├── project_section_service.py   # правила П-4/П-5 разделов (R1.3)
        ├── project_service.py           # создание проекта и смена владельца, П-1 (гейт)
        ├── project_member_service.py    # дисциплины участника: join-таблица (R1.4)
        ├── project_section_seed_service.py  # сид разделов пресетом по стадии (R1.5)
        ├── permission_service.py        # проверка «роль × операция» по матрице (R3.1)
        └── entity_service.py

**Пример домена:**

    # domain/entities/entity_type.py
    from dataclasses import dataclass, field
    from datetime import datetime
    from typing import Any
    from uuid import UUID, uuid4

    @dataclass
    class EntityType:
        project_id: UUID
        name: str
        icon: str = "📄"
        field_schema: dict[str, Any] = field(default_factory=dict)
        xml_schema_code: str | None = None
        id: UUID = field(default_factory=uuid4)
        created_at: datetime | None = None
        updated_at: datetime | None = None

### 2.2. Application (`backend/src/application/`)

**Что:** use cases, DTO (Pydantic-схемы).

**Зависимости:** Domain, Pydantic.

**Структура:**

    application/
    ├── dto/                # Pydantic-схемы
    │   ├── entity_type.py  # EntityTypeCreate, EntityTypeRead, ...
    │   ├── entity.py
    │   └── task.py
    └── use_cases/          # Оркестрация (пока не используется)

**Пример DTO:**

    # application/dto/entity_type.py
    class EntityTypeBase(BaseModel):
        name: str
        icon: str = "📄"
        schema_: EntityTypeSchema = Field(alias="schema")
        xml_schema_code: str | None = None

### 2.3. Adapters (`backend/src/adapters/`)

**Что:** вся инфраструктура — HTTP, БД, S3, Telegram.

**Зависимости:** Domain, Application + внешние библиотеки.

**Структура:**

    adapters/
    ├── db/                       # Работа с БД
    │   ├── base.py               # Base + TimestampMixin
    │   ├── session.py            # AsyncSessionLocal, engine
    │   ├── models/               # SQLAlchemy-модели
    │   │   ├── task.py
    │   │   ├── entity_type.py
    │   │   └── entity.py
    │   └── repositories/         # Реализации портов
    │       ├── task_repo.py
    │       ├── entity_type_repository.py
    │       └── entity_repository.py
    ├── api/                      # HTTP-слой
    │   ├── dependencies.py       # DI: get_*_repo, get_*_service
    │   └── routes/
    │       ├── tasks.py
    │       ├── matrix.py
    │       ├── entity_types.py
    │       └── ...
    ├── notifications/            # Telegram-бот + почтовый адаптер
    │   ├── telegram_bot.py
    │   ├── handlers.py
    │   ├── digest.py
    │   └── email_sender.py       # SmtpEmailSender (порт EmailPort, задача 6.1a)
    ├── import_export/            # Excel-парсер
    │   └── excel_parser.py
    ├── storage/                  # Хранилище файлов: local (dev) / S3 (prod), boto3
    └── llm/                      # Qwen 2.5 (MVP-3)

**Пример SQLAlchemy-модели:**

    # adapters/db/models/entity_type.py
    class EntityTypeModel(Base, TimestampMixin):
        __tablename__ = "entity_types"

        id: Mapped[uuid.UUID] = mapped_column(
            UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
        )
        project_id: Mapped[uuid.UUID] = mapped_column(
            UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE")
        )
        name: Mapped[str] = mapped_column(String(200), nullable=False)
        schema: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

**Пример репозитория:**

    # adapters/db/repositories/entity_type_repository.py
    class SqlAlchemyEntityTypeRepository(EntityTypeRepository):
        def __init__(self, session: AsyncSession) -> None:
            self._session = session

        async def save(self, entity_type: EntityType) -> EntityType:
            model = self._to_model(entity_type)
            merged = await self._session.merge(model)
            await self._session.flush()
            await self._session.refresh(merged)
            return self._to_domain(merged)

**Пример роута:**

    # adapters/api/routes/entity_types.py
    @router.post(
        "/projects/{project_id}/entity-types",
        response_model=EntityTypeRead,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_entity_type(
        project_id: UUID,
        payload: EntityTypeCreate,
        service: EntityTypeServiceDep,
    ) -> EntityTypeRead:
        try:
            created = await service.create(
                project_id=project_id,
                name=payload.name,
                field_schema=payload.schema_.model_dump(mode="json"),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return EntityTypeRead.model_validate(created, from_attributes=True)

---

## 2.4. Права «роль × операция» на границе API (R3.1)

Три уровня, снизу вверх — матрица не размазана по обработчикам:

| Уровень | Файл | Что делает |
|---|---|---|
| Данные | `domain/value_objects/permissions.py` | `Operation`, `OPERATION_BY_METHOD` (метод → операция), `ROLE_OPERATIONS` (роль → операции) |
| Сервис | `domain/services/permission_service.py` | `PermissionService.can/require`, `PermissionDeniedError`; про HTTP не знает |
| Гейт | `adapters/api/access.py` | `ROLE_GUARD = [Depends(require_permission)]` — операция из HTTP-метода, роль из `CurrentUserDep`, отказ → 403 |

**Роутер объявляет проверку сам:**

    router = APIRouter(
        prefix="/api",
        tags=["documents"],
        dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
    )

Порядок зависимостей — JWT → изоляция проекта (`enforce_ownership`) → роль.
Флаг `users.is_admin` в гейте приравнивается к роли `ADMIN`
(`access.effective_role`); остальные чтения флага — шаг R2.x.

**Матрица:** `ADMIN` — полный доступ; `GIP`/`GROUP_LEAD`/`ORG_HEAD` — чтение и
запись проектных данных (`GIP` ещё и `READ_GLOBAL_JOURNALS`); `OBSERVER` —
только чтение. Справочники и настройки LLM (`MANAGE_DICTIONARIES`,
`MANAGE_LLM_SETTINGS`) — только `ADMIN`. Неизвестный HTTP-метод → 403
(fail-closed).

**Забыть проверку нельзя молча:** `backend/tests/test_permission_gate.py`
требует от каждого роутера под `AUTH_GUARDED` либо `ROLE_GUARD`, либо записи в
`ROUTERS_WITHOUT_ROLE_GUARD` с причиной; счётчики (23 / 20 / 3 после второй
итерации R3.1) зафиксированы. Счётчик открытых кейсов записи —
`OBSERVER_MUTATION_DEBT` в `backend/tests/test_role_access_matrix.py`
(61 на замере 10.12.2026 → 31 после итерации 1 → **0** после итерации 2).

**Охват после второй итерации R3.1.** Гейт объявлен у 20 из 23 роутеров под
`AUTH_GUARDED`: documents, document-versions, document-links, revisions,
decisions, norms, decision-norms, decision-links, premises,
project-standards (итерация 1) и goals, entity-types/entities, results,
rfis, actions/cross-tasks, projects, import (Excel), agents, matrix, tasks
(итерация 2). Наблюдатель (`OBSERVER`) получает 403 на любую мутацию в этих
доменах; чтение у него остаётся.

**Что вне матрицы и почему (R2.x).** Три роутера сохраняют свои действующие
гейты, и матрица их не дублирует: `document_types` (`require_admin_on_write`),
`release_stages` (`_require_gip` в обработчиках), `spine`
(`_require_gip_or_admin`). Их переезд на операции `MANAGE_DICTIONARIES` /
`READ_GLOBAL_JOURNALS` — шаг R2.x вместе с вытеснением флага `users.is_admin`.
Отдельно: `GET /api/agents/rfi/log` **без** `project_id` закрыт админ-проверкой
в `enforce_ownership` (`access.py`), поэтому ГИП там пока получает 403, хотя
`READ_GLOBAL_JOURNALS` у него есть, — это долг R2.x, а не регресс R3.1 (гейт
по методу даёт `READ`, и решение остаётся за изоляцией).

**Граница шага:** `enforce_ownership` и `_project` по существу не менялись
(изоляция переедет на членство в проекте отдельным шагом). Матрица — ролевой
слой поверх существующей изоляции.

### 2.4.1. Где живёт refresh-токен (httpOnly-cookie)

| Что | Где | Почему |
|---|---|---|
| access-токен | память модуля `frontend/src/auth/session.ts` | не переживает F5 — украсть из хранилища нельзя |
| refresh-токен | httpOnly-cookie `gip_refresh` | JS его не читает: XSS не уносит долгоживущий токен |
| атрибуты cookie | `backend/src/adapters/api/auth_cookies.py` (единственная точка) + `Settings` | login/refresh/logout не могут задать их по-разному |
| проверка конфигурации | `validate_auth_cookie_config` в `main.py` (fail-fast) | SameSite=None без Secure и `CORS_ORIGINS=*` браузер ломает молча |
| CORS-проводка | `backend/src/adapters/api/cors.py` (`configure_cors`) | политика одна для прода и для тестов cross-origin, а не копия в тесте |
| CSRF при `SameSite=None` | `backend/src/adapters/api/origin_guard.py` (`ensure_trusted_origin`) | cookie без SameSite уходит на любой сайт: источник проверяется по `Origin`/`Sec-Fetch-Site` |

Слой: `adapters/api` (FastAPI `Response`/`Request`), домен о cookie не знает —
`AuthService` по-прежнему принимает строку refresh-токена и ротирует её в
`revoked_tokens`. `Path=/api/auth` ограничивает отправку cookie auth-роутами;
`Max-Age` = срок жизни refresh-токена. В JSON-ответах (`AccessTokenRead`)
refresh-токена нет — инвариант держит `backend/tests/test_auth_refresh_routes.py`.
Следствие для клиента: `withCredentials: true` и явный CORS-origin (не `*`).

**Кросс-origin (решение владельца 16.12.2026).** Фронт и API на разных сайтах —
рабочий режим, а не только повод для отказа на старте:
`AUTH_REFRESH_COOKIE_SAMESITE=none` + `AUTH_REFRESH_COOKIE_SECURE=true`. Там, где
SameSite не защищает (при `none` cookie уходит с любого сайта), защита перенесена
на проверку источника запроса в `refresh`/`logout`: `Origin` сверяется с
`CORS_ORIGINS` (нормализация `scheme://host[:port]`), при его отсутствии
принимается только доверенный `Sec-Fetch-Site`; иначе — 403 **до** ревокации
(чужой сайт не может разлогинить пользователя). При `SameSite=Lax/Strict`
проверка не выполняется — поведение прежнее. Разные сайты при `SameSite != none`
по-прежнему валят старт (F-1: защита от тихой поломки refresh).
Тесты: `backend/tests/test_auth_cross_origin.py`.

---

## 3. DI (Dependency Injection)

**Файл:** `backend/src/adapters/api/dependencies.py`.

**Схема:** Session → Repository → Service → Route.

    # 1. Session (на запрос)
    async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    DbSession = Annotated[AsyncSession, Depends(get_db_session)]

    # 2. Repository (на запрос)
    def get_entity_type_repo(session: DbSession) -> EntityTypeRepository:
        return SqlAlchemyEntityTypeRepository(session)

    EntityTypeRepoDep = Annotated[EntityTypeRepository, Depends(get_entity_type_repo)]

    # 3. Service (на запрос)
    def get_entity_type_service(
        entity_type_repo: EntityTypeRepoDep,
    ) -> EntityTypeService:
        return EntityTypeService(repo=entity_type_repo)

    EntityTypeServiceDep = Annotated[EntityTypeService, Depends(get_entity_type_service)]

**Правило:** в роутах используем **только** `*ServiceDep` и `*RepoDep`. Никаких прямых импортов классов.

### 3.1. Composition Root (`backend/src/bootstrap.py`)

Внешние адаптеры собираются в одном месте — `Container`:

- `ai_port` → `AIStub` (черновики ТЗ, веха 5);
- `storage_port` → `build_storage(settings)` по `STORAGE_BACKEND` (`local` | `s3`);
- `llm_provider` → `RuntimeLLMAdapter` с тремя loader-колбэками (активная настройка,
  расшифрованный API-ключ через `FernetCipher`, проект для светофора). Загрузчики
  открывают короткоживущую сессию `AsyncSessionLocal` только на чтение.

Роуты получают адаптеры через DI (`dependencies.py`: `get_storage_port`,
`get_llm_provider`), а не создают их сами.

---

## 4. Frontend (`frontend/src/`)

**Стек:** React 18 + Vite + TypeScript + shadcn/ui + TanStack Query + React Router + Axios.

**Структура:**

    frontend/src/
    ├── pages/              # Страницы (роутинг)
    │   ├── ProjectsPage.tsx
    │   ├── ProjectPage.tsx
    │   ├── ImportExcelPage.tsx
    │   ├── MatrixPage.tsx
    │   └── ...
    ├── components/         # Компоненты
    │   ├── ui/             # shadcn/ui
    │   ├── Layout.tsx
    │   ├── TaskList.tsx
    │   ├── MatrixTable.tsx
    │   └── ...
    ├── api/                # HTTP-клиент
    │   ├── client.ts       # Axios + interceptors
    │   ├── tasksApi.ts
    │   ├── entityApi.ts
    │   └── ...
    ├── hooks/              # TanStack Query
    │   ├── useTasks.ts
    │   ├── useMatrix.ts
    │   ├── useEntityTypes.ts
    │   └── ...
    ├── lib/
    │   └── utils.ts        # cn() и helpers
    └── main.tsx

**Правила:**

1. **`verbatimModuleSyntax: true`** — типы через `type X`:

        import { type Task, fetchTasks } from './api/tasksApi'

2. **Server state** — только через TanStack Query (`useQuery`, `useMutation`).
3. **HTTP** — только через `frontend/src/api/client.ts` (Axios).
4. **Стили** — Tailwind + shadcn/ui. Никаких CSS-модулей.

---

## 5. Стек (полный)

### Backend

| Слой | Технология | Версия |
|------|-----------|--------|
| Язык | Python | 3.14+ |
| Web | FastAPI | 0.110+ |
| ORM | SQLAlchemy | 2.0+ async |
| Миграции | Alembic | 1.13+ |
| БД | PostgreSQL | 15+ |
| Валидация | Pydantic | 2.0+ |
| Конфиг | pydantic-settings | — |
| Аутентификация (MVP) | JWT + Argon2 | — |
| Логирование | structlog | — |
| Telegram | aiogram | 3.x |
| Тесты | pytest + pytest-asyncio | — |
| Линтер | ruff | — |
| Форматирование | black + isort | — |
| S3 | aioboto3 | — (MVP) |
| LLM | llama-cpp-python | — (MVP-3) |

### Frontend

| Слой | Технология | Версия |
|------|-----------|--------|
| Язык | TypeScript | 5.x+ |
| Framework | React | 18+ |
| Сборка | Vite | 5+ |
| UI-кит | shadcn/ui | — |
| Стили | Tailwind CSS | 3+ |
| Server state | TanStack Query | 5+ |
| Формы | React Hook Form + Zod | — |
| Роутинг | React Router | 6+ |
| HTTP | Axios | — |
| Тесты | Vitest | — |

### Инфраструктура

| Слой | Технология |
|------|-----------|
| Контейнеризация | Docker + Docker Compose |
| Reverse proxy | Nginx |
| CI | GitHub Actions |
| Storage | MinIO AIStor Free (S3) |
| Хостинг | VPS в РФ (Timeweb, Aeza, FirstVDS) |

---

## 6. Правила слоёв (шпаргалка)

| Слой | Можно импортировать | Нельзя импортировать |
|------|---------------------|----------------------|
| **domain** | stdlib, typing, dataclasses | FastAPI, SQLAlchemy, Pydantic, asyncpg |
| **application** | domain, Pydantic | FastAPI, SQLAlchemy |
| **adapters/db** | domain, application, SQLAlchemy, asyncpg | FastAPI |
| **adapters/api** | domain, application, adapters/db, FastAPI | — |
| **adapters/notifications** | domain, application, aiogram, stdlib `smtplib`/`email.message` | FastAPI |
| **frontend** | — | напрямую backend |

**Проверка:** если в `domain/` появился `import fastapi` — это **ошибка архитектуры**.

**Права — не исключение:** матрица и проверка «роль × операция» живут в
`domain/` (`value_objects/permissions.py`, `services/permission_service.py`) и
тоже не импортируют HTTP-библиотеки; 403 и `Depends` — только в
`adapters/api/access.py` (§2.4).

---

## 7. Ключевые паттерны

### 7.1. Порты и адаптеры

Порт — это **ABC** в `domain/ports/`. Адаптер — **класс**, реализующий порт в `adapters/`.

    # domain/ports/repositories.py
    class EntityTypeRepository(ABC):
        @abstractmethod
        async def get_by_id(self, entity_type_id: UUID) -> EntityType | None: ...

        @abstractmethod
        async def save(self, entity_type: EntityType) -> EntityType: ...

    # adapters/db/repositories/entity_type_repository.py
    class SqlAlchemyEntityTypeRepository(EntityTypeRepository):
        async def get_by_id(self, entity_type_id: UUID) -> EntityType | None:
            ...

### 7.2. Save через merge

Репозитории используют `session.merge()` — один метод для create + update.

    async def save(self, entity_type: EntityType) -> EntityType:
        model = self._to_model(entity_type)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

### 7.3. Mapping: domain ↔ model

Каждый репозиторий имеет два приватных метода:

    @staticmethod
    def _to_domain(model: EntityTypeModel) -> EntityType: ...

    @staticmethod
    def _to_model(domain: EntityType) -> EntityTypeModel: ...

### 7.4. Валидация

1. **DTO** (Pydantic) — на входе (типы, форматы, длины).
2. **Сервис** — бизнес-правила (`if not entity_type: raise ValueError`).
3. **БД** — FK, NOT NULL, UNIQUE.
4. **БД, доменные перечни** — `CHECK`. Для `users.role` это `VARCHAR(20)` +
   `ck_users_role_valid` (`role IN ('GIP', 'ORG_HEAD', 'GROUP_LEAD', 'ADMIN',
   'OBSERVER')`), а не `sa.Enum`: набор ролей расширяется правкой CHECK, без
   миграции типа PostgreSQL. Исключение из правила `sa.Enum` зафиксировано в
   `RULES.md` §3.4.
5. **Перечень кодов разделов — данные проекта, а не константа** (R1.3).
   `validate_granularity(..., allowed_section_codes)` — чистая функция, коды
   приходят аргументом от `BacklogItemService`, который читает
   `project_sections` через порт; домен I/O не делает. `SECTION_CODE_REGISTRY`
   удалён из домена: 19 кодов ПП № 87 (набор того времени; с шага Г1 модуль —
   зеркало СОД) переехали в `domain/value_objects/section_presets.py` как
   стартовый набор для сида.
6. **Дисциплины участника — join-таблица, а не массив кодов** (R1.4).
   `ProjectMemberService` работает через порт `ProjectMemberSectionRepository`;
   «раздел чужого проекта» отсекается доменным правилом (409) до записи, а
   составной FK `(project_member_id, project_id)` / `(project_section_id,
   project_id)` в БД — второй рубеж. Выдача идемпотентна (`ON CONFLICT DO
   NOTHING` в адаптере), а `group_lead` без дисциплин не запрещается, а
   попадает в `warnings`: права без дисциплин — видимое состояние, а не
   молчаливый отказ.
7. **Стартовый набор разделов — пресет СОД по паре «стадия × тип объекта»**
   (R1.5; шаг Г1, контракт спайна ред. 2.5 §3.3/§8). `preset_for(stage,
   object_type)` (`domain/value_objects/section_presets.py`) отдаёт **зеркало**
   пресета СОД **построчно**, как снимок К0-b: ПП — 11 строк (5 кодов + 6
   подразделов), ПД — 19 строк у нелинейного типа (13 кодов + 6 подразделов) и
   10 у линейного, РД — 10/11/2; `preset_for_stage(stage)` — совместимая
   обёртка на случай, когда тип объекта ещё не пришёл из СОД. Заполнение
   проекта — доменная функция `ensure_project_sections` (вызов из
   `POST /api/projects`, CLI и data-миграции `d0e1f2a3b4c5`): создаются только
   отсутствующие коды, существующие строки не обновляются, поэтому ручные
   `name`/`order` переживают повторный запуск. Локальная правка пресета
   запрещена (шаг Г2): код вне справочника своей стадии, редактированное имя
   подраздела или пропуск строки подраздела роняют импорт модуля. Строки
   подразделов ИОС (`ИОС1`…`ИОС6`, `parent_code='ИОС'`) входят в зеркало
   пресета (наименования — из `IOS_SUBSECTION_NAMES`, единственного источника
   имён, гвард при импорте), но в `project_sections` пока **не пишутся**:
   таблица плоская, колонки `parent_code` нет до шага Г5, поэтому сид пишет
   13/5 строк верхнего уровня (`preset_top_level`), а подразделы приходят в
   проект снимком К0-a. Это отклонение по схеме, а не по составу: состав
   сверен с К0-b построчно (19/11, коды и порядок — тест
   `test_section_presets_mirror.py`). Старые коды (`СХ`, `ИО`, `ТК`,
   `ЭС`, `ГС`, `ПОД`) не переносятся: по решению владельца от 14.12.2026 база
   разворачивается с нуля, СОД — единственный источник истины (`ПОД` входит в
   `ПОС`), data-миграция переноса кодов удалена.

---

### 7.5. LLM-адаптеры и админка

**Порт:** `LLMProviderPort` (ABC) — `generate(prompt, system_prompt, *, project_id)`, `health_check()`. `project_id` обязателен: по нему проверяется светофор.
**Адаптеры:** `QwenAdapter` (локальная Qwen), `OpenAICompatibleAdapter` (provod.ai, Cloud.ru).
**Диспетчер:** `RuntimeLLMAdapter` — читает `llm_settings.is_active` (TTL 60s кэш клиентов), создаёт нужный адаптер, проверяет светофор (`Project.data_security_level`).

**Ключи:** `api_key` — Fernet (ключ `LLM_ENCRYPTION_KEY` в `.env`). В БД — `api_key_encrypted` (ciphertext) + `api_key_last4`. Plaintext — только в памяти `LLMSettingsService` (при create/update) и `RuntimeLLMAdapter`. Порт шифрования — `SecretCipherPort`, адаптер — `adapters/security/fernet_cipher.py`.

**Админка:** `/api/admin/llm/status|switch|providers|settings`. UI — `AdminLLMPage`. Смена — без перезапуска backend.

### 7.6. Слой изоляции агентов (Agent Gateway + MCP)

**Принцип:** агент не работает с `AsyncSession`, БД или файловой системой
напрямую. Он работает с узким HTTP-интерфейсом — **Agent Gateway**, который
проверяет права и только потом обращается к существующему API. Внешние
инструменты (файлы, Telegram) агент получает **только** через
контролируемый MCP-сервер.

### Схема

    [Контейнер агента] → MCP → [gip-mcp-gateway] → [Agent Gateway] → [Существующий API] → [БД/MinIO]

### Что делает Agent Gateway

1. **Аутентификация агента** — у каждого агента свой токен (не пользовательский).
2. **Проверка периметра** — какой проект, какая сущность, какое действие разрешено.
3. **Проекция данных** — отдаёт агенту только то, что нужно для задачи
   (например, текст замечаний по разделу КР, без остальных томов).
4. **Аудит** — пишет в `AgentLog`: кто, что, когда, на основе каких данных.

### MCP-сервер как единственный канал доступа

Агент подключается к внешним данным **только** через один
контролируемый MCP-сервер (`gip-mcp-gateway`). Этот сервер:

1. **Реализует MCP-протокол** (Resources, Tools).
2. **Не даёт прямого доступа к БД** — только к заранее определённым
   операциям: «прочитать замечания по разделу», «создать RFI»,
   «отправить уведомление».
3. **Проверяет права** на уровне MCP-сервера (какой агент, какой проект,
   какая операция).
4. **Логирует** каждый вызов в `AgentLog`.

**Почему не готовые MCP-серверы (EvoClaw/Cloud.ru):**
EvoClaw позволяет агенту самому выбирать MCP-серверы. Для промышленной
безопасности это недопустимо: агент не должен решать, к какому серверу
идти. Решение принимает архитектор, фиксируя один MCP-сервер с
ограниченным набором Tools.

### Изоляция контейнера агента

- Запуск в отдельном контейнере, **не** в процессе backend.
- **Read-only root FS** (кроме `/tmp`).
- Минимальный набор Linux capabilities (без `NET_ADMIN`, `SYS_PTRACE`).
- Лимиты CPU/памяти.
- **Запрет `pip install` в рантайме** — образ собирается с фиксированным
  набором библиотек.

### Сетевые политики (egress)

- Агент может ходить **только** к `gip-mcp-gateway` (внутренняя сеть).
- Внешний egress (интернет, сторонние API) **заблокирован** на уровне
  инфраструктуры.
- Если агенту нужен внешний сервис (Telegram, почта) — это делается
  **через `gip-mcp-gateway`**, а не напрямую.

**Референс:** NVIDIA NemoClaw (OpenShell, Network Policies, Sandbox
Hardening, Policy Presets).

### Факт реализации (шаг 4.3, 09.12.2026)

Слой реализован: сервис `gip-mcp-gateway` — отдельный контейнер
(`gip-mcp-gateway/`, образ `python:3.12-slim`, **без** SQLAlchemy/asyncpg/
psycopg2), MCP SDK `mcp==1.30.0`, FastMCP + Streamable HTTP, `GET /healthz`
без auth, MCP — по `/mcp` под `Authorization: Bearer <GATEWAY_AGENT_TOKEN>`.

- **Ровно три Tool:** `read_rfi_remarks`, `create_rfi`, `send_notification`;
  профиль `agent_rfi` (`GATEWAY_AGENT_PROFILE`) разрешает все три, вызов вне
  профиля/несуществующий Tool отклоняется без обращения к backend.
- **Канал к данным — только HTTP:** сервисный JWT HS256 (`GATEWAY_TOKEN_SECRET`,
  scope `rfi:read`/`rfi:write`/`agentlog:read`/`agentlog:write`) на новую
  внутреннюю поверхность `backend /api/agent-gateway/*` (`require_gateway_scope`:
  401 без токена, 403 без scope); SQL и новых репозиториев нет.
- **Изоляция:** compose-сеть `agent_net` (`internal: true`) только для
  `backend` + `gateway`; host-порт не публикуется; `read_only: true`,
  `tmpfs /tmp`, `cap_drop: [ALL]`, `no-new-privileges`, `user 10001:10001`,
  лимиты `cpus: 0.5` / `memory: 256M`.
- **Аудит:** журнал вызовов — JSON-строка в stdout на каждый Tool (`tool`,
  `args` с маскированием token/secret/password/authorization, `status`,
  `duration_ms`, `request_id`); бизнес-записи — в `AgentLog` (внешней доставки
  уведомлений нет, Telegram отложен).

### 7.7. Контур спайна (шаг 5.2)

**Порт:** `domain/ports/spine_port.py` — единственный выход в СОД
(`SpinePort.send`), транспорт без БД. **Адаптер:** `adapters/spine/client.py`
(httpx, Bearer из `.env`, scopes-префлайт, ретраи `base·2^n` + jitter с
лимитом, маскирование токена).

**Журнал:** `domain/services/spine_call_service.py` — на каждую попытку пишет
`spine_call_log` (контракт, направление, `external_ids`, статус, длительность,
ошибка, `http_status`, `request_id`); пропуски без сети — `record_skipped`.
Классы ошибок различают исходы контракта, а не сваливают их в «недоступен»:
`SpineNotFoundError` — 404 (§2.3, «источника нет»), `SpineAuthError` — 401,
`SpineScopeError` — 403, `SpinePayloadRejectedError` — 400/422,
`SpinePayloadConflictError` — 409, `SpineUnavailableError` — транспорт, таймаут,
5xx. Текст ошибки HTTP несёт код, `reason_phrase`, URL и краткую причину из
конверта §2.2 (`error`/`detail`), без токена; пустое тело даёт «пустой ответ»,
а не пустую строку.

**Очередь:** `spine_outbox` + `SpineOutboxService` — отказ СОД не блокирует
производственный контур; дедуп по `call_key`, supersede по режиму/решению,
`reset_dead`, догонка статусов решения/плана.

**Синхронизация:** `SpineSyncService` — К1 вниз (`push_backlog_items`, режимы
`all` — утверждение состава ГИПом, `trace` — элементы плана решения), К1 вверх
(`pull`/`ingest` в `ExternalIdLink`), К2 (`push_release_stage_calendar`).
Идемпотентность: ключ строки реестра `external_id + payload_version` (хранимая
форма — хеш), ключ вызова `call:` + sha256 тела; внутренние UUID в payload не
передаются.

**Область этапа в К2 (пакет Г9, контракт ред. 2.5 §5.2/§5.2.1):**
`ReleaseStage.section_codes` уходит в СОД полем `section_scope: string[]` —
**кодами** разделов К0-a без наименований (`order`, `parent_code`,
`canonical_mark` в этап не переезжают: разделы — правда СОД, ГИП ссылается,
§5.7). Схема сообщения — `k2-stage-v1`; путь `/projects/{code}/release-stage/
sync/` и scope `release-stage:sync` не менялись. Правила груза — одна чистая
функция `value_objects/release_stage_scope.py::section_scope_payload`: `[]` →
поля **нет** («все разделы»; пустой массив не отправляется никогда), `null` тоже
не отправляется, непустой список — `trim` + дедупликация с сохранением порядка;
«все коды пусты» → `ValueError` → `400` до сети (молча расширить ограничение до
«всех разделов» запрещено §5.2.1). Груз несёт все обязательные поля §5.2 —
включая `status` (без него приёмная сторона отвечает `422`), плановые и
фактические границы. Разбор отказа — по конверту §2.2, тем же механизмом, что в
Г11: `SpineSyncService` ловит `SpinePayloadConflictError`, и
`classify_section_scope_refusal` различает **три** смысла одного кода —
`state_conflict` + `details.unknown_section_codes` (исход `unknown_sections`,
текст «раздел не найден в СОД — обновите состав (К0-a) и повторите» + полный
список кодов), `state_conflict` + `details.reason="external_id_object_mismatch"`
(исход `external_id_mismatch`: идентификатор занят другой записью §7.1, состав
здесь не поможет) и `state_conflict` без распознанного `reason` (исход
`unrecognized_state_conflict`: честное «причина не детализирована»); четвёртый
смысл — `idempotency_conflict` (§5.5) — идёт прежним путём `errors.py`. Оба пути
отправки К2 (`/release-stages/{id}/sync` и `/management-decisions/{id}/send`)
переносят исход одним помощником роута; `status="queued"` ставится только при
непустом `outbox_ids`, иначе `failed`. Роут отдаёт `409` через `JSONResponse`, а
не `raise`: иначе `get_db_session` откатил бы строку `spine_call_log`. В
`spine_outbox` такой отказ **не** ставится — это решение СОД по факту состава, а
не недоставка; повторять его из очереди вслепую нельзя.

**Зеркало К0 (контракт ред. 2.1, шаги Г4/Г5):** `pull_sections(project_code)` —
К0-a: состав разделов приходит **из СОД** и перезаписывает `project_sections`
(П1: ГИП собственной правды по разделам не ведёт). `name`/`order` заменяются
данными снимка, исчезнувший код **не удаляется** — `mirror_state='archived'`,
а при ссылках из фактов ГИП — `orphan_referenced` + диагностика. Снимок,
равный зеркалу, второй раз не применяется; отклонённый конверт не меняет
ничего. `pull_presets(stage, object_type)` — К0-b: пресет-образец по паре
«стадия + тип объекта», **только чтение** (образец, не правда проекта; запись
пресетов — шаг Г1). `object_type` проекта — тоже зеркало значения СОД.
Разбор — чистые функции `spine_pull_validation.py` (`parse_k0_sections`,
`parse_k0_preset`), домен без I/O. Устойчивость разбора (живой прогон
12.12.2026): `object_type` может отсутствовать, быть `null` или прийти пустой
строкой — состав применяется, «тип объекта неизвестен» остаётся замечанием
(`K0SectionsPullResult.object_type is None`, диагностика и графа `error` строки
`from_sod`), проект не получает выдуманного значения, пресет по нему
недоступен; неизвестное непустое значение — по-прежнему отказ снимка.
Исходы применения (`ok`/`duplicate`/`rejected`/`skipped`/`not_found`/
`unavailable`) отдаются роутами `POST /api/spine/projects/{project_code}/pull/k0-sections`
и `/spine/pull/k0-presets` (ГИП/`ADMIN`; у К0-a — ещё и членство в проекте;
код проекта приходит путём, владельца разрешает гвард изоляции), отказ
возвращается `JSONResponse`, а не `raise`: иначе `get_db_session` откатил бы
строку журнала.

**Стадия и признаки задания (ред. 2.5, §3.1/§3.2/§3.4, §8 Г4/Г5):**
`pull_sections` применяет к проекту `project_stage` снимка (`PP`/`PD`/`RD`,
legacy `P` → `PD` на границе чтения) — стадия такая же правда СОД, как состав,
и ГИП источником не становится; неизвестная стадия (в т.ч. `ЭП`) отклоняет
снимок **целиком до записи** (`rejected`, `422`), поэтому `500` и подмены на
`PD` нет. Факт применения виден в `K0SectionsPullResult.stage`/
`stage_changed`, строкой диагностики и `logger.info`. Признаки задания тоже
хранятся и перезаписываются значением СОД: `projects.object_type_source`
(`sod`/`gip`) и у разделов `project_sections.origin` (`preset`/`manual`/
`assigned`) + `assigned_by_label`/`assigned_at` (спутники только у
`assigned`; у прочих значений обнуляются). Семантика «не сообщили»
(`null`/нет поля) известное значение не стирает — та же, что у `object_type`.
Запись признаков идёт через доменные методы `ProjectSection.apply_mirror`/
`apply_provenance`, поэтому §3.4 («СОД побеждает») действует и на них.

**Решения со следом:** `ManagementDecisionService` + `implementation_plans`/
`implementation_plan_items`; «решение без следа вниз не передаётся»; статусы
proposed → approved → sent → implemented → verified.

**Задание сверху (пакет Г11, контракт ред. 2.5 §1.4/§3.7):**
`SpineAssignmentService` — **единственный исходящий поток, в котором ГИП
меняет правду СОД**, и потому исключение, а не режим: задать пустой в СОД
`object_type` либо раздел/марку вне набора. Один вызов — ровно один объект
(пакетной отправки нет); обязательны `reason`, `initiator_label`
(отображаемое имя пользователя ГИП, не UUID) и `assigned_at` (момент
решения); `external_id` = `gip-assign-<hex16>` и выводится из существа
решения (проект, вид, значение, наименование, основание), поэтому присвоен
один раз и не переиспользуется для другого решения. **Груз задания (тело
§3.7 вместе с `assigned_at`) фиксируется один раз** в `spine_assignment` и
при повторе отправляется байт-в-байт тем же: `assigned_at` входит в факт и в
`payload_hash` на стороне СОД, поэтому пересчёт момента на каждый вызов давал
бы тот же `external_id` с другим хешем → `409 idempotency_conflict`, который
человек читал бы как ложное «в СОД уже задано другое значение» (аудит Г11,
B1); та же запись хранит **разобранный исход** (`applied`/`duplicate`/…), и
повтор гасится только доказанным успехом — `2xx` без понятного статуса
повтор не гасит (аудит Г11, M2). Схема сообщения `k6-assignment-v1`, путь
`/projects/{code}/assignments/sync/`, write-scope `project:assign`; значения
домена — `value_objects/spine_assignment.py` (payload §3.7, исходы
`applied`/`duplicate`/`value_already_set`/`idempotency_conflict`/
`reason_required`/`rejected`/
`forbidden`/`unauthorized`/`not_found`/`unavailable`/`skipped`/
`unexpected_response`/`invalid_assignment` и человеческие тексты к ним).
Очередь `spine_outbox` **не используется**: задание — решение человека с
основанием, а не поток состояния; недоставленное показывается человеку как
недоставленное. Оба вида `409` различимы: `state_conflict` с
`details.reason="value_already_set"` читается человеком как расхождение
(«разберите расхождение», показывается и `details.current_value`), а
`idempotency_conflict` — как «это задание уже отправлялось, ответ не дошёл,
сверьте состав проекта»; разбор идёт по конверту §2.2 (`code`/`details`),
который адаптер теперь сохраняет и для не-2xx. Отказы возвращаются
`JSONResponse`, чтобы транзакция зависимости не откатила строку журнала.
Роут — `POST /api/spine/projects/{project_code}/assignments`
(ГИП/`ADMIN` + членство; код проекта в пути, поэтому гвард его не сопоставляет
— членство проверяет обработчик). Колонка `spine_call_log.contract` —
PG-enum `spine_contract`, значение `K6` добавлено ревизией `f3c4d5e6a7b8`
(`ALTER TYPE … ADD VALUE`); таблица `spine_assignment` (+ PG-типы
`assignment_kind`/`assignment_outcome`) — ревизией `7c1d9e3a5b02`.

**Артефакты:** `SpineArtifactService` — только зона `exchange`, presigned GET
TTL ≤ 900 с, выдача журналируется.

### 7.8. Двойная запись владельца (П-1) и атомарные правила разделов (П-4/П-5)

**Владелец проекта — два носителя, пишутся вместе.** `projects.owner_user_id`
(deprecated, решение D2) и членство `project_members(role_in_project='gip')`
обязаны появляться и меняться **одной операцией**. Точка входа одна —
доменный `ProjectService` (`domain/services/project_service.py`):

- `create_project(...)` — сначала проект, затем членство владельца; оба запроса
  в одной транзакции сессии запроса (`commit` делает `get_db_session`), поэтому
  «членство не записалось» = «проект не создан»;
- `change_owner(project_id, new_owner_id, *, actor)` — порядок продиктован
  частичным `uq_project_members_one_gip`: **понизить прежнее `gip` до
  `observer`** → записать `owner_user_id` → выдать `gip` новому владельцу;
- **актор обязателен, право проверяется в домене** (аудит безопасности F-1):
  `ADMIN` (роль или deprecated-флаг), текущий владелец, участник с ролью `gip`,
  а для проекта **без владельца** — глобальная роль `GIP`/`ORG_HEAD`
  (легаси-путь `bootstrap_admin --assign-legacy-projects`). `GROUP_LEAD` и
  `OBSERVER` не проходят: смена владельца выдаёт роль `gip`, то есть повышает в
  правах; полноценный `can()` — R3.2. Цель проверяется до записи: нет
  пользователя → 404, деактивирован → 409 (а не `IntegrityError` → 500);
- `new_owner_id=None` **запрещён** (`ProjectOwnerRequiredError`): проект без
  `owner_user_id` не имеет и `gip`-членства, после R3.1 (П-3) он стал бы
  невидим всем, кроме администратора, а прежний владелец, понижённый до
  `observer`, сохранил бы чтение. Закрытие/удаление проекта — отдельная
  операция, а не обнуление владельца.

**Почему понижение, а не удаление членства.** Членство — факт участия в
проекте, а не только след владения. После R3.1 действует П-3 (fail-closed):
нет строки — нет доступа, поэтому удаление молча выкинуло бы человека из
проекта. Понижение до `observer` сохраняет чтение и оставляет след «человек в
проекте был»; роль `group_lead`/`observer` прежнего владельца не трогается —
она не следствие владения.

**Инвариант вместо разового backfill.** M2 создала членства один раз; теперь
инвариант «`owner_user_id IS NOT NULL` ⇒ членство **этого же** пользователя с
`role_in_project='gip'`» проверяется тестом
(`test_project_members.py::test_owner_membership_invariant_holds`) и
поддерживается единственным путём записи. Проекты без владельца (25
легаси-проектов) инвариантом не покрываются — членства им не требуется.

**Идемпотентность.** `ProjectMemberRepository.upsert` — `INSERT … ON CONFLICT
(project_id, user_id) DO UPDATE` по бизнес-ключу членства: повторная обработка
(тот же проект, повторный бэкфилл, смена владельца на того же пользователя) не
создаёт дубль и не падает от `IntegrityError`.

**Разделы: проверка ссылок внутри DML.** Решение «удалять / переименовывать»
принимает сам запрос: `DELETE … WHERE NOT EXISTS (ссылки) RETURNING id`
(`ProjectSectionRepository.delete_if_unreferenced`) и
`UPDATE … SET code = … WHERE NOT EXISTS (ссылки) RETURNING id`
(`rename_code_if_unreferenced`). Отдельного `SELECT`-счётчика перед записью
больше нет: он оставлял окно TOCTOU (замечание M-3 аудита). `count_references`
остаётся только для числа в тексте 409. Метода `delete(section_id)` в порте
разделов **нет намеренно** — удаление без проверки ссылок обходило бы П-5.
Остаточное окно до ревизии M4: запрет держится на DML-условии, а не на FK.
`NOT EXISTS` видит **закоммиченные** факты, но не факт, вставленный параллельной
транзакцией и закоммиченный **после начала инструкции** (снимок READ COMMITTED
берётся в начале команды) — для такого случая остаётся висячий `section_code`.
Жёсткую гарантию даст составной FK `(project_id, section_code)` в M4 (R1.6) либо
связка `FOR UPDATE` раздела + `FOR SHARE`-валидатор кода на всех путях записи
факта. До него сервис после отказа перепроверяет ссылки и в вырожденном случае
отказывает (409), а не удаляет раздел.

---

## 8. Что нельзя нарушать (чек-лист для ИИ)

- ❌ Не импортировать FastAPI / SQLAlchemy в `domain/`.
- ❌ Не использовать `try/except` для валидации (только Pydantic + доменные правила).
- ❌ Не вызывать `session.commit()` вручную (это делает `get_db_session`).
- ❌ Не коммитить в `main` напрямую.
- ❌ Не добавлять новые зависимости без согласования.
- ❌ Не менять `.env` и секреты.
- ❌ Не переписывать архитектуру без согласования.
- ✅ Использовать `type X` в TS (verbatimModuleSyntax).
- ✅ Запускать Alembic **из `backend/`**, не из корня.
- ✅ Тесты — в стиле проекта (AsyncMock, pytest-asyncio).

---

## Пакет 1 управленческих методик (backend + UI, 17.12.2026)

Методы встроены как **линзы над существующими данными**, а не как новые разделы
продукта (DOMAIN §2: «система предлагает — ГИП утверждает»):

| Слой | Что добавлено |
|------|---------------|
| Домен (сущности) | `entities/raci_assignment.py`: `RaciAssignment`, `RaciInvariantError`, `validate_raci_invariants` (ровно один `accountable` на объект; у роли ровно один субъект `user_id` xor `section_code`; без дублей); `Task.priority: int \| None`; `BacklogItem.smart_warnings` (транзиентное поле) |
| Домен (enum'ы) | `RaciObjectType` (`task`/`backlog_item`/`decision`), `RaciRole` (`accountable`/`consulted`/`informed`), `PriorityQuadrant` (`do_now`/`schedule`/`delegate`/`later`) — `value_objects/enums.py` |
| Домен (сервисы) | `raci_service.py`: `RaciService` — замена набора ролей задачи целиком, инварианты, автопредложение по разделам ПП № 87 × участникам проекта (не сохраняется без утверждения); `priority_matrix_service.py`: `PriorityMatrixService` — read-only проекция Эйзенхауэра, `PRIORITY_MATRIX_URGENT_WORKING_DAYS = 3`, `working_days_until`, `quadrant_for`; `rule_based_goal_validator.py`: `smart_goal_warnings`; `backlog_item_service.py`: `smart_warnings` |
| Порты/адаптеры | `RaciAssignmentRepository` (порт) → `SqlAlchemyRaciAssignmentRepository` (таблица `raci_assignments`, полиморфная пара `object_type, object_id` без FK); модель `adapters/db/models/raci_assignment.py`; `tasks.priority` в модели и маппингах |
| Приложение (DTO) | `dto/raci.py` (`RaciRoleInput`, `TaskRolesReplace`, `RaciAssignmentRead`, `RaciProposalRead`, `TaskRolesRead`), `dto/priority_matrix.py`, `ValidationResult.warnings`, `TaskRead/TaskUpdate/TaskBase.priority` |
| API | `GET/PUT /api/tasks/{task_id}/roles` (роутер `tasks`, те же `AUTH_GUARDED` + `ROLE_GUARD`), `GET /api/projects/{project_id}/priority-matrix` (роутер `matrix`); 404 — нет задачи, 422 — нарушен инвариант |
| БД | миграция `f3a8c2d7b1e4` (additive): `tasks.priority` + CHECK 1–5, таблица `raci_assignments`, enum-типы `raci_object_type` / `raci_role`, частичный уникальный `uq_raci_assignments_accountable` |
| UI (коммит `dee7615`) | `frontend/src/components/TaskRaciPanel.tsx` — блок в строке задачи (`TaskList.tsx`); `PriorityMatrixPanel.tsx` — карточка на `ProjectPage.tsx`; SMART-предупреждения в `GoalCard.tsx`; API-клиенты `tasksApi` / `matrixApi` / `projectsApi`, хуки `useTasks` / `useMatrix` / `useProjects`. Новых экранов нет |
| Правки по ревью (17.12.2026) | закрытые задачи (`DONE`/`CANCELLED`) в проекцию Эйзенхауэра не входят (`_TERMINAL_TASK_STATUSES` в `priority_matrix_service.py`; срочность от блокирующего RFI для них не считается); `PUT /api/tasks/{task_id}/roles` с `{"assignments": []}` снимает все роли задачи — инвариант «ровно один `accountable`» действует для непустого набора |

**Что НЕ делается сознательно:** ручной ввод квадранта и RACI-анкеты (проекция
и предложение — из данных); SMART-предупреждения не меняют `verification_status`
(решение владельца Д4); R не дублируется в `raci_assignments` — он остаётся в
`tasks.assignee_id` (решение Д1).

---

## Пакет 2 управленческих методик (backend, 17.12.2026, ветка `feat/management-methods-p2`)

Основание: `docs/tasks/management_methods_plan.md` §4 «Пакет 2», онтология
DOMAIN §6.1–§6.2 (ред. 1.6 — точечное дополнение вместе с кодом). Методы —
**линзы над фактами проекта**, а не новые разделы: сбой — это факт (замечание
протокола, отклонённое предъявление, стоп-сигнал, просроченная задача),
разбор начинается с привязки к нему.

| Слой | Что добавлено |
|------|---------------|
| Домен (сущности) | `entities/root_cause.py`: `RootCauseNode`, `RootCauseInvariantError`, `normalize_root_cause_text` / `normalize_root_cause_category` / `normalize_source_key`, `validate_parent_link` (родитель — то же дерево, глубина ≤ `ROOT_CAUSE_MAX_DEPTH = 8`), `validate_root_cause_promotion` (корневая — только лист, прежняя пометка снимается); `entities/corrective_action.py`: `CorrectiveAction`, `CorrectiveActionInvariantError`, `normalize_corrective_action_formulation`, `validate_action_anchor` (ровно один якорь), `ensure_transition` (`proposed → approved \| rejected`, `approved → done`) |
| Домен (enum'ы) | `CauseSourceType` (`remark`/`stop_flag`/`overdue_task`/`presentation_rejected`), `CorrectiveActionState` (`proposed`/`approved`/`rejected`/`done`) — `value_objects/enums.py` |
| Домен (сервисы) | `root_cause_service.py`: `RootCauseService` (`list_tree`, `add_node`, `mark_root_cause`; факт-источник проверяется до записи: протокол `presentation_outcomes` → этап → проект, стоп-сигнал → ревизия → документ → проект, просроченная задача — срок истёк и не закрыта, `overdue_violation`), `RootCauseTree`; `corrective_action_service.py`: `CorrectiveActionService` (`create`, `approve` → черновик `Goal` (`PLAN`) или `Task` (`NOT_STARTED`, `source="corrective_action"`) в том же проекте + связь; повторный `approve` → инвариант; `reject`, `complete`), `APPROVE_TARGETS`; `cycle_review_service.py`: `CycleReviewService` — **read-only** «Check» (`K4Facts`, `CoverageFacts`, `OutcomeFacts`, `CycleReviewView`, `diagnostics` вместо выдуманных нулей — DOMAIN §4.4.1) |
| Порты/адаптеры | `RootCauseRepository` → `SqlAlchemyRootCauseRepository` (таблица `root_cause_nodes`), `CorrectiveActionRepository` → `SqlAlchemyCorrectiveActionRepository` (`corrective_actions`); модели `adapters/db/models/root_cause.py`, `corrective_action.py`; `PresentationOutcomeRepository.get_by_id` (протокол по UUID — источник дерева); порты и репозитории зарегистрированы в `__init__.py` |
| Приложение (DTO) | `dto/root_cause.py`: `RootCauseNodeCreate` / `RootCauseNodeRead` / `RootCauseTreeRead`, `CorrectiveActionCreate` / `CorrectiveActionApprove` / `CorrectiveActionRead`, `K4FactsRead`, `CoverageFactsRead`, `OutcomeFactsRead`, `CycleReviewRead` |
| DI | `dependencies.py`: `get_root_cause_repo` / `get_corrective_action_repo`, `get_root_cause_service` / `get_corrective_action_service` / `get_cycle_review_service` (+ `*Dep`-алиасы) |
| API | роутер `routes/root_causes.py` (8 операций: `GET/POST /api/projects/{project_id}/root-causes`, `POST /api/root-causes/{node_id}/mark-root`, `GET/POST /api/projects/{project_id}/corrective-actions`, `POST /api/corrective-actions/{action_id}/approve\|reject\|complete`) — `AUTH_GUARDED` + `ROLE_GUARD`; `GET /api/release-stages/{release_stage_id}/cycle-review` — в роутере `release_stages`; роутер подключён в `main.py`. `access.py`: `OWNERSHIP_PATH_PARAMS` += `node_id`, `release_stage_id`; в `enforce_ownership` ветки `node_id` (узел → проект), `release_stage_id` в path (этап → проект) и `action_id` под `/api/corrective-actions` (своё хранилище, разводится путём); чужой объект → `404 Объект не найден` (fail-closed), нарушение инварианта → `422` |
| БД | миграция `c4e6a9d2f8b1` (additive, обратимая, revises `f3a8c2d7b1e4`): таблицы `root_cause_nodes`, `corrective_actions`; enum-типы `cause_source_type`, `corrective_action_state`; CHECK `ck_root_cause_nodes_depth_range`, `ck_root_cause_nodes_text_not_empty`, `ck_corrective_actions_anchor`, `ck_corrective_actions_formulation_not_empty`; частичный уникальный `uq_root_cause_nodes_one_root` (`COALESCE(source_key, '')` WHERE `is_root_cause`); индексы `ix_root_cause_nodes_project/source/parent`, `ix_corrective_actions_project/root_cause/release_stage`. Применена на dev-БД, `alembic heads` → `c4e6a9d2f8b1` |
| Тесты | `test_root_cause_domain.py`, `test_root_cause_service.py`, `test_corrective_action_service.py`, `test_cycle_review_service.py`, `test_root_causes_routes.py` (httpx.AsyncClient + ASGITransport, гварды **живые** — подменяются только актор, сессия, сервисы и репозитории); `test_auth_coverage.py` — счётчик операций 121 → 129 (+8); `test_permission_gate.py` — роутеров под `ROLE_GUARD` 26 → 27, с гейтом 23 → 24 |
| Синхронные доки | `DOMAIN.md` (ред. 1.6: §6.1, §6.2), `DATABASE.md` (2.10: §2.48, §2.49), `API.md` (1.9: §21h + счётчики групп), `TASKS.md`, `CONTEXT.md` |

**Что НЕ делается сознательно:** отдельного экрана «разбор сбоя» нет (линза —
блок в карточке факта); ИИ-предложение формулировок причин — отдельный шаг
(§9.6), не пакет 2; `cycle-review` ничего не пишет и не выдумывает (нет данных —
`null`/нули + `diagnostics`); действие не создаёт приказ — `approve` даёт
**черновик** `Goal`/`Task`, решение о работе принимает ГИП.

---

**Конец ARCHITECTURE.md.**
