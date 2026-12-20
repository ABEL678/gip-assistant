# Спека пакета T16 (R1) — Mock-провайдер, светофор без фолбэка, журнал вызовов LLM

**Статус:** draft → к реализации (шаг 1 R1 исполнен: спека пакета)
**Дата:** 20.12.2026
**Ветка:** `feat/mvp3-t16-llm-journal` от `origin/main` = `9debf3d`
**Основание:** `MVP3_EXECUTION_PLAN.md` §4 (R1 — остаток T16); исходная спека `Спека_доработки_ГИП-Ассистент_до_MVP-3.md` T16; решение владельца **ОВ-1** (до отдельной спецификации обезличивания связка `yellow × внешний LLM` запрещена — отказ без фолбэка); `DOMAIN.md` §9.6 (блоки «а», «б»); `docs/ai-harness-requirements.md` §6 п. 5; `AGENTS.md` (Периметр данных); `docs/specs/README.md` (стандарт 12 разделов).
**Роль пакета:** закрыть Этап 0 ИИ-слоя: детерминированный mock-провайдер для dev/CI, полная матрица светофора «уровень × провайдер» с отказом вместо фолбэка, журнал каждого вызова LLM `LLMCallLog` (только метаданные), read-only API журнала для администратора. Секция журнала на `AdminLLMPage` — отдельная фаза (frontend) после приёмки ветки дизайна; она входит в DoD пакета (см. §9 и «Definition of Done»).

> Термины документа: **внешний** провайдер = `LLMProvider.OPENAI_COMPATIBLE` (единственный внешний в коде: provod.ai, Cloud.ru); **локальные** = `LLMProvider.QWEN` и `LLMProvider.MOCK` (в процессе backend, без сети).
> В этом документе нет production-кода: только спецификация. Всё, что ниже, — требование к реализации шагов 2–6 плана §4.9.

---

## 1. Что делаем

**Одно предложение:** добавляем в существующий LLM-контур детерминированный `MockProvider`, чистую доменную политику маршрутизации `(DataSecurityLevel, LLMProvider) → allowed | refusal`, metadata-only журнал `LLMCallLog` (пишется на успех, отказ и ошибку, переживает откат транзакции запроса) и read-only админ-API журнала `GET /api/admin/llm/calls`; UI-секция «Журнал вызовов LLM» на `AdminLLMPage` — отдельной frontend-фазой.

**Ценность:** (1) dev/CI получают предсказуемого провайдера без сети; (2) запрещённая связка «уровень проекта × провайдер» всегда даёт явный отказ с причиной, не тратит ключ и не строит адаптер; (3) каждый вызов и каждый отказ видны администратору; (4) в БД не попадают тексты промптов/ответов и ключи.

### 1.1. Факты текущего кода (baseline `origin/main` `9debf3d`) — проверено чтением

| Факт | Где |
|---|---|
| Порт: `LLMProviderError(RuntimeError)`; `LLMProviderPort(ABC)`: `generate(prompt, system_prompt=None, *, project_id) -> str`, `health_check() -> bool`, `aclose()` / `invalidate()` (no-op по умолчанию). `project_id` обязателен. | `backend/src/domain/ports/llm_provider.py` |
| `LLMProvider(StrEnum)`: `QWEN = "qwen"`, `OPENAI_COMPATIBLE = "openai_compatible"`. `DataSecurityLevel(StrEnum)`: `GREEN/YELLOW/RED` = `green/yellow/red`. | `backend/src/domain/value_objects/enums.py` (классы `LLMProvider`, `DataSecurityLevel`) |
| PG-типы: `llm_provider` (enum `'qwen','openai_compatible'`), `data_security_level` (enum `'green','yellow','red'`). | миграция `65999c8dbf97_add_llm_settings_and_data_security_level.py` |
| `RuntimeLLMAdapter`: TTL-кэш 60 c (`clock`, `ttl_seconds`, `adapter_factory`), загрузка проекта → активных настроек → светофор → `_acquire_adapter` (там читается ключ и строится адаптер) → `generate`. Светофор сейчас: только `RED × OPENAI_COMPATIBLE` → `ValueError("LLM запрещён: проект в красной зоне (data_security_level=red)")`. `yellow × cloud` разрешён. | `backend/src/adapters/llm/runtime.py` |
| `health_check()` никогда не бросает; при отсутствии настроек — `False`. Журнала вызовов нет. | там же |
| `LLMSettingsModel` (`llm_settings`): `provider` (enum `llm_provider`, `create_type=False`), `model_name`, `base_url`, `api_key_encrypted`, `api_key_last4`, `params`, `is_active`; partial unique `idx_llm_settings_active`. | `backend/src/adapters/db/models/llm_settings.py` |
| `LLMSettingsService._require_base_url` требует `base_url` только для `OPENAI_COMPATIBLE`; `api_key` необязателен. | `backend/src/domain/services/llm_settings_service.py` |
| Валидация `mock` без `base_url`/ключа проходит `LLMSettingsService` без правок (ветка только про `OPENAI_COMPATIBLE`). | там же, `_require_base_url` |
| `RuntimeLLMAdapter` собирается в `bootstrap.Container` с тремя async-загрузчиками (`load_active_llm_settings`, `load_llm_api_key`, `load_project_for_llm`), каждый открывает короткоживущую `AsyncSessionLocal()`; наружу — `get_container().llm_provider` → `dependencies.get_llm_provider` → `LLMProviderDep`. | `backend/src/bootstrap.py`, `backend/src/adapters/api/dependencies.py` (строки 398–407) |
| `get_db_session`: `async with AsyncSessionLocal() as session: yield session; await session.commit()`; на исключении — `await session.rollback(); raise`. | `backend/src/adapters/api/dependencies.py` (строки 195–211) |
| Прецедент «запись, которая обязана пережить откат запроса»: `SqlAlchemyEmailVerificationRepository.register_failed_attempt` пишет **своей** сессией (`counter_session_factory: async_sessionmaker[AsyncSession] | None = None`, по умолчанию `AsyncSessionLocal`), внутри `async with self._counter_sessions() as counter_session: … await counter_session.commit()`; в docstring — ссылка на аудит B-1. | `backend/src/adapters/db/repositories/email_verification_repo.py` (строки 24–120) |
| Прецедент «enum += значение» отдельной ревизией: `f3c4d5e6a7b8_spine_contract_k6.py` — `ALTER TYPE … ADD VALUE IF NOT EXISTS`, downgrade пересоздаёт тип и **отказывает**, если есть строки со значением. | `backend/alembic/versions/f3c4d5e6a7b8_spine_contract_k6.py` |
| Актуальная голова Alembic (одна): `c7d3e5f9a1b2` (`c7d3e5f9a1b2_section_executor_plans.py`). | `backend/alembic/versions/` |
| Админка LLM: `APIRouter(prefix="/api/admin/llm", tags=["admin-llm"], dependencies=[Depends(require_admin)])`; `require_admin` → `403 "Требуется администратор"` для не-`ADMIN`, нет токена → `401`. | `backend/src/adapters/api/routes/admin_llm.py`, `dependencies.py` (`require_admin`) |
| `AdminLLMPage.tsx`: `PROVIDER_LABELS: Record<LLMProviderName, string> = { qwen, openai_compatible }`, селект провайдера из двух опций; `adminLlmApi.ts`: `LLMProviderName = "qwen" | "openai_compatible"`. | `frontend/src/pages/AdminLLMPage.tsx`, `frontend/src/api/adminLlmApi.ts` |
| Runtime-тесты: 22 теста в `backend/tests/test_runtime_llm_adapter.py`; `_runtime(...)` собирает `RuntimeLLMAdapter(load_settings, load_key, load_project, ttl_seconds=60.0, clock=…, adapter_factory=…)`; есть `test_yellow_cloud_allowed` и `test_red_cloud_blocked_before_key_and_factory`. | `backend/tests/test_runtime_llm_adapter.py` |
| `LLMCallLog` в коде отсутствует (0 вхождений), `MockProvider` отсутствует. | grep по `backend/src` |

**Расхождение с целевым контрактом DOMAIN §9.6 (фиксируем явно, не сглаживаем):** DOMAIN §9.6 описывает будущий контракт `LLMProvider.complete(messages, schema, options) -> LLMResult` с `usage.tokens_in/out`, `prompt_version`, `correlation_id` и именем `SensitivityLevel`. В коде сегодня — `generate(prompt, system_prompt, *, project_id) -> str` и `DataSecurityLevel`. **R1 порт не ломает:** `LLMProviderPort` остаётся как есть; `LLMCallLog` R1 хранит подмножество метаданных (`provider`, `model_name`, `sensitivity`, `outcome`, `reason`, `created_at`, `project_id`) без `tokens_*`/`prompt_version`/`correlation_id` (они появятся вместе с контрактом `LLMResult`/навыками, T17+). Enum чувствительности остаётся `DataSecurityLevel`; синоним `SensitivityLevel` в R1 не вводится (см. §10).

---

## 2. Сущности

Домен чистый: только `abc`, `dataclasses`, `enum`, `uuid`, `datetime`, `hashlib`. Без FastAPI/SQLAlchemy/Pydantic.

### 2.1. `LLMCallLog` — запись журнала вызова LLM (append-only, только метаданные)

