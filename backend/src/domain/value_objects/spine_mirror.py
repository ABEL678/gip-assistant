"""Доменные value-объекты зеркала К0 (состав разделов и пресет-образец).

Контракт спайна ред. 2.1, §3: по составу разделов источник истины — СОД, а
ГИП держит **зеркало** (П1). Отсюда два pull-ресурса, и оба живут здесь:

- **К0-a** `GET /projects/{code}/sections/` — актуальный состав конкретного
  проекта (`k0-sections-v1`). Снимок полный, без пагинации (§3.1);
- **К0-b** `GET /section-presets/{stage}/{object_type}/` — пресет-образец
  (`k0-preset-v1`), «как выглядит стартовый набор в СОД» (§3.3).

Чистый stdlib: dataclass'ы и константы, никаких fastapi/sqlalchemy/pydantic.
Внутренние UUID сюда не попадают — идентификатор обмена только `code`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from backend.src.domain.value_objects.enums import (
    ObjectType,
    SectionOrigin,
    SectionState,
    SpineContract,
)
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_NOT_FOUND,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    PULL_STATUS_UNAVAILABLE,
)

#: Схемы двух ресурсов К0 (§3.1, §3.3). Одна константа на ресурс: имя схемы
#: проверяется до применения снимка, неизвестное значение → отказ целиком.
K0_SECTIONS_SCHEMA = "k0-sections-v1"
K0_PRESET_SCHEMA = "k0-preset-v1"

#: Пути ресурсов К0 у СОД (§3.1, §3.3). `{project_code}` / `{stage}` /
#: `{object_type}` подставляет сервис — здесь только шаблон.
K0_SECTIONS_PATH = "/projects/{project_code}/sections/"
K0_PRESET_PATH = "/section-presets/{stage}/{object_type}/"

#: Третий статус pull-результата: вызов не состоялся (спайн отключён, зеркало
#: не сконфигурировано). Отличается от `rejected` тем, что данные СОД не
#: отвергались — их просто не запрашивали (`PULL_STATUS_*` из К3/К4/К5 не
#: покрывают этот случай).
MIRROR_STATUS_SKIPPED = "skipped"


@dataclass
class K0Section:
    """Строка снимка К0-a (§3.2): один раздел актуального состава.

    Attributes:
        code: Код раздела (`section.code`, ≤20) — ключ стыковки, неизменяем.
        name: Наименование по ПП № 87 / ГОСТ Р 21.101-2026.
        order: Порядок в составе проекта.
        state: `active` / `archived` в СОД.
        origin: `preset` / `manual` — диагностика, не права.
        full_code: Полный шифр (необязательно).
        parent_code: Раздел-владелец подраздела (необязательно).
        canonical_mark: Марка по `CANONICAL_MARKS` (необязательно).
        payload_version: Версия факта строки `<схема>.<hash12>`.
        updated_at: Момент обновления строки в СОД.
    """

    code: str
    name: str
    order: int
    state: SectionState = SectionState.ACTIVE
    origin: SectionOrigin | None = None
    full_code: str | None = None
    parent_code: str | None = None
    canonical_mark: str | None = None
    payload_version: str | None = None
    updated_at: datetime | None = None


@dataclass
class K0SectionsSnapshot:
    """Конверт снимка К0-a (§3.1): состав проекта целиком.

    Attributes:
        project_code: Код проекта, к которому относится снимок (сверяется).
        project_stage: Стадия проекта — **канонический код ГИП** (`PP`/`PD`/`RD`).
            СОД до пакета С15 писал ПД как `P` (контракт §1.3 п. 4): legacy-код
            нормализуется на границе чтения (`_parse_stage`), поэтому здесь
            `P` не встречается; `ЭП` и любое иное значение отклоняют снимок.
        object_type: Тип объекта — вторая половина ключа пресета (§3.3).
            `None` — тип в снимке **не задан** (поле отсутствует, `null` или
            пришла пустая строка): состав применяется, тип проекта не
            обновляется, пресет по такому проекту недоступен (§3.1).
        preset_key: Какой пресет применён при создании (`P:residential`).
            `None` — ключ в снимке **не задан** (поля нет, `null` или пустая
            строка): состав применяется, ключ пресета остаётся неизвестным.
        payload_version: Агрегатная версия снимка.
        generated_at: Момент формирования снимка в СОД.
        sections: Строки состава, сортировка `order asc, code asc`.
    """

    project_code: str
    project_stage: str
    object_type: ObjectType | None
    preset_key: str | None
    payload_version: str | None = None
    generated_at: datetime | None = None
    sections: list[K0Section] = field(default_factory=list)


@dataclass
class K0PresetSection:
    """Строка пресета-образца К0-b (§3.3).

    Attributes:
        code: Код раздела будущего проекта.
        name: Наименование по нормативу.
        order: Порядок в наборе.
        parent_code: Раздел-владелец подраздела.
        canonical_mark: Марка по `CANONICAL_MARKS`.
        note: Примечание СОД к разделу (например, «разрабатывается при
            наличии требования в задании на проектирование»).
    """

    code: str
    name: str
    order: int
    parent_code: str | None = None
    canonical_mark: str | None = None
    note: str | None = None


@dataclass
class K0PresetSnapshot:
    """Конверт пресета-образца К0-b (§3.3).

    `К0-b — образец, не правда проекта`: на состав уже созданного проекта он
    не влияет, состав живёт только в К0-a. Поэтому снимок не пишется в
    `project_sections` — это образец для копирования в пресеты ГИП (Г1).

    Attributes:
        preset_key: `"<стадия>:<тип объекта>"` (`PD:linear`).
        stage: Стадия — канонический код ГИП (`PP`/`PD`/`RD`); legacy `P` от
            СОД нормализуется на границе чтения (контракт §1.3 п. 4).
        object_type: Тип объекта.
        template: Шаблон состава СОД (`PD_87`/`RD_GOST`/`FULL`).
        payload_version: Версия снимка.
        generated_at: Момент формирования снимка.
        sections: Строки образца.
    """

    preset_key: str
    stage: str
    object_type: ObjectType
    template: str
    payload_version: str | None = None
    generated_at: datetime | None = None
    sections: list[K0PresetSection] = field(default_factory=list)


@dataclass
class K0SectionsPullResult:
    """Результат применения снимка К0-a к зеркалу разделов (Г5).

    Attributes:
        status: `ok` / `duplicate` / `rejected` / `skipped` / `not_found` /
            `unavailable` (см. §3.4 и `PULL_STATUS_*`).
        project_code: Периметр вызова.
        contract: Всегда К0.
        object_type: Тип объекта проекта после применения (`None` — СОД его
            не сообщил: пресет по проекту недоступен).
        created: Сколько новых строк зеркала создано.
        updated: Сколько строк перезаписано данными СОД (в т.ч. возвращённых
            из архива).
        archived: Сколько строк помечено `archived` (кода нет в снимке).
        orphan_referenced: Сколько строк помечено `orphan_referenced` (кода
            нет в снимке, но факты ГИП на него ссылаются).
        diagnostics: Человекочитаемые замечания применения.
        payload_version: Версия применённого снимка.
        fetched_at: Момент применения.
    """

    status: str = PULL_STATUS_OK
    project_code: str = ""
    contract: SpineContract = SpineContract.K0
    object_type: ObjectType | None = None
    created: int = 0
    updated: int = 0
    archived: int = 0
    orphan_referenced: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None

    @property
    def changed(self) -> bool:
        """Менялось ли зеркало (для выбора `duplicate` и статуса журнала)."""
        return bool(
            self.created or self.updated or self.archived or self.orphan_referenced
        )


@dataclass
class K0PresetPullResult:
    """Результат получения пресета-образца К0-b.

    Запись в БД не выполняется: К0-b — образец для копирования (Г1), состав
    уже созданного проекта от него не зависит (§3.3).

    Attributes:
        status: `ok` / `rejected` / `skipped`.
        contract: Всегда К0.
        preset: Разобранный снимок пресета (None при отказе).
        diagnostics: Человекочитаемые замечания.
        payload_version: Версия полученного снимка.
        fetched_at: Момент получения.
    """

    status: str = PULL_STATUS_OK
    contract: SpineContract = SpineContract.K0
    preset: K0PresetSnapshot | None = None
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


#: Статусы применения снимка, экспортируемые для вызывающего слоя: те же
#: строки, что у К3/К4/К5, плюс `skipped` (см. `MIRROR_STATUS_SKIPPED`),
#: `not_found` (источника в СОД нет) и `unavailable` (вызов не состоялся).
MIRROR_STATUSES: frozenset[str] = frozenset(
    {
        PULL_STATUS_OK,
        PULL_STATUS_DUPLICATE,
        PULL_STATUS_REJECTED,
        PULL_STATUS_NOT_FOUND,
        PULL_STATUS_UNAVAILABLE,
        MIRROR_STATUS_SKIPPED,
    }
)
