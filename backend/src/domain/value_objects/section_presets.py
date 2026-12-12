"""Пресеты разделов проекта — **зеркало пресетов СОД** (шаги Г1 + Г2).

Источник истины по составу разделов — СОД (контракт спайна
`SPINE_CONTRACTS_K1_K5.md` ред. 2.5, §1.1 П1, §3.3/§3.3.1, §3.4, §8 Г1/Г2).
Этот модуль держит **копию пресетов СОД**, а не самостоятельный набор:

- состав пресета — подмножество справочника кодов своей стадии
  (`PD_SECTION_CODES` / `RD_SECTION_CODES`); коды, которых нет в справочнике
  СОД, в пресете появиться не могут — инвариант проверяется при импорте
  (`_assert_presets_are_sod_subsets`) и тестом
  (`test_project_section_seed.py::test_every_preset_is_sod_subset`);
- набор выбирается **парой** `(стадия, тип объекта)` — как К0-b (`§3.3`):
  у СОД 12 комбинаций `PRESETS[(stage, object_type)]`;
- **локальная правка пресета запрещена** (§8 Г2): расширение состава —
  решение владельца в СОД (§3.3.1), а не правка этого файла. Поэтому здесь
  нет ни функции «добавить код», ни запасного «своего» набора: правка
  констант без сверки с СОД немедленно роняет импорт (RuntimeError), а тест
  сверяет множества кодов с СОД построчно.

Размеры пресетов синхронизированы с ред. 2.5 (`§3.3.1`, решение владельца от
14.12.2026):

| Стадия | residential | public | industrial | linear |
|---|---|---|---|---|
| ПП (`PP`) | 5 | 5 | 5 | 5 |
| ПД (`PD`) | 13 | 13 | 13 | 10 |
| РД (`RD`) | 10 | 11 | 11 | 2 |

`ПО`/`ТКР`/`ЗС` (разделы линейного объекта, ПП № 87 п. 3(2)) выдаются только
`PD:linear`; в справочнике ПД они остаются (раздел можно завести вручную).
Линейные марки РД (`АД`, `ПЖ`, …) есть в справочнике, но **не в пресетах**
(решение В13).

**Подразделы ИОС** (`ИОС1`…`ИОС6`) в пресеты не входят: по §3.3 это не коды
пресета, а строки `sections[]` снимка К0-b с `parent_code='ИОС'`, выводимые из
справочника подразделов раздела (`subsection_code` в СОД). Коды пресета — только
строки верхнего уровня, поэтому «13 кодов» остаются тринадцатью.

Чего в этом модуле **нет** (и не должно появиться): режима «код без пары в СОД
живёт как local». Расхождение локальных кодов с СОД закрывается миграцией
данных (шаг Г3, `project_sections`), а не алиасами: коды — ключ стыковки со
спайном (правило П-4), словарь остаётся однозначным (§3.6 п. 2).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from backend.src.domain.value_objects.enums import ObjectType, StageType


@dataclass(frozen=True)
class SectionPreset:
    """Строка пресета: код раздела, название и порядок.

    Args:
        code: Код раздела (<= 50 символов, как `project_sections.code`
            после ревизии `e1f2a3b4c5d6`; пресеты заметно короче).
        name: Название раздела.
        order: Порядок в составе (с 1).
    """

    code: str
    name: str
    order: int


#: Справочник кодов разделов стадии ПД у СОД — `PD_SECTION_CODES`, 16 кодов
#: (`project_templates.py:370`): 13 разделов ПП № 87 п. 3(1) + `ПО`/`ТКР`/`ЗС`
#: (п. 3(2), линейный объект). **Копия справочника, не источник**: сверяется
#: тестом; расширение — решение владельца в СОД (§3.3.1), не правка здесь.
PD_SECTION_CODES: tuple[str, ...] = (
    "ПЗ",
    "ПЗУ",
    "АР",
    "КР",
    "ИОС",
    "ТХ",
    "ПОС",
    "ООС",
    "ПБ",
    "ТБЭ",
    "ОДИ",
    "СМ",
    "ИД",
    "ПО",
    "ТКР",
    "ЗС",
)

#: Справочник кодов стадии РД у СОД — `RD_SECTION_CODES`, 21 марка: 11 марок
#: состава `RD_SECTIONS` + 10 линейных марок `RD_LINEAR_SECTIONS` (В13).
RD_SECTION_CODES: tuple[str, ...] = (
    "АР",
    "КР",
    "КЖ",
    "КМ",
    "ОВ",
    "ВК",
    "ЭОМ",
    "СПА",
    "СС",
    "АК",
    "ТХ",
    "АД",
    "ПЖ",
    "ЭВ",
    "ЭК",
    "НВ",
    "НК",
    "ГСН",
    "ГСВ",
    "ТС",
    "ЭН",
)

#: Справочник кодов стадии ПП — подмножество ПД-справочника (§1.3.1): у ПП
#: собственного справочника нет.
PP_SECTION_CODES: tuple[str, ...] = ("ПЗ", "ПЗУ", "АР", "КР", "ИОС")

#: Справочник кодов по стадии: по нему проверяется инвариант «пресет ⊆
#: справочник своей стадии» (§3.3.1).
SECTION_CODES_BY_STAGE: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        StageType.PP.value: PD_SECTION_CODES,
        StageType.PD.value: PD_SECTION_CODES,
        StageType.RD.value: RD_SECTION_CODES,
    }
)

#: ПД-пресет нелинейного объекта — 13 разделов ПП № 87 п. 3(1). Общий для
#: жилого, общественного и производственного типов (различие этих типов в
#: ПД-составе СОД отсутствует).
PD_PRESET_13: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset("ПЗУ", "Схема планировочной организации земельного участка", 2),
    SectionPreset("АР", "Архитектурные решения", 3),
    SectionPreset("КР", "Конструктивные решения", 4),
    SectionPreset("ИОС", "Инженерное оборудование, сети, системы", 5),
    SectionPreset("ТХ", "Технологические решения", 6),
    SectionPreset("ПОС", "Проект организации строительства", 7),
    SectionPreset("ООС", "Мероприятия по охране окружающей среды", 8),
    SectionPreset("ПБ", "Мероприятия по обеспечению пожарной безопасности", 9),
    SectionPreset(
        "ТБЭ",
        "Требования к обеспечению безопасной эксплуатации объектов "
        "капитального строительства",
        10,
    ),
    SectionPreset("ОДИ", "Мероприятия по обеспечению доступа инвалидов", 11),
    SectionPreset(
        "СМ",
        "Смета на строительство, реконструкцию, капитальный ремонт, снос "
        "объекта капитального строительства",
        12,
    ),
    SectionPreset("ИД", "Иная документация", 13),
)

#: ПД-пресет линейного объекта — 10 кодов: ПЗ + разделы ПП № 87 п. 3(2)
#: (`ПО`/`ТКР`/`ЗС`) + общие разделы. Раздела `ИОС` в нормативном составе
#: линейного объекта нет (`§3.3`: у `PD:linear` подразделов ИОС тоже нет).
PD_PRESET_LINEAR_10: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset("ПО", "Проект полосы отвода", 2),
    SectionPreset(
        "ТКР",
        "Технологические и конструктивные решения линейного объекта",
        3,
    ),
    SectionPreset(
        "ЗС",
        "Здания, строения и сооружения в инфраструктуре линейного объекта",
        4,
    ),
    SectionPreset("ПОС", "Проект организации строительства", 5),
    SectionPreset("ООС", "Мероприятия по охране окружающей среды", 6),
    SectionPreset("ПБ", "Мероприятия по обеспечению пожарной безопасности", 7),
    SectionPreset(
        "ТБЭ",
        "Требования к обеспечению безопасной эксплуатации объектов "
        "капитального строительства",
        8,
    ),
    SectionPreset(
        "СМ",
        "Смета на строительство, реконструкцию, капитальный ремонт, снос "
        "объекта капитального строительства",
        9,
    ),
    SectionPreset("ИД", "Иная документация", 10),
)

#: РД-пресет жилого объекта — 10 марок: состав `RD_SECTIONS` без `ТХ`
#: (технологические решения у жилья не разрабатываются).
RD_PRESET_RESIDENTIAL_10: tuple[SectionPreset, ...] = (
    SectionPreset("АР", "Архитектурные решения", 1),
    SectionPreset("КР", "Конструктивные решения", 2),
    SectionPreset("КЖ", "Конструкции железобетонные", 3),
    SectionPreset("КМ", "Конструкции металлические", 4),
    SectionPreset("ОВ", "Отопление, вентиляция и кондиционирование", 5),
    SectionPreset("ВК", "Внутренние системы водоснабжения и канализации", 6),
    SectionPreset(
        "ЭОМ",
        "Силовое электрооборудование и электрическое освещение (внутреннее)",
        7,
    ),
    SectionPreset("СПА", "Системы пожарной автоматики", 8),
    SectionPreset("СС", "Сети связи", 9),
    SectionPreset("АК", "Автоматизация комплексная", 10),
)

#: РД-пресет общественного и производственного объекта — 11 марок (с `ТХ`).
RD_PRESET_11: tuple[SectionPreset, ...] = RD_PRESET_RESIDENTIAL_10 + (
    SectionPreset("ТХ", "Технология производства", 11),
)

#: РД-пресет линейного объекта — 2 марки (`LINEAR_RD_SECTION_CODES` в СОД:
#: `СС`, `АК`). Линейные марки `АД`/`ПЖ`/… в пресет не входят (В13).
RD_PRESET_LINEAR_2: tuple[SectionPreset, ...] = (
    SectionPreset("СС", "Сети связи", 1),
    SectionPreset("АК", "Автоматизация комплексная", 2),
)

#: 5 кодов ПП-пресета — контракт ред. 2.3/2.5, §1.3.1: собственных разделов у
#: стадии ПП нет, структура берётся из ПП № 87 в облегчённом объёме. Коды —
#: подмножество `PD_SECTION_CODES`; одинаковы для всех типов объекта.
PP_PRESET_5: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset(
        "ПЗУ", "Схема планировочной организации земельного участка", 2
    ),
    SectionPreset("АР", "Архитектурные решения", 3),
    SectionPreset("КР", "Конструктивные решения", 4),
    SectionPreset("ИОС", "Инженерное оборудование, сети, системы", 5),
)

#: Пресеты СОД по паре «стадия + тип объекта» — 12 комбинаций, как у СОД
#: (`PRESETS`, `project_templates.py:513`). Иммутабельно: правка запрещена
#: (§8 Г2), расширение — решение владельца в СОД.
PRESETS: Mapping[tuple[str, str], tuple[SectionPreset, ...]] = MappingProxyType(
    {
        (StageType.PP.value, ObjectType.RESIDENTIAL.value): PP_PRESET_5,
        (StageType.PP.value, ObjectType.PUBLIC.value): PP_PRESET_5,
        (StageType.PP.value, ObjectType.INDUSTRIAL.value): PP_PRESET_5,
        (StageType.PP.value, ObjectType.LINEAR.value): PP_PRESET_5,
        (StageType.PD.value, ObjectType.RESIDENTIAL.value): PD_PRESET_13,
        (StageType.PD.value, ObjectType.PUBLIC.value): PD_PRESET_13,
        (StageType.PD.value, ObjectType.INDUSTRIAL.value): PD_PRESET_13,
        (StageType.PD.value, ObjectType.LINEAR.value): PD_PRESET_LINEAR_10,
        (StageType.RD.value, ObjectType.RESIDENTIAL.value): (
            RD_PRESET_RESIDENTIAL_10
        ),
        (StageType.RD.value, ObjectType.PUBLIC.value): RD_PRESET_11,
        (StageType.RD.value, ObjectType.INDUSTRIAL.value): RD_PRESET_11,
        (StageType.RD.value, ObjectType.LINEAR.value): RD_PRESET_LINEAR_2,
    }
)

#: Пресет по умолчанию: проекты заполняются им при создании (R1.5), когда тип
#: объекта неизвестен (до первого pull К0-a `projects.object_type = NULL`,
#: §3.1.1). Нелинейный ПД-набор — нормативный состав п. 3(1) ПП № 87: он не
#: приписывает проекту линейных разделов, которых у объекта может не быть.
DEFAULT_SECTION_PRESET: tuple[SectionPreset, ...] = PD_PRESET_13

#: Стадии, которым соответствует ПД-пресет (ПП и РД — свои, `EP` исключён, §1.3).
PD_STAGES: frozenset[str] = frozenset({StageType.PD.value})


def _assert_presets_are_sod_subsets(
    presets: Mapping[tuple[str, str], tuple[SectionPreset, ...]] | None = None,
) -> None:
    """Инвариант §3.3.1: пресет ⊆ справочник своей стадии, порядок сплошной.

    Гвард выполняется при импорте: локальная правка пресета, разошедшаяся со
    справочником СОД, обязана падать сразу и громко, а не жить как «свой»
    набор кодов (П1/Г2). I/O не требуется — все данные константы.

    Args:
        presets: Проверяемый набор (по умолчанию — модульный `PRESETS`);
            аргумент нужен тесту гварда.

    Raises:
        RuntimeError: Код пресета вне справочника своей стадии, неплотный
            порядок или дубли кодов.
    """
    for (stage, object_type), rows in (presets or PRESETS).items():
        allowed = set(SECTION_CODES_BY_STAGE[stage])
        extra = {row.code for row in rows} - allowed
        if extra:
            raise RuntimeError(
                "пресет "
                f"{stage}:{object_type} содержит коды вне справочника СОД "
                f"{stage}: {sorted(extra)} — локальная правка пресета "
                "запрещена (контракт §3.3.1, §8 Г2)"
            )
        orders = [row.order for row in rows]
        if orders != list(range(1, len(rows) + 1)):
            raise RuntimeError(
                f"пресет {stage}:{object_type}: порядок не сплошной: {orders}"
            )
        codes = [row.code for row in rows]
        if len(set(codes)) != len(codes):
            raise RuntimeError(f"пресет {stage}:{object_type}: дубли кодов")


_assert_presets_are_sod_subsets()


def _stage_value(stage: str | StageType | None) -> str:
    """Каноническая стадия строкой; неизвестное/пустое — `''`."""
    value = stage.value if isinstance(stage, StageType) else stage
    return value.strip().upper() if isinstance(value, str) else ""


def _object_type_value(
    object_type: str | ObjectType | None,
) -> str | None:
    """Канонический тип объекта строкой; неизвестное/пустое — `None`."""
    value = (
        object_type.value
        if isinstance(object_type, ObjectType)
        else object_type
    )
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text or None


def preset_for(
    stage: str | StageType | None,
    object_type: str | ObjectType | None = None,
) -> tuple[SectionPreset, ...]:
    """Стартовый набор разделов по паре «стадия + тип объекта» (как К0-b).

    Args:
        stage: Значение `projects.stage` (`PP`/`PD`/`RD`) или `None`.
        object_type: Значение `projects.object_type`
            (`residential`/`public`/`industrial`/`linear`) или `None` —
            тип объекта ещё не пришёл из СОД (§3.1.1).

    Returns:
        Пресет СОД для пары; при неизвестной стадии/типе объекта — набор
        стадии по умолчанию: ПД — 13 кодов, РД — 11 марок, ПП — 5 кодов,
        для неизвестной стадии — `DEFAULT_SECTION_PRESET` (ПД). Это **не**
        подмена значения стадии: `StageType` проверяется отдельно
        (`stage_from_db`), здесь решается только состав разделов, а
        неизвестная стадия даёт ПД-набор как исторический дефолт сида.
    """
    stage_code = _stage_value(stage)
    object_code = _object_type_value(object_type)
    preset = PRESETS.get((stage_code, object_code or ""))
    if preset is not None:
        return preset
    if stage_code == StageType.RD.value:
        return RD_PRESET_11
    if stage_code == StageType.PP.value:
        return PP_PRESET_5
    return DEFAULT_SECTION_PRESET


def preset_for_stage(stage: str | StageType | None) -> tuple[SectionPreset, ...]:
    """Пресет по стадии без типа объекта — обёртка над `preset_for`.

    Оставлена для вызовов, где тип объекта неизвестен по построению
    (например, чтение стадии проекта до первого pull К0-a).
    """
    return preset_for(stage)


def preset_codes(preset: Iterable[SectionPreset]) -> frozenset[str]:
    """Коды пресета — для сида и тестов (не для валидации бизнес-правил)."""
    return frozenset(item.code for item in preset)


def normalize_codes(codes: Collection[str]) -> frozenset[str]:
    """Нормализовать список кодов раздела: обрезка пробелов, без пустых.

    Доменная функция без I/O: используется и валидатором гранулярности,
    и сервисом разделов.
    """
    return frozenset(code.strip() for code in codes if (code or "").strip())