Файл: `backend/src/domain/entities/llm_call_log.py`.

| Поле | Тип | Обяз. | Смысл |
|---|---|---|---|
| `id` | `UUID` | да | PK; `default_factory=uuid4` |
| `project_id` | `UUID \| None` | да (может быть `None` только после удаления проекта) | проект, в контексте которого шёл вызов |
| `provider` | `LLMProvider \| None` | нет | провайдер из активной настройки на момент вызова; `None`, если настройка не загрузилась |
| `model_name` | `str \| None` | нет | `model_name` настройки на момент вызова (снимок; не FK) |
| `sensitivity` | `DataSecurityLevel \| None` | нет | `Project.data_security_level` на момент вызова |
| `outcome` | `LLMCallOutcome` | да | `ok` / `refused` / `error` |
| `reason` | `str \| None` | нет | код причины (`LLMCallReason`); `None` для `ok` |
| `created_at` | `datetime \| None` | да (в БД NOT NULL) | время записи (server default `now()`) |
| `updated_at` | `datetime \| None` | да (в БД NOT NULL) | `TimestampMixin`; для append-only строки равен `created_at` |

**Инварианты:**
- текстов промпта, системного промпта, ответа модели, API-ключа (ни plaintext, ни ciphertext) в сущности и таблице **нет**;
- `outcome == ok` ⇒ `reason is None`; `outcome in (refused, error)` ⇒ `reason` — непустой код из `LLMCallReason`;
- запись не обновляется и не удаляется приложением (append-only);
- `provider`/`model_name`/`sensitivity` — **снимок на момент вызова**, не ссылки: настройки и проект могут измениться/исчезнуть, история не переписывается.

### 2.2. `LLMCallOutcome` — исход вызова

Файл: `backend/src/domain/value_objects/enums.py` (рядом с `LLMProvider`, `DataSecurityLevel`).

```python
class LLMCallOutcome(StrEnum):
    """Исход вызова LLM в журнале (T16)."""
    OK = "ok"           # ответ получен
    REFUSED = "refused" # отказ политики светофора (адаптер/ключ не запрашивались)
    ERROR = "error"     # настройки/ключ/адаптер/вызов провайдера завершились ошибкой
```
PG-тип: `llm_call_outcome` (см. §3).

### 2.3. `LLMCallReason` — коды причин (не PG-enum)

Файл: `backend/src/domain/services/llm_routing.py` (рядом с политикой; реэкспорт не обязателен). `StrEnum`; в БД хранится строкой `String(64)` — набор кодов может расширяться без `ALTER TYPE` (это код причины, не состояние; исключение `users.role` не затрагивается).

| Код | `outcome` | Когда |
|---|---|---|
| `yellow_external_forbidden` | `refused` | `yellow × OPENAI_COMPATIBLE` (ОВ-1) |
| `red_external_forbidden` | `refused` | `red × OPENAI_COMPATIBLE` |
| `settings_unavailable` | `error` | нет активной настройки **или** ошибка загрузки настроек |
| `adapter_unavailable` | `error` | ошибка расшифровки ключа / сборки адаптера (`LLMProviderError` из `_acquire_adapter`) |
| `provider_error` | `error` | исключение из `adapter.generate` (сеть/HTTP/формат/таймаут — любое) |

### 2.4. `LLMRoutingDecision` и `LLMRoutingRefusal`

Файл: `backend/src/domain/services/llm_routing.py`.

```python
@dataclass(frozen=True)
class LLMRoutingDecision:
    allowed: bool
    reason: LLMCallReason | None = None   # для allowed — None
    message: str | None = None            # человекочитаемая причина отказа (для ошибки исключения)

class LLMRoutingRefusal(ValueError):
    """Отказ светофора. Наследник ValueError — совместимость с существующим ожиданием теста red×cloud."""
    def __init__(self, reason: LLMCallReason, message: str) -> None: ...
    # .reason: LLMCallReason, .message через str(exc)
```
`LLMRoutingRefusal` — подкласс `ValueError` осознанно: текущий тест `test_red_cloud_blocked_before_key_and_factory` ждёт `ValueError, match="красной зоне"` и остаётся зелёным без правки; будущие вызывающие, ловящие `ValueError` (RULES §2.5), увидят отказ. Текст для `red`: `"LLM запрещён: проект в красной зоне (data_security_level=red), внешний провайдер openai_compatible не допускается"`; для `yellow`: `"LLM запрещён: проект в жёлтой зоне (data_security_level=yellow), внешний провайдер openai_compatible не допускается до утверждения механики обезличивания"`.

### 2.5. `LLMCallLogPage` — страница журнала (доменный результат чтения)

Файл: `backend/src/domain/entities/llm_call_log.py` (или `domain/services/llm_call_log_service.py`).

```python
@dataclass
class LLMCallLogPage:
    items: list[LLMCallLog]
    total: int   # всего строк по фильтру (без limit/offset)
    limit: int
    offset: int
```

### 2.6. `MockProvider` — детерминированный провайдер для dev/CI

Файл: `backend/src/adapters/llm/mock.py`. Реализует `LLMProviderPort`; только stdlib `hashlib`; **никакой сети** (ни `httpx`, ни сокетов, ни чтения env). Контракт в §6.2.

---

## 3. Модель БД

### 3.1. Таблица `llm_call_log` (append-only, metadata-only)

Файл модели: `backend/src/adapters/db/models/llm_call_log.py` — `class LLMCallLogModel(Base, TimestampMixin)`. Регистрация: импорт в `backend/src/adapters/db/models/__init__.py` и имя в `__all__` (`"LLMCallLogModel"` рядом с `"LLMSettingsModel"`).

| Колонка | Тип SQLAlchemy | Null | Ограничения / default |
|---|---|---|---|
| `id` | `UUID(as_uuid=True)` (postgresql) | нет | PK, `default=uuid.uuid4` |
| `project_id` | `UUID(as_uuid=True)` | **да** | `ForeignKey("projects.id", ondelete="SET NULL")` — журнал переживает удаление проекта |
| `provider` | `Enum(LLMProvider, name="llm_provider", create_type=False, values_callable=lambda e: [x.value for x in e])` | да | снимок; без FK на `llm_settings` |
| `model_name` | `String(100)` | да | снимок `llm_settings.model_name` |
| `sensitivity` | `Enum(DataSecurityLevel, name="data_security_level", create_type=False, values_callable=lambda e: [x.value for x in e])` | да | снимок `projects.data_security_level` |
| `outcome` | `Enum(LLMCallOutcome, name="llm_call_outcome", create_type=False, values_callable=lambda e: [x.value for x in e])` | **нет** | значения `ok`,`refused`,`error` |
| `reason` | `String(64)` | да | код из `LLMCallReason`; `NULL` для `ok` |
| `created_at` | `DateTime(timezone=True)` (`TimestampMixin`) | нет | `server_default=func.now()` |
| `updated_at` | `DateTime(timezone=True)` (`TimestampMixin`) | нет | `server_default=func.now()`, `onupdate=func.now()` |

`__table_args__` (индексы объявляются в модели — иначе Alembic их не увидит):

```python
Index("idx_llm_call_log_created_at", "created_at", "id"),
Index("idx_llm_call_log_project_created", "project_id", "created_at"),
Index("idx_llm_call_log_outcome_created", "outcome", "created_at"),
```

**Чего в таблице нет и не должно появиться:** колонок `prompt`, `system_prompt`, `response`, `answer`, `content`, `api_key`, `api_key_encrypted`, `api_key_last4`, `params`, `request_body`, `response_body`. Список колонок — ровно 9 (см. таблицу + PK-индекс `llm_call_log_pkey`). Инвариант проверяется тестом (§8, группа E).

**CHECK-ограничений нет** (инвариант «ok ⇒ reason IS NULL» держит домен/рантайм; CHECK на `reason` не вводим, чтобы не ломать будущие коды). **Retention/партиционирование в R1 не вводятся** — срок хранения не выдумываем (см. §10).

### 3.2. Расширение enum `llm_provider`: значение `'mock'`

В `LLMProvider` добавляется `MOCK = "mock"` (после `OPENAI_COMPATIBLE`; порядок значений PG-типа — в конец, существующие значения не переименовываются и не переставляются). Единственный носитель типа в БД на момент R1 — `llm_settings.provider` (новая колонка `llm_call_log.provider` использует тот же тип и создаётся следующей ревизией).

### 3.3. Миграционная цепочка (одна голова)

На старте: единственная голова `c7d3e5f9a1b2`. Добавляются **две** ревизии (прецедент `f3c4d5e6a7b8`: enum-изменение — отдельной ревизией, т.к. самое необратимое; таблица — отдельной). ID и имена файлов — рекомендуемые; при генерации `alembic revision` ID будут другими — важно сохранить порядок, `down_revision` и одну голову.

**Ревизия 1 — `backend/alembic/versions/d7e8f9a0b1c2_add_mock_llm_provider.py`**
- `revision = "d7e8f9a0b1c2"`, `down_revision = "c7d3e5f9a1b2"`.
- `upgrade()`: `op.execute("ALTER TYPE llm_provider ADD VALUE IF NOT EXISTS 'mock'")` (PostgreSQL ≥ 12: внутри транзакции допустимо, значение в этой же транзакции не используется).
- `downgrade()`: по образцу `f3c4d5e6a7b8`:
  1. посчитать строки `SELECT count(*) FROM llm_settings WHERE provider::text = 'mock'`; если > 0 — `raise RuntimeError("откат значения 'mock' …: настроек с провайдером mock — N …")` (не терять данные молча). Если таблица `llm_call_log` к этому моменту существует (аномальный порядок отката) и содержит строки с `provider::text='mock'` — тоже отказ;
  2. `DROP TYPE IF EXISTS llm_provider_old`; `ALTER TYPE llm_provider RENAME TO llm_provider_old`; `CREATE TYPE llm_provider AS ENUM ('qwen', 'openai_compatible')`; `ALTER TABLE llm_settings ALTER COLUMN provider TYPE llm_provider USING provider::text::llm_provider`; (если существует `llm_call_log.provider` — то же для неё); `DROP TYPE llm_provider_old`.
- Без `create_type` в модели: значение `create_type=False` уже стоит.

**Ревизия 2 — `backend/alembic/versions/e8f9a0b1c2d3_add_llm_call_log.py`**
- `revision = "e8f9a0b1c2d3"`, `down_revision = "d7e8f9a0b1c2"` → новая голова `e8f9a0b1c2d3`.
- `upgrade()`:
  1. `op.execute("CREATE TYPE llm_call_outcome AS ENUM ('ok', 'refused', 'error')")` (или `DO $$ … EXCEPTION WHEN duplicate_object` по образцу `65999c8dbf97` — на чистой БД тип не существует);
  2. `op.create_table("llm_call_log", …)` — колонки как в §3.1: `provider`/`sensitivity` — `sa.Enum(..., name="llm_provider"/"data_security_level", create_type=False)`; `outcome` — `sa.Enum("ok","refused","error", name="llm_call_outcome", create_type=False)`; `created_at`/`updated_at` — `sa.DateTime(timezone=True)`, `nullable=False`, `server_default=sa.func.now()`;
  3. индексы `idx_llm_call_log_created_at` (`created_at`, `id`), `idx_llm_call_log_project_created` (`project_id`, `created_at`), `idx_llm_call_log_outcome_created` (`outcome`, `created_at`) — `op.create_index(...)`.
- `downgrade()`: `op.drop_index` ×3 (или `drop_table` снимает их сам) → `op.drop_table("llm_call_log")` → `op.execute("DROP TYPE IF EXISTS llm_call_outcome")`.
- `alembic check` после реализации: «No new upgrade operations detected». Проверка миграции: `upgrade head → downgrade -1 → upgrade head` (и, отдельно, `downgrade -1` ещё раз для ревизии enum — с отказом при наличии `mock`-настроек). Существующие enum не переименовываются.

**Проверка enum в миграции:** поля `provider`, `sensitivity`, `outcome` — `sa.Enum(...)`, не `sa.String(...)` (AGENTS.md); `create_type=False` везде, тип создаётся явным `op.execute` один раз.

---

## 4. DTO

Файл: `backend/src/application/dto/admin_llm.py` — добавить (существующие схемы не удалять и не менять по смыслу; изменится только допустимый набор значений `provider` — добавится `"mock"`):

```python
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel, LLMCallOutcome, LLMProvider,
)

class LLMCallLogRead(BaseModel):
    """Запись журнала вызовов LLM: только метаданные, без промптов/ответов/ключей."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    provider: LLMProvider | None = None
    model_name: str | None = None
    sensitivity: DataSecurityLevel | None = None
    outcome: LLMCallOutcome
    reason: str | None = None
    created_at: datetime


class LLMCallLogPage(BaseModel):
    """Страница журнала: items + total по фильтру + эхо limit/offset."""
    items: list[LLMCallLogRead]
    total: int
    limit: int
    offset: int
```

Query-параметры — не DTO-модель, а `Query(...)` в роуте (см. §7.3): `project_id: UUID | None = None`, `outcome: LLMCallOutcome | None = None`, `limit: int = Query(50, ge=1, le=200)`, `offset: int = Query(0, ge=0)`.

Существующие DTO `LLMSettingsCreate`, `LLMSettingsUpdate`, `LLMSettingsRead`, `LLMStatusRead`, `LLMSwitchRequest` — без изменений полей; в ответах `provider` теперь может быть `"mock"` (валидатор Pydantic — по enum `LLMProvider`). Frontend-тип `LLMProviderName` в `frontend/src/api/adminLlmApi.ts` должен получить `"mock"` в UI-фазе (§9).

---

## 5. Порты и репозитории

### 5.1. `LLMProviderPort` — без изменений

`backend/src/domain/ports/llm_provider.py` не трогаем (сигнатуры `generate(prompt, system_prompt=None, *, project_id) -> str`, `health_check() -> bool`; `LLMProviderError`). Новое исключение `LLMRoutingRefusal(ValueError)` живёт в `domain/services/llm_routing.py` (§2.4), не в порту.

### 5.2. Порт репозитория `LLMCallLogRepository`

Файл: `backend/src/domain/ports/llm_call_log.py` (отдельный модуль; `ports/repositories.py` не раздуваем — он уже >1000 строк; оба стиля в проекте есть: `ports/secret_cipher.py`, `ports/storage_port.py`, `ports/ai_port.py`).

```python
class LLMCallLogRepository(ABC):
    """Порт журнала вызовов LLM (только метаданные)."""

    @abstractmethod
    async def append(self, entry: LLMCallLog) -> LLMCallLog:
        """Добавить запись (append-only; без merge/update)."""

    @abstractmethod
    async def list_page(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[LLMCallLog]:
        """Страница журнала: сортировка created_at DESC, id DESC (стабильная)."""

    @abstractmethod
    async def count(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
    ) -> int:
        """Число строк по тем же фильтрам (без limit/offset)."""
```

### 5.3. Порт-приёмник записи `LLMCallLogRecorder`

Там же (`domain/ports/llm_call_log.py`):

```python
class LLMCallLogRecorder(ABC):
    """Приёмник записи журнала (владеет собственной транзакцией записи)."""

    @abstractmethod
    async def record(self, entry: LLMCallLog) -> None:
        """Сохранить запись журнала; после возврата запись зафиксирована в БД."""
```

### 5.4. Адаптер репозитория `SqlAlchemyLLMCallLogRepository`

Файл: `backend/src/adapters/db/repositories/llm_call_log_repo.py`; экспорт из `backend/src/adapters/db/repositories/__init__.py` (`SqlAlchemyLLMCallLogRepository`, `SqlAlchemyLLMCallLogRecorder` в импортах и `__all__`).

- `__init__(self, session: AsyncSession)`.
- `append`: `model = self._to_model(entry)` → `self._session.add(model)` → `await self._session.flush()` → `await self._session.refresh(model)` → `return self._to_domain(model)`. Без `merge` (журнал append-only; повтор того же `id` — ошибка целостности, а не тихая перезапись). `commit()` здесь **не** вызывается (сессия принадлежит вызывающему).
- `list_page`: `select(LLMCallLogModel)` + фильтры `project_id == …`, `outcome == …` (если заданы) → `.order_by(LLMCallLogModel.created_at.desc(), LLMCallLogModel.id.desc())` → `.limit(limit).offset(offset)`.
- `count`: `select(func.count()).select_from(LLMCallLogModel)` + те же фильтры.
- `_to_domain` / `_to_model` — как в `spine_call_log_repo.py` (все 9 полей; `created_at`/`updated_at` только из модели в домен).

### 5.5. Адаптер-приёмник `SqlAlchemyLLMCallLogRecorder` — отдельная транзакция записи

Тот же файл:

```python
class SqlAlchemyLLMCallLogRecorder(LLMCallLogRecorder):
    """Пишет строку журнала собственной короткоживущей сессией и коммитит её.

    Почему своя сессия: отказ/ошибка LLM завершается исключением, а
    `get_db_session` на исключении делает rollback транзакции запроса —
    строка журнала в сессии запроса была бы потеряна (тот же довод и тот же
    приём, что у `SqlAlchemyEmailVerificationRepository.register_failed_attempt`,
    аудит B-1: `counter_session_factory` + commit своей сессии).
    """
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._sessions = session_factory or AsyncSessionLocal

    async def record(self, entry: LLMCallLog) -> None:
        async with self._sessions() as session:
            await SqlAlchemyLLMCallLogRepository(session).append(entry)
            await session.commit()
```

- `session.commit()` здесь — **не** ручной коммит сессии запроса (`get_db_session`): это отдельная короткоживущая сессия-владелец собственной транзакции записи. Правило AGENTS.md «`session.commit()` вручную — нельзя» относится к сессии запроса; прецедент — `email_verification_repo.py` (строки 24–120: `counter_session_factory or AsyncSessionLocal` + `await counter_session.commit()`). Никакого нового API/флага транзакции не выдумываем.
- Если `append`/`commit` упали — исключение выходит из `record()`; его обрабатывает вызывающий (`RuntimeLLMAdapter._record`, см. §6.3): пишет warning и **не** подменяет основной результат/исключение вызова.
- Сессия записи короткоживущая: открывается на одну строку, коммитится, закрывается; блокировок сессии запроса не ждёт (строка `llm_call_log` — только INSERT).
- `LLMCallLogRecorder` можно подменить в тестах (фейк/`AsyncMock`) — `RuntimeLLMAdapter` принимает порт.

---

## 6. Сервисы / чистая политика маршрутизации

### 6.1. Чистая политика светофора — `domain/services/llm_routing.py`

```python
_ALLOWED: dict[DataSecurityLevel, frozenset[LLMProvider]] = {
    DataSecurityLevel.GREEN: frozenset({LLMProvider.QWEN, LLMProvider.MOCK, LLMProvider.OPENAI_COMPATIBLE}),
    DataSecurityLevel.YELLOW: frozenset({LLMProvider.QWEN, LLMProvider.MOCK}),
    DataSecurityLevel.RED: frozenset({LLMProvider.QWEN, LLMProvider.MOCK}),
}

def route_llm(level: DataSecurityLevel, provider: LLMProvider) -> LLMRoutingDecision: ...
```

Правила (таблица — конфиг Этапа 0 в коде; **ОВ-1** применён):

| Уровень проекта | Qwen (локальный) | OpenAI-совместимый (внешний) | Mock (в процессе) |
|---|---|---|---|
| `green` | разрешён | разрешён | разрешён |
| `yellow` | разрешён | **отказ**: `yellow_external_forbidden` | разрешён |
| `red` | разрешён | **отказ**: `red_external_forbidden` | разрешён |

- Локальные (`QWEN`, `MOCK`) разрешены на любом уровне (ДГ T16: «локальный доступен на любом уровне»); `MOCK` — в процессе backend, сети не имеет, трактуется как локальный на всех уровнях.
- Внешний (`OPENAI_COMPATIBLE`) на `yellow` запрещён **до отдельной спецификации обезличивания** (ОВ-1; `ai-harness-requirements` §6 п. 5; R6 исходной спеки).
- Все три значения `LLMProvider` перечислены в `_ALLOWED[level]` явно; ветка «провайдер не найден в таблице» при типизированном входе недостижима. Защита от значений, попавших через `cast` (как в существующем `test_unknown_provider_raises`): если `provider not in (QWEN, MOCK, OPENAI_COMPATIBLE)` — `raise ValueError(f"Неизвестный LLM-провайдер: {provider}")` (не тихий отказ и не `LLMRoutingDecision`).
- Функция чистая: без I/O, без настроек, без логгера; детерминирована; `message` для отказа — по §2.4.

### 6.2. `MockProvider` — `backend/src/adapters/llm/mock.py`

```python
class MockProvider(LLMProviderPort):
    """Детерминированный провайдер для dev/CI: без сети, только stdlib hashlib."""

    def __init__(self, *, model_name: str = "mock-model") -> None:
        self._model_name = model_name

    async def generate(self, prompt: str, system_prompt: str | None = None, *, project_id: UUID) -> str:
        payload = f"{system_prompt or ''}\n{prompt}"
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"mock:{digest}"

    async def health_check(self) -> bool:
        return True
```

- **Детерминизм:** одинаковые `(prompt, system_prompt)` → одинаковый ответ; разные `prompt` → разные ответы (с точностью до коллизии 64 бит); `project_id` на ответ не влияет; вызовы не меняют состояние экземпляра (повтор → тот же ответ).
- **Проверочные литералы (вычислены sha256, подтверждены `hashlib`):**
  - `generate("ping")` → `"mock:4616533c3b295d8a"`;
  - `generate("ping", "SYS")` → `"mock:364ef14cc6bbcf13"`.
- **Без сети:** в модуле нет импортов `httpx`, `socket`, `urllib`, `requests`, `os.environ`; тест — monkeypatch `socket.socket`/`httpx.AsyncClient` на «взрыв» и успешный вызов `generate`/`health_check`; плюс grep-гвардия по импортам модуля (тестом: `inspect.getsource(mock)` не содержит `httpx`/`urllib`/`request`).
- `health_check()` → `True` всегда (детерминированно); `aclose()` — наследуемый no-op.
- `model_name` хранится, на ответ не влияет (используется только диагностикой/логами рантайма: `logger.info("llm_request provider=%s model=%s …")`).
- Ошибка не маскируется: `MockProvider` ошибок не бросает; исключения реальных адаптеров и провайдеров рантайм не глотает и пишет `error` в журнал (§6.3, тесты группы D).

### 6.3. `RuntimeLLMAdapter` — правки `backend/src/adapters/llm/runtime.py`

**Конструктор:** добавить keyword-only параметр `recorder: LLMCallLogRecorder | None = None` (сохраняется обратная совместимость сигнатуры: все существующие вызовы `_runtime(...)` в тестах валидны). `None` → журнал не пишется (`_record` делает ранний возврат), это режим только для изолированных unit-тестов; **в production `Container` обязан передать реальный `SqlAlchemyLLMCallLogRecorder`** (проверяется тестом проводки DI, §8 группа F). Документировать в docstring конструктора: «`recorder=None` допустим только для изолированных unit-тестов; боевая сборка — `bootstrap.Container`».

**Импорты:** `MockProvider`, `LLMCallLog`, `LLMCallOutcome`, `LLMCallLogRecorder`, `LLMCallReason`, `route_llm`, `LLMRoutingRefusal`.

**Фабрика `_build_adapter`:** добавить ветку до `raise LLMProviderError("Неизвестный LLM-провайдер…")`:
```python
if settings.provider is LLMProvider.MOCK:
    return MockProvider(model_name=settings.model_name)
```
(Qwen/OpenAI-совместимый — как сейчас.)

**Порядок `generate` (обязателен):**

1. `project = await self._load_project_safe(project_id)`; `project is None` → `raise ValueError(f"Проект {project_id} не найден")` — **без записи журнала** (проект не резолвится, атрибуция и FK невозможны; ошибка доступа к проекту `LLMProviderError` из `_load_project_safe` — тоже без записи; это не исход вызова LLM). Существующий тест `test_missing_project_stops_before_settings` не меняется.
2. Загрузить активные настройки:
   - `LLMProviderError` из `_load_active_settings_safe` → запись `error` (`provider=None`, `model_name=None`, `sensitivity=project.data_security_level`, `reason=settings_unavailable`), затем пробросить;
   - `settings is None` → `await self._retire_current()` (как сейчас) → запись `error` (`provider=None`, `model_name=None`, `sensitivity=level`, `reason=settings_unavailable`) → `raise LLMProviderError("LLM не настроена: нет активного провайдера")`.
3. `decision = route_llm(project.data_security_level, settings.provider)`; если `not decision.allowed`:
   - **до** `_acquire_adapter` (ключ не читается, адаптер не строится, кэш не трогаем, фолбэка нет);
   - запись `refused` (`provider=settings.provider`, `model_name=settings.model_name`, `sensitivity=level`, `reason=decision.reason`);
   - `raise LLMRoutingRefusal(decision.reason, decision.message)`.
4. `adapter = await self._acquire_adapter(settings)` в `try/except LLMProviderError`: при ошибке — запись `error` (`provider`, `model_name`, `sensitivity`, `reason=adapter_unavailable`) и проброс (ключ/сборка адаптера — ошибки, не отказ).
5. `try: answer = await adapter.generate(prompt, system_prompt, project_id=project_id)` с `finally: await self._release_adapter()`. Исключение любого типа из `adapter.generate` (включая `LLMProviderError`, `ValueError`, таймауты) → запись `error` (`provider`, `model_name`, `sensitivity`, `reason=provider_error`) → проброс исходного исключения. Успех → запись `ok` (`reason=None`) → `return answer`.
6. `logger.info("llm_request provider=%s model=%s project_id=%s", …)` — как сейчас (без текстов промпта/ответа).

**Запись — `async def _record(...)`:** собирает `LLMCallLog(project_id=project.id, provider=…, model_name=…, sensitivity=…, outcome=…, reason=…, id=uuid4())`; если `self._recorder is None` — возврат; иначе
```python
try:
    await self._recorder.record(entry)
except Exception:
    logger.warning("llm_call_log_write_failed outcome=%s reason=%s project_id=%s", …)
```
— ошибка журнала **не** маскирует результат/отказ и **не** заменяет исходное исключение; в warning нет prompt/response/ключа. `asyncio.CancelledError` не глотается (`except Exception` его не ловит).

**`health_check()`:** журнал **не** пишется (это проверка доступности, не вызов модели; `project_id`/уровень отсутствуют). Поведение «никогда не бросает» сохраняется; ветка MOCK: `_build_adapter` вернёт `MockProvider`, `health_check()` → `True`.

**Что не меняется:** TTL-кэш, `invalidate`, `aclose`, `_retire_current`, `_release_adapter`, обработка `in_flight`, `_build_adapter` для Qwen/OpenAI, тексты ошибок загрузчиков. `invalidate`/`aclose`/`health_check` журнал не пишут.

**Матрица записи (полная):**

| Ситуация | outcome | reason | запись |
|---|---|---|---|
| проект не найден / ошибка загрузки проекта | — | — | нет |
| ошибка загрузки настроек / нет активной настройки | `error` | `settings_unavailable` | есть |
| отказ политики (`yellow/red × openai_compatible`) | `refused` | `yellow_external_forbidden` / `red_external_forbidden` | есть |
| ошибка ключа/сборки адаптера | `error` | `adapter_unavailable` | есть |
| исключение `adapter.generate` | `error` | `provider_error` | есть |
| ответ получен | `ok` | `None` | есть |
| `health_check` / `invalidate` / `aclose` | — | — | нет |

### 6.4. `LLMCallLogService` — чтение журнала (для админ-API)

Файл: `backend/src/domain/services/llm_call_log_service.py`.

```python
class LLMCallLogService:
    def __init__(self, repo: LLMCallLogRepository) -> None: ...

    async def list_calls(
        self, *, project_id: UUID | None = None, outcome: LLMCallOutcome | None = None,
        limit: int = 50, offset: int = 0,
    ) -> LLMCallLogPage:
        items = await self._repo.list_page(project_id=project_id, outcome=outcome, limit=limit, offset=offset)
        total = await self._repo.count(project_id=project_id, outcome=outcome)
        return LLMCallLogPage(items=items, total=total, limit=limit, offset=offset)
```

Валидацию диапазонов `limit`/`offset` делает FastAPI (`Query(ge=…, le=…)`); сервис не валидирует и не бросает `ValueError` (нечего ловить роуту). Сервис только читает — пишет `LLMCallLogRecorder` из рантайма. Два запроса (страница + count) — приемлемо (индексные), без N+1.

---

## 7. DI и эндпоинты

### 7.1. Composition Root — `backend/src/bootstrap.py`

- `Container.__init__`: создать `self._llm_call_log_recorder: LLMCallLogRecorder = SqlAlchemyLLMCallLogRecorder()` (по умолчанию `AsyncSessionLocal`) и передать в `RuntimeLLMAdapter(load_active_settings=…, load_api_key=…, load_project=…, recorder=self._llm_call_log_recorder)`.
- `Container` property: `llm_call_log_recorder -> LLMCallLogRecorder` (для `dependencies.get_llm_call_log_recorder`).
- Импорт `SqlAlchemyLLMCallLogRecorder` — из `backend.src.adapters.db.repositories`.
- Загрузчики `load_active_llm_settings` / `load_llm_api_key` / `load_project_for_llm` не меняются.

### 7.2. `backend/src/adapters/api/dependencies.py`

```python
def get_llm_call_log_repo(session: DbSession) -> LLMCallLogRepository:
    return SqlAlchemyLLMCallLogRepository(session)

LLMCallLogRepoDep = Annotated[LLMCallLogRepository, Depends(get_llm_call_log_repo)]

def get_llm_call_log_service(repo: LLMCallLogRepoDep) -> LLMCallLogService:
    return LLMCallLogService(repo=repo)

LLMCallLogServiceDep = Annotated[LLMCallLogService, Depends(get_llm_call_log_service)]

def get_llm_call_log_recorder() -> LLMCallLogRecorder:
    return get_container().llm_call_log_recorder

LLMCallLogRecorderDep = Annotated[LLMCallLogRecorder, Depends(get_llm_call_log_recorder)]
```
Чтение идёт в обычной сессии запроса (`DbSession`, управляет `get_db_session`; сервис/репозиторий только `SELECT`). Запись в API-пути не выполняется. `LLMProviderDep`/`LLMSettingsServiceDep` не меняются.

### 7.3. Эндпоинт: `GET /api/admin/llm/calls`

Файл: `backend/src/adapters/api/routes/admin_llm.py` — маршрут на **существующем** `router` (`prefix="/api/admin/llm"`, `tags=["admin-llm"]`, `dependencies=[Depends(require_admin)]`). Итоговый путь: **`GET /api/admin/llm/calls`**. Конфликта с `/settings/{settings_id}` нет (другой сегмент пути).

```python
@router.get(
    "/calls",
    response_model=LLMCallLogPage,
    summary="Журнал вызовов LLM (метаданные, постранично)",
)
async def list_llm_calls(
    log_service: LLMCallLogServiceDep,
    project_id: UUID | None = None,
    outcome: LLMCallOutcome | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> LLMCallLogPage:
    page = await log_service.list_calls(
        project_id=project_id, outcome=outcome, limit=limit, offset=offset
    )
    return LLMCallLogPage(
        items=[LLMCallLogRead.model_validate(e, from_attributes=True) for e in page.items],
        total=page.total, limit=page.limit, offset=page.offset,
    )
```

- **Auth:** только админ — унаследовано от `router` (`require_admin`: без токена/невалидный/неактивный пользователь → `401 {"detail":"Требуется авторизация"}`; роль не `ADMIN` → `403 {"detail":"Требуется администратор"}`). Проверка — до обращения к данным (в тестах зависимость `get_db_session` можно подменить пустой сессией, как в существующих тестах 401).
- **Query:** `project_id` (UUID, необязательный; невалидный UUID → `422`), `outcome` (`ok|refused|error`, необязательный; иное → `422`), `limit` (int, default 50, 1…200; `0`/`201` → `422`), `offset` (int, default 0, ≥ 0; отрицательный → `422`). Фильтры комбинируются по AND. Фильтра по `provider`/датам в R1 нет.
- **Сортировка:** `created_at DESC, id DESC` (стабильная, новые сверху).
- **Ответ 200 — `LLMCallLogPage`:**

```json
{
  "items": [
    {
      "id": "0b7c5f9e-3d2a-4f7e-9a61-0e1f2a3b4c5d",
      "project_id": "5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a",
      "provider": "openai_compatible",
      "model_name": "gpt-4o-mini",
      "sensitivity": "yellow",
      "outcome": "refused",
      "reason": "yellow_external_forbidden",
      "created_at": "2026-12-20T19:00:00.123456+00:00"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```
Пустой результат: `{"items": [], "total": 0, "limit": 50, "offset": 0}` (200, не 404). В `items` нет текстов промптов/ответов/ключей (их нет в DTO by design).
- **Ошибки:** 401/403 — auth; 422 — валидация query; 500 — только инфраструктурный сбой БД.
- **OpenAPI:** +1 операция, +1 путь (`/api/admin/llm/calls`), +2 схемы (`LLMCallLogRead`, `LLMCallLogPage`); в enum-схемах `LLMProvider` появляется `"mock"`. Diff OpenAPI (или `app.openapi()["paths"]`) зафиксировать в отчёте шага 5.
- **Синхронные доки (в шаге реализации, не в этом):** `docs/context/API.md` §21a — описание `GET /api/admin/llm/calls`; `docs/context/DATABASE.md` — §2.x `llm_call_log`, enum `llm_provider` += `mock`, новый `llm_call_outcome`, запись о миграциях/голове; `docs/context/ARCHITECTURE.md` §3.1/§7.5 — recorder, MockProvider, политика, эндпоинт; `docs/context/TASKS.md` — журнал шага и метрики; `CONTEXT.md` — при изменении «что сделано».

### 7.4. Сводка новых/изменённых файлов backend (шаги 2–5)

| Файл | Действие |
|---|---|
| `backend/src/domain/value_objects/enums.py` | + `LLMProvider.MOCK = "mock"`, + `LLMCallOutcome` |
| `backend/src/domain/entities/llm_call_log.py` | новый: `LLMCallLog`, `LLMCallLogPage` |
| `backend/src/domain/ports/llm_call_log.py` | новый: `LLMCallLogRepository`, `LLMCallLogRecorder` |
| `backend/src/domain/services/llm_routing.py` | новый: `_ALLOWED`, `route_llm`, `LLMRoutingDecision`, `LLMRoutingRefusal`, `LLMCallReason` |
| `backend/src/domain/services/llm_call_log_service.py` | новый: `LLMCallLogService` |
| `backend/src/adapters/llm/mock.py` | новый: `MockProvider` |
| `backend/src/adapters/llm/runtime.py` | правка: recorder, политика до `_acquire_adapter`, запись ok/refused/error, ветка MOCK в `_build_adapter` |
| `backend/src/adapters/db/models/llm_call_log.py` | новый: `LLMCallLogModel` |
| `backend/src/adapters/db/models/__init__.py` | + импорт/`__all__` |
| `backend/src/adapters/db/repositories/llm_call_log_repo.py` | новый: `SqlAlchemyLLMCallLogRepository`, `SqlAlchemyLLMCallLogRecorder` |
| `backend/src/adapters/db/repositories/__init__.py` | + экспорт двух классов |
| `backend/src/application/dto/admin_llm.py` | + `LLMCallLogRead`, `LLMCallLogPage` |
| `backend/src/adapters/api/dependencies.py` | + `get_llm_call_log_repo`, `get_llm_call_log_service`, `get_llm_call_log_recorder` и `*Dep` |
| `backend/src/adapters/api/routes/admin_llm.py` | + `GET /calls` |
| `backend/src/bootstrap.py` | + recorder в `Container` и в `RuntimeLLMAdapter` |
| `backend/alembic/versions/d7e8f9a0b1c2_add_mock_llm_provider.py` | новая миграция (enum) |
| `backend/alembic/versions/e8f9a0b1c2d3_add_llm_call_log.py` | новая миграция (таблица) |

Новых зависимостей нет. `domain/` остаётся без FastAPI/SQLAlchemy/Pydantic. Все новые файлы — < 800 строк.

---

## 8. Тесты

Стиль проекта: `pytest` + `pytest-asyncio`; роуты — `httpx.AsyncClient` + `ASGITransport` + отдельный `FastAPI` + `app.dependency_overrides` (без `TestClient`); DB-интеграция — по образцу `test_llm_settings_persist.py` (реальный PostgreSQL, `AsyncSessionLocal`, откат/уборка в `finally`). Тяжёлый полный прогон в шаге 1 не запускался.

### 8.1. Группа A — контракт `MockProvider` (`backend/tests/test_llm_mock_provider.py`)

| # | Тест | Проверка |
|---|---|---|
| A1 | `test_mock_deterministic_exact_answer` | `MockProvider().generate("ping") == "mock:4616533c3b295d8a"`; повторный вызов — тот же ответ; `generate("ping", "SYS") == "mock:364ef14cc6bbcf13"` |
| A2 | `test_mock_different_prompt_different_answer` | `"ping"` vs `"ping2"` → разные ответы; `project_id` (два разных UUID) на ответ не влияет; `system_prompt` влияет |
| A3 | `test_mock_is_stateless_across_calls` | 100 вызовов одного входа → один ответ (состояние не накапливается) |
| A4 | `test_mock_no_network` | monkeypatch `socket.socket` и `httpx.AsyncClient` на `RuntimeError` → `generate`/`health_check` проходят; исходник модуля не содержит импортов сети |
| A5 | `test_mock_health_check_true` | `await MockProvider().health_check() is True`; `aclose()` не бросает |
| A6 | `test_mock_satisfies_port` | `isinstance(MockProvider(), LLMProviderPort)`; вызов с `project_id=uuid4()` |

### 8.2. Группа B — матрица светофора и отказ до ключа/фабрики

`backend/tests/test_llm_routing.py` (чистая политика) и `backend/tests/test_runtime_llm_adapter.py` (рантайм, существующий файл).

- **B1 (чистая функция, параметризованно 3×2 = 6 случаев `level × provider` для `QWEN`/`OPENAI_COMPATIBLE`):** `route_llm(level, provider).allowed` и `reason` — по таблице §6.1. Плюс 3 случая `level × MOCK` → allowed. Плюс защита: `route_llm(GREEN, cast(LLMProvider, "unknown"))` → `ValueError("Неизвестный LLM-провайдер…")`.
- **B2 (рантайм, параметризованно 3×2):** для разрешённых — `generate` возвращает ответ фейкового адаптера; для `yellow × cloud` — `pytest.raises(LLMRoutingRefusal, match="жёлтой зоне")` и `exc.reason is LLMCallReason.yellow_external_forbidden`; для `red × cloud` — `match="красной зоне"`, `reason is red_external_forbidden`.
- **B3 (до ключа и фабрики):** на каждом из 2 отказов `key_loader.assert_not_awaited()`, `factory` не вызван (счётчик 0), фейковый адаптер не создан; `recorder` получил одну запись `outcome=refused` с `provider=OPENAI_COMPATIBLE`, `model_name=settings.model_name`, `sensitivity=level`, `reason=…`, `project_id=project_id`.
- **B4 (отказ без фолбэка):** после отказа в том же рантайме нет вызова локального провайдера (фабрика 0 раз) и нет записи `ok`; исключение не обёрнуто в `LLMProviderError`.
- **B5 (кэш не обходится):** `green × cloud` прогрел кэш (фабрика 1 раз) → затем `yellow × cloud` → отказ, `fake.calls` не вырос, `key_loader` по-прежнему вызван 1 раз (только на green), адаптер не закрыт.
- **B6 (локальный на всех уровнях):** `QWEN` × green/yellow/red → `ok` (существующие `test_red_qwen_allowed`, `test_green_cloud_allowed` сохраняются).
- **B7 — осознанная замена по ОВ-1:** существующий `test_yellow_cloud_allowed` **заменяется** на `test_yellow_cloud_refused_before_key_and_factory` (отдельный коммит с обоснованием в сообщении: ОВ-1). Остальные 21 тест файла сохраняются без изменения ожиданий; `test_red_cloud_blocked_before_key_and_factory` остаётся зелёным, т.к. `LLMRoutingRefusal` — подкласс `ValueError` с текстом «красной зоне». Хелпер `_runtime(...)` получает необязательный `recorder=None` (дефолт — no-op), существующие вызовы не меняются.
- **B8 (MOCK в рантайме):** `settings.provider = MOCK` → `_build_adapter` возвращает `MockProvider`; `generate` на green/yellow/red → `ok`, ответ `mock:…`, без сети; `health_check` → `True`.

### 8.3. Группа C — запись журнала в рантайме (unit, фейковый recorder/`AsyncMock(spec=LLMCallLogRecorder)`)

`backend/tests/test_runtime_llm_adapter.py` (+ при желании `test_llm_call_log_service.py`).

| # | Сценарий | Ожидание |
|---|---|---|
| C1 | успех | ровно одна запись: `outcome=ok`, `reason=None`, `provider`, `model_name`, `sensitivity`, `project_id` совпадают; запись создаётся **после** ответа адаптера (порядок по `recorder.calls`) |
| C2 | отказ `yellow × cloud` и `red × cloud` | одна запись `outcome=refused`, reason по уровню |
| C3 | нет активной настройки | запись `outcome=error`, `reason=settings_unavailable`, `provider=None`, `model_name=None`, `sensitivity=level`, затем `LLMProviderError("не настроена")` |
| C4 | ошибка загрузчика настроек (`LLMProviderError` из `load_settings`) | запись `error/settings_unavailable` + проброс |
| C5 | ошибка ключа (`InvalidToken`/`LLMProviderError`) и ошибка фабрики | запись `error/adapter_unavailable` + проброс `LLMProviderError` |
| C6 | `adapter.generate` бросает (`LLMProviderError`, `TimeoutError`, `ValueError`) | запись `error/provider_error` + исходное исключение пробрасывается тем же типом |
| C7 | проект не найден / ошибка загрузки проекта | recorder не вызван (0 записей), поведение как раньше |
| C8 | `health_check` (успех/неудача/без настроек) | recorder не вызван |
| C9 | сбой recorder (`record` бросает `RuntimeError`) на успехе | ответ возвращается; warning в лог; без prompt/response |
| C10 | сбой recorder на отказе/ошибке | исходное `LLMRoutingRefusal`/`LLMProviderError` сохраняется (не подменяется исключением журнала) |
| C11 | в записи нет текстов | при `prompt="SECRET_PROMPT"`, `system_prompt="SECRET_SYSTEM"`, ответе `"SECRET_ANSWER"` произвольное `repr(entry)` не содержит ни одной из строк |

### 8.4. Группа D — журнал в БД: персистентность, откат, metadata-only (`backend/tests/test_llm_call_log_persist.py`, PostgreSQL как в `test_llm_settings_persist.py`; уборка в `finally` по созданным `id`/`project_id`, т.к. FK `SET NULL` не удаляет строки)

| # | Сценарий | Ожидание |
|---|---|---|
| D1 | `SqlAlchemyLLMCallLogRepository.append` + `list_page`/`count` | roundtrip всех 9 полей (enum `ok/refused/error`, `sensitivity`, `provider="mock"`, `reason`, `project_id`); сортировка `created_at DESC, id DESC`; фильтры `project_id`, `outcome`, оба вместе; `limit`/`offset`; `total` не зависит от `limit/offset`; пустой фильтр → `[]`/`0` |
| D2 | **отказ переживает откат** (обязательный, §4.6 плана): проект `yellow` + активная настройка `openai_compatible` (создаются в сессии-подготовке и коммитятся); рантайм с реальным `SqlAlchemyLLMCallLogRecorder()` (или `session_factory=AsyncSessionLocal`), фейковый ключ/фабрика (`AsyncMock`); в «сессионной» `AsyncSessionLocal()` вызвать `generate` внутри `try/except LLMRoutingRefusal`, затем `await session.rollback()` (имитация `get_db_session` на исключении) | после отката новая сессия видит строку: `outcome=refused`, `reason=yellow_external_forbidden`, `provider=openai_compatible`, `sensitivity=yellow`, `model_name`, `project_id`; ключ/фабрика не вызывались |
| D3 | **ошибка провайдера переживает откат** | фейковый адаптер бросает `LLMProviderError` → после `rollback()` строка `outcome=error`, `reason=provider_error` есть |
| D4 | успех | строка `ok` с `reason IS NULL`; `provider="mock"` (с MOCK-настройкой) сохраняется и читается (проверка нового значения enum) |
| D5 | **metadata-only, структура** | `set(LLMCallLogModel.__table__.columns.keys()) == {"id","project_id","provider","model_name","sensitivity","outcome","reason","created_at","updated_at"}`; колонок с `prompt`/`response`/`answer`/`api_key` нет |
| D6 | **metadata-only, поведение** | вызов с `prompt="SECRET_PROMPT_SENTINEL"`, `system_prompt="SECRET_SYSTEM_SENTINEL"` и ответом-сентинелом (фейковый адаптер) → строка в БД есть; сериализация строки/всех полей (`repr(dataclasses.astuple(...))`, `str(...)`, выборка `select(LLMCallLogModel)`) не содержит сентинелов; в журнале логов (caplog) сентинелов нет |
| D7 | FK `ON DELETE SET NULL` | вставка с `project_id` существующего проекта → удалить проект отдельной сессией (или в той же с `commit`) → строка жива, `project_id IS NULL`, остальные поля на месте |
| D8 | `reason` для `ok` | приложение не пишет `reason` для `ok` (unit D4/ C1); БД `reason` nullable |

### 8.5. Группа E — сервис и API журнала (`backend/tests/test_admin_llm_routes.py` + `test_llm_call_log_service.py`)

- **E1 сервис:** `list_calls` → `LLMCallLogPage(items, total, limit, offset)`; фильтры пробрасываются в `list_page`/`count` (фейковый репозиторий, `assert_awaited_once_with`); пустой журнал → `items=[]`, `total=0`.
- **E2 API happy path (admin, фейковый `LLMCallLogRepository` через `dependency_overrides[get_llm_call_log_repo]`):** `GET /api/admin/llm/calls` → 200, `LLMCallLogPage`; фильтры `?project_id=…&outcome=refused&limit=10&offset=5` → репозиторий получил именно их, эхо `limit/offset` в ответе; пусто → 200 `{"items": [], "total": 0, …}`; сортировка/лимит — на уровне репозитория (D1).
- **E3 API 401:** без `Authorization` (реальная зависимость `get_current_user`, `get_db_session` подменён пустым генератором) → 401 для `GET /api/admin/llm/calls`; добавить путь в существующий параметризованный тест «все роуты админки LLM → 401».
- **E4 API 403:** аутентифицированный пользователь с ролью ≠ `ADMIN` (`GIP`/`ORG_HEAD`/`GROUP_LEAD`/`OBSERVER`) → 403.
- **E5 API 422:** `outcome=bogus`, `limit=0`, `limit=201`, `offset=-1`, `project_id=not-a-uuid` → 422.
- **E6 API «нет утечек»:** в ответе ключей `prompt`, `system_prompt`, `response`, `api_key`, `api_key_last4` нет (проверка по множеству ключей item).
- **E7 (существующие тесты админки):** все текущие тесты `test_admin_llm_routes.py` остаются зелёными; новый роут не ломает порядок `/settings/{settings_id}`.

### 8.6. Группа F — проводка и миграции

- **F1 DI-проводка (unit):** `Container(settings)` (как в существующих тестах bootstrap) → `container.llm_call_log_recorder` — экземпляр `SqlAlchemyLLMCallLogRecorder`; внутренний `RuntimeLLMAdapter` получил его же (например, тест-гвардия: `container.llm_provider._recorder is container.llm_call_log_recorder` или через публичное поведение — запись отказа после контейнерной сборки). Цель — исключить «забыли передать recorder → прод пишет no-op».
- **F2 enum/миграции:** `alembic heads` — одна голова `e8f9a0b1c2d3`; `alembic upgrade head` → `downgrade -1` → `upgrade head` (таблица создаётся/удаляется/создаётся; тип `llm_call_outcome` удаляется/создаётся); `downgrade` ревизии `d7e8f9a0b1c2` при наличии `llm_settings.provider='mock'` → `RuntimeError` с понятным текстом; без `mock`-настроек → тип пересоздан без `mock`; `alembic check` → «No new upgrade operations detected». Существующие enum не переименованы (сравнить `pg_enum` до/после: `qwen`, `openai_compatible` + `mock`).
- **F3 ruff:** `ruff check backend/` — дельта 0 от фактического baseline на старте шага 2 (зафиксировать число); новые файлы — 0 замечаний.

**Существующие тесты, которые меняются осознанно:** только `test_yellow_cloud_allowed` (заменяется на отказ по ОВ-1) и механическое расширение хелпера `_runtime` опциональным `recorder` (поведение по умолчанию прежнее). Все остальные — без правок ожиданий. Новые тесты не удаляют и не ослабляют существующие.

---

## 9. UI

**Статус:** frontend-фаза (шаг 6 плана §4.9) выполняется **после** приёмки ветки дизайна (W0) или явного решения владельца о базе ветки; в этом вызове UI не пишется. UI входит в DoD пакета R1 («НЕТ UI — НЕТ ФИЧИ»): backend-срезы 1–5 от UI не зависят.

**Где:** `frontend/src/pages/AdminLLMPage.tsx` — новая секция «Журнал вызовов LLM» (карточка `Card` в общем контейнере `AdminLlmContent`, после блока «Провайдеры»/формы или в конце — на усмотрение реализации, но на той же странице `AdminLLMPage`, доступной только `ADMIN` через `AdminRoute` и дублирующую проверку `useAuth().isAdmin`).

**Данные:** `frontend/src/api/adminLlmApi.ts` — типы `LLMCallOutcome = "ok" | "refused" | "error"`, `LLMCallLogRead`, `LLMCallLogPage`; функция `getLlmCallLog(params: { project_id?: string; outcome?: LLMCallOutcome; limit?: number; offset?: number }): Promise<LLMCallLogPage>` → `apiClient.get("/admin/llm/calls", { params })` (HTTP — только через `apiClient` из `client.ts`); `LLMProviderName` += `"mock"`. `frontend/src/hooks/useAdminLlm.ts` — хук `useLlmCallLog(params)` на TanStack Query (`queryKey: ["admin-llm", "calls", params]`, `placeholderData` не обязателен). Без новых зависимостей.

**Секция показывает:**
- таблица (существующие `Table`-компоненты): время (`created_at`, `ru-RU`, как `formatDate`), проект (`project_id`, коротко/ссылкой-нет — не требуется), провайдер (`PROVIDER_LABELS`, + `"mock": "Mock (dev/CI)"`), модель, уровень (`green/yellow/red` → подписи «зелёный/жёлтый/красный»), исход (`ok/refused/error` → «Успех»/«Отказ»/«Ошибка», `Badge`: ok — обычный, refused — заметный, error — destructive), причина (`reason` → человекочитаемая подпись по словарю: `yellow_external_forbidden` → «Жёлтый уровень × внешний LLM запрещён (ОВ-1)», `red_external_forbidden` → «Красный уровень: внешний LLM запрещён», `settings_unavailable` → «Нет активной настройки LLM», `adapter_unavailable` → «Не удалось подготовить провайдер (ключ/адаптер)», `provider_error` → «Ошибка провайдера», `null` → «—»);
- фильтры: исход (Select: все/ok/refused/error) и, при необходимости, `project_id`; лимит по умолчанию 50; пагинация «назад/вперёд» по `offset`/`total` (или «показано N из M»); кнопка «Обновить» (`refetch`);
- **состояния:** загрузка — «Загрузка журнала...»; ошибка — `Alert variant="destructive"` «Ошибка загрузки журнала» (401 — как в `StatusCard` — не показывать, guard страницы); **пусто** — «Записей нет» (без «красивых нулей»: не показывать `0` как метрику и не подменять демо-строками; при фильтре, отсекающем всё, — «По выбранным фильтрам записей нет»); не-админ — существующий `AUTH_LABELS.adminRequired`.

**Проверки UI-шага:** `npx tsc -b`, `npm run lint`, `npm run build` (и `npm test` / Vitest, если есть тесты страницы) — зелёные; тест(ы) на состояния пусто/загрузка/ошибка и отображение отказа с причиной (по образцу существующих тестов страниц, если есть; иначе — проверка сборки + ручной сценарий §11).

---

## 10. Открытые вопросы

**Блокирующих нет.** ОВ-1 решён владельцем (ОВ-1: до отдельной спецификации обезличивания `yellow × внешний LLM` запрещена, отказ без фолбэка). Механика обезличивания — вне объёма T16; после её утверждения матрица меняется отдельной задачей/спекой (не в этом пакете).

| # | Вопрос | Статус / решение R1 |
|---|---|---|
| 1 | Срок хранения и очистка `llm_call_log` (retention, партиционирование) | Не решён владельцем; срок не выдумываем. В R1 журнал растёт без автоматической чистки; API пагинирован; политика хранения — отдельным решением (план §4.8). Риск роста объёма зафиксирован. |
| 2 | `SensitivityLevel` vs `DataSecurityLevel`; контракт `LLMProvider.complete/LLMResult` (DOMAIN §9.6) | Целевой контракт §9.6 — будущий (T17+). R1 сохраняет существующий порт `generate` и имя `DataSecurityLevel`; в `llm_call_log` — подмножество метаданных без `tokens_*`/`prompt_version`/`correlation_id`. Расширение полей — отдельной миграцией тогда же. |
| 3 | Нужен ли фильтр по провайдеру/датам в API журнала | Не требуется планом §4.5 (фильтр по проекту/исходу). Не входит; при необходимости — расширение query-параметров без ломающих изменений. |
| 4 | Является ли `MOCK` «локальным» для светофора | Да: в процессе backend, без сети, разрешён на всех уровнях (как Qwen). Отдельного решения владельца не требует: ОВ-1 и ДГ T16 говорят о локальном провайдере; mock — не внешний. |
| 5 | `health_check` в журнале? | Нет: не вызов модели, нет `project_id`/уровня. Зафиксировано тестом C8. |
| 6 | Нужно ли писать в журнал вызов с несуществующим проектом/ошибкой загрузки проекта? | Нет: проект не резолвится (нет уровня, нет валидного FK); это ошибка доступа, не исход вызова LLM. Зафиксировано тестом C7. |
| 7 | Нужно ли менять `RULES.md` §12.5.6 («если `red` — `ValueError`»)? | Формулировка не противоречит: отказ остаётся `ValueError`-наследником, но распространяется и на `yellow × внешний` (ОВ-1). В шаге реализации — уточнить строку RULES/ARCHITECTURE при синхронизации доков (необязательный уровень 2). |

---

## 11. Демо

Сценарий приёмки R1 (после шагов 2–6; на демо-проекте, без реального внешнего вызова):

1. **Mock в dev/CI:** админ создаёт настройку `provider=mock`, `model_name=mock-1`, без `base_url` и ключа (или активирует существующую тестовую настройку) → `POST /api/admin/llm/switch {settings_id}` → `GET /api/admin/llm/status` → `healthy: true`, `provider: "mock"`. Вызов через рантайм (или скрипт/тестовый эндпоинт-обвязка вне объёма API) даёт детерминированный ответ `mock:…`.
2. **Отказ по ОВ-1:** проект в `data_security_level=yellow` (демо/тестовый) + активная настройка `openai_compatible` → вызов рантайма → `LLMRoutingRefusal` «жёлтой зоне…»; ключ не расшифровывался, HTTP-клиент не создавался (в логах нет `llm_adapter_created`/`llm_request` для этого вызова).
3. **Журнал:** `GET /api/admin/llm/calls?project_id=<id>&outcome=refused` под админом → строка с `provider: "openai_compatible"`, `sensitivity: "yellow"`, `outcome: "refused"`, `reason: "yellow_external_forbidden"`, `created_at`; без промпта/ответа/ключа. Без токена → 401; под не-админом → 403.
4. **UI (фаза frontend):** `AdminLLMPage` → секция «Журнал вызовов LLM»: видны успех (`mock`), отказ с причиной, ошибка `provider_error`; пустой фильтр → «Записей нет»; ошибка запроса → Alert.
5. **Миграция:** показать `alembic heads` (одна голова), `alembic check` (чисто), лог `upgrade head → downgrade -1 → upgrade head`.

---

## 12. Что НЕ входит

- Механика обезличивания жёлтого уровня и снятие запрета `yellow × внешний` (отдельная спецификация; после неё — отдельная правка матрицы/тестов).
- Реальные промпты, навыки, `ContextQuery`/`ContextPack`, `ContextService` (T17), Tool-волны (T18), LoopEngine (T20), `LLMResult`/`complete`/токены/`prompt_version`/`correlation_id` (будущий контракт DOMAIN §9.6).
- `QwenLocalProvider`/деплой Qwen/VPS, реальные внешние провайдеры кроме существующего `OpenAICompatibleAdapter`, ретраи/таймауты/стриминг LLM-вызовов.
- Хранение текстов промптов/ответов, любой аудит содержимого, логирование ключей/плейнтекста.
- Retention/очистка/партиционирование журнала, экспорт CSV/XLSX, фильтр по провайдеру/датам, удаление/редактирование записей журнала из API.
- UI-секция журнала в этом вызове (реализуется отдельной frontend-фазой после W0; в DoD пакета входит).
- Изменение существующих сигнатур `LLMProviderPort`, `LLMSettingsService` (кроме допустимого значения `provider="mock"`), `LLMSettingsRepository`; изменение TTL-кэша/инвалидации.
- Любые другие пакеты T1–T22; изменение main; пуш; синхронные доки в этом вызове (кроме самой спеки — они обновляются в шагах реализации).

---

## Definition of Done R1 (T16)

- [ ] `MockProvider` реализован: детерминизм (литералы §6.2), без сети, `health_check=True`; контракт порта не изменён; тесты A1–A6 зелёные.
- [ ] Чистая политика `route_llm` и матрица 3×2 (+ MOCK) реализованы; `RuntimeLLMAdapter` проверяет политику **до** чтения ключа/сборки адаптера; отказ — `LLMRoutingRefusal` (без фолбэка, без обёртки в `LLMProviderError`); тесты B1–B8 зелёные; `test_yellow_cloud_allowed` осознанно заменён (ОВ-1, отдельный коммит с обоснованием).
- [ ] `LLMCallLog`: сущность, enum `LLMCallOutcome`, порты `LLMCallLogRepository`/`LLMCallLogRecorder`, модель `llm_call_log` (metadata-only, 9 колонок, FK nullable `SET NULL`, 3 индекса), репозиторий и recorder отдельной транзакцией; миграции `d7e8f9a0b1c2` (enum `mock`) и `e8f9a0b1c2d3` (таблица); одна голова; `alembic upgrade head → downgrade -1 → upgrade head`; `alembic check` чисто; тесты C1–C11, D1–D8, F2 зелёные.
- [ ] Запись отказа/ошибки переживает откат транзакции запроса (тест D2/D3 с реальным PostgreSQL и `rollback()`); сбой записи журнала не маскирует результат/исключение вызова (C9/C10); prompt/system_prompt/response/ключи в БД не попадают (D5/D6/C11).
- [ ] DI: `Container` передаёт `SqlAlchemyLLMCallLogRecorder` в `RuntimeLLMAdapter`; `get_llm_call_log_repo/service/recorder`; тест проводки F1 зелёный.
- [ ] API: `GET /api/admin/llm/calls` (admin-only; 401/403; фильтры `project_id`/`outcome`; `limit` 1…200 default 50, `offset` ≥ 0; сортировка `created_at DESC, id DESC`; `LLMCallLogPage`); тесты E1–E7 зелёные; diff OpenAPI зафиксирован (+1 путь, +1 операция, +2 схемы, `mock` в enum `LLMProvider`).
- [ ] Тесты: новые зелёные; существующие сохранены (кроме осознанной замены B7); полный последовательный `pytest backend/tests -v` (по актуальной инструкции AGENTS.md; перед запуском — обе editable-установки) — зелёный; `ruff check backend/` — дельта 0 от фактического baseline, зафиксированного на старте шага 2; `alembic heads` — одна голова.
- [ ] UI-фаза (после W0/решения владельца): секция «Журнал вызовов LLM» на `AdminLLMPage` (загрузка/пусто/ошибка, отказ с причиной, `mock` в подписях/селекте); `npx tsc -b`, `npm run lint`, `npm run build` (и `npm test`) зелёные; diff OpenAPI фронта не ломает существующие типы.
- [ ] Синхронные доки обновлены в тех же шагах: `docs/context/API.md` §21a, `DATABASE.md` (§2.x `llm_call_log`, enum-таблица, история миграций/голова), `ARCHITECTURE.md` §3.1/§7.5, `TASKS.md` (журнал/метрики), `CONTEXT.md` (при необходимости); `RULES.md` §12.5.6 — уточнение про `yellow × внешний` (п. 7 §10).
- [ ] Приёмка: независимый ревьюер по диапазону коммитов R1 против §4.7 плана; отчёт файлом `docs/audit/<дата>-t16-llm-journal.md`; вердикт `APPROVE`; push/merge — только владелец.

---

## Проверки (самопроверка спеки, шаг 1)

Выполнено при подготовке (только чтение кода/доков; тесты и миграции не запускались):

1. **12 разделов** по `docs/specs/README.md`: «1. Что делаем» … «12. Что НЕ входит» — на месте; плюс DoD и этот раздел.
2. **Нет противоречий с ОВ-1:** матрица §6.1 — `yellow × внешний` = отказ (`yellow_external_forbidden`), без фолбэка; замена `test_yellow_cloud_allowed` предусмотрена (B7); existing `test_red_cloud_blocked_before_key_and_factory` остаётся зелёным (наследник `ValueError`, текст с «красной зоне»).
3. **Нет противоречий с текущим кодом:** имена (`LLMProvider.QWEN/OPENAI_COMPATIBLE`, `DataSecurityLevel.GREEN/YELLOW/RED`, `LLMProviderError`, `RuntimeLLMAdapter`, `get_db_session`, `require_admin`, `container.llm_provider`) и пути (`backend/src/...`, `frontend/src/...`) сверены с файлами; голова Alembic `c7d3e5f9a1b2` подтверждена; `LLMSettingsService` не требует `base_url`/ключа для не-`OPENAI_COMPATIBLE` — `mock` проходит без правок сервиса.
4. **Транзакции:** `session.commit()` в сессии запроса не добавляется; запись журнала — отдельная короткоживущая сессия `AsyncSessionLocal` с `commit` внутри `SqlAlchemyLLMCallLogRecorder` (прецедент `email_verification_repo.py`, аудит B-1); `get_db_session` не меняется.
5. **Зависимости:** новых нет (`hashlib`, `dataclasses`, `enum`, SQLAlchemy/Pydantic/FastAPI — уже в проекте). `LLMProviderPort` не изменён; существующие DTO не ломаются (только допустимое значение `mock`).
6. **Metadata-only:** в таблице/сущности/DTO нет текстов промптов/ответов/ключей; тесты D5/D6/C11 это фиксируют.
7. **Окружение для следующего исполнителя:** worktree `C:\Users\abelo\GIP-Assistant\gip-assistant-r1` создан от `origin/main` `9debf3d`, ветка `feat/mvp3-t16-llm-journal` (upstream снят); в worktree нет `.venv` и `.env` (они есть только в основной копии `gip-assistant`) — перед запуском тестов/`alembic` шага 2 нужны интерпретатор и переменные окружения (editable-установки указывают на основную копию — проверить, что импортируется код worktree, а не основной копии; при необходимости — отдельное окружение для worktree). Это не менялось в шаге 1.
