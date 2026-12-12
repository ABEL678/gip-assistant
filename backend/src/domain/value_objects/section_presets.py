"""Пресеты разделов проекта — **зеркало пресетов СОД** (шаги Г1 + Г2).

Источник истины по составу разделов — СОД (контракт спайна
`SPINE_CONTRACTS_K1_K5.md` ред. 2.5, §1.1 П1, §3.3/§3.3.1, §3.4, §8 Г1/Г2).
Этот модуль держит **копию пресетов СОД**, а не самостоятельный набор:

- состав пресета — подмножество справочника кодов своей стадии
  (`PD_SECTION_CODES` / `RD_SECTION_CODES`); коды, которых нет в справочнике
  СОД, в пресете появиться не могут — инвариант проверяется при импорте
  (`_assert_presets_are_sod_subsets`) и тестом
  (`test_section_presets_mirror.py`);
- набор выбирается **парой** `(стадия, тип объекта)` — как К0-b (`§3.3`):
  у СОД 12 комбинаций `PRESETS[(stage, object_type)]`;
- **локальная правка пресета запрещена** (§8 Г2): расширение состава —
  решение владельца в СОД (§3.3.1), а не правка этого файла. Поэтому здесь
  нет ни функции «добавить код», ни запасного «своего» набора: правка
  констант без сверки с СОД немедленно роняет импорт (RuntimeError).

**Зеркало — построчное, по строкам снимка К0-b.** С ред. 2.5 снимок пресета
содержит не только коды верхнего уровня: если в пресет входит раздел `ИОС`,
за ним идут строки подразделов `ИОС1`…`ИОС6` с `parent_code='ИОС'` (§3.3).
Поэтому пресеты этого модуля — **те же строки в том же порядке**:

| Пара | Строк в снимке К0-b | Из них подразделов |
|---|---|---|
| `PP:<любой тип>` | **11** | 6 |
| `PD:residential/public/industrial` | **19** | 6 |
| `PD:linear` | 10 | 0 (раздела `ИОС` в составе нет) |
| `RD:residential` / `public`,`industrial` / `linear` | 10 / 11 / 2 | 0 |

Строки подразделов **не являются кодами словаря** (`PD_SECTION_CODES` их не
содержит и не должен, §3.3.1): код подраздела производен от кода раздела и
номера подраздела. Поэтому гвард проверяет их **по родителю** — родитель есть
в справочнике стадии, код выведен из него, наименование взято из
`IOS_SUBSECTION_NAMES` (единственный источник имён).

**Что из этого попадает в БД.** `project_sections` пока плоская: колонки
`parent_code` в ней нет (появляется вместе с шагом Г5), поэтому в
`project_sections` пишутся только строки верхнего уровня — `preset_top_level`
(13 кодов у нелинейного ПД-пресета, 5 у ПП, 10/11/2 у линейного/РД). Строки
подразделов до Г5 живут только в этом зеркале и приходят в проект снимком
К0-a из СОД. Это **осознанное отклонение по схеме, а не по составу**: состав
пресета сверен с К0-b построчно (19/11), материализация строк подразделов
в `project_sections` — шаг Г5 (`parent_code`), а не Г1.

Наименования строк верхнего уровня — **локальный дефолт**: коды и порядок
сверены с СОД один-к-одному, а `name`/`order` перезаписываются первым же
снимком К0-a (§3.4), поэтому префикс «Раздел N.» и длинные нормативные
формулировки СОД здесь не воспроизводятся.

`ПО`/`ТКР`/`ЗС` (разделы линейного объекта, ПП № 87 п. 3(2)) выдаются только
`PD:linear`; в справочнике ПД они остаются (раздел можно завести вручную).
Линейные марки РД (`АД`, `ПЖ`, …) есть в справочнике, но **не в пресетах**
(решение В13).

Чего в этом модуле **нет** (и не должно появиться): режима «код без пары в СОД
живёт как local», а также карт переименования старых кодов (`СХ→ПЗУ`, `ИО→ИОС`,
`ТК→ТХ`, `ВК→ИОС2`+`ИОС3`) — по решению владельца от 14.12.2026 старые данные не
переносятся, база разворачивается с нуля, и единственный словарь — словарь СОД
(правило П-4: коды — ключ стыковки со спайном).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from backend.src.domain.value_objects.enums import ObjectType, StageType


@dataclass(frozen=True)
class SectionPreset:
    """Строка пресета: код, название, порядок и раздел-владелец подраздела.

    Args:
        code: Код строки: код раздела (`project_sections.code`, <= 50 символов
            после ревизии `e1f2a3b4c5d6`) или код подраздела (`ИОС1`…`ИОС6`).
            Пресеты заметно короче.
        name: Название строки.
        order: Порядок в снимке пресета (с 1), сплошной по всем строкам —
            как в `sections[]` К0-b.
        parent_code: Код раздела-владельца для строки подраздела (`ИОС1` →
            `ИОС`); `None` — строка верхнего уровня.
    """

    code: str
    name: str
    order: int
    parent_code: str | None = None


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
#: собственного справочника нет. Пять кодов верхнего уровня ПП-пресета; строки
#: подразделов ИОС (`ИОС1`…`ИОС6`) кодами словаря не являются (§3.3.1).
PP_SECTION_CODES: tuple[str, ...] = ("ПЗ", "ПЗУ", "АР", "КР", "ИОС")

#: Справочник кодов по стадии: по нему проверяется инвариант «код строки
#: верхнего уровня пресета ⊆ справочник своей стадии» (§3.3.1). Подразделы
#: проверяются по родителю — см. `_assert_presets_are_sod_subsets`.
SECTION_CODES_BY_STAGE: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        StageType.PP.value: PD_SECTION_CODES,
        StageType.PD.value: PD_SECTION_CODES,
        StageType.RD.value: RD_SECTION_CODES,
    }
)

#: Код раздела, у которого есть подразделы (единственный такой в СОД, §3.2).
IOS_SECTION_CODE = "ИОС"

#: Порядковый номер раздела `ИОС` в снимке пресета: он пятый и в ПД-пресете
#: нелинейного объекта, и в ПП-пресете, поэтому строки подразделов занимают
#: позиции 6…11 в обоих (контракт §3.3, таблица «строки подразделов»).
IOS_SECTION_ORDER = 5

#: Подразделы раздела 5 (`ИОС`) — **зеркало справочника СОД** с полными
#: наименованиями по ПП № 87 (СОД: `PD_SECTIONS[4]['subsections']`, §3.2).
#: Коды подразделов производные: `ИОС` + номер подраздела (§3.3.1), поэтому
#: в `PD_SECTION_CODES` их нет. Эта константа — **единственный источник имён**
#: строк подразделов: из неё строятся строки пресетов (`IOS_SUBSECTION_PRESET`),
#: по ней же гвард `_assert_ios_subsections_are_full` не даёт завести
#: сокращённое наименование («Электроснабжение», «Водоснабжение» и т. п.).
#:
#: Марки таблицы В.1 (`ЭС`, `ВС`, `ВО`, `ОВ`, `СС`, `ГС`) — **не коды**
#: подразделов (контракт §0 журнала 2.5) и здесь не хранятся: иначе они
#: вернулись бы в код как «старые обозначения».
IOS_SUBSECTION_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "ИОС1": "Подраздел 5.1. Система электроснабжения",
        "ИОС2": "Подраздел 5.2. Система водоснабжения",
        "ИОС3": "Подраздел 5.3. Система водоотведения",
        "ИОС4": (
            "Подраздел 5.4. Отопление, вентиляция и "
            "кондиционирование воздуха, тепловые сети"
        ),
        "ИОС5": "Подраздел 5.5. Сети связи",
        "ИОС6": "Подраздел 5.6. Система газоснабжения",
    }
)

#: Коды подразделов ИОС в порядке справочника (`ИОС1`…`ИОС6`).
IOS_SUBSECTION_CODES: tuple[str, ...] = tuple(IOS_SUBSECTION_NAMES)

#: Строки подразделов для пресета — строятся **из справочника имён**
#: (`IOS_SUBSECTION_NAMES`), `order` — сразу за строкой раздела `ИОС`
#: (6…11), `parent_code='ИОС'` (§3.3). Один и тот же кортеж входит в ПД- и
#: ПП-пресеты: состав и порядок подразделов у них совпадают.
IOS_SUBSECTION_PRESET: tuple[SectionPreset, ...] = tuple(
    SectionPreset(
        code=code,
        name=name,
        order=IOS_SECTION_ORDER + position,
        parent_code=IOS_SECTION_CODE,
    )
    for position, (code, name) in enumerate(
        IOS_SUBSECTION_NAMES.items(), start=1
    )
)

#: ПД-пресет нелинейного объекта — **19 строк**: 13 разделов ПП № 87 п. 3(1)
#: и 6 строк подразделов `ИОС1`…`ИОС6` (`parent_code='ИОС'`, порядок 6…11) —
#: ровно как снимок К0-b (контракт §3.3, ред. 2.5). Общий для жилого,
#: общественного и производственного типов (различие этих типов в ПД-составе
#: СОД отсутствует).
PD_PRESET_NONLINEAR_19: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset("ПЗУ", "Схема планировочной организации земельного участка", 2),
    SectionPreset("АР", "Архитектурные решения", 3),
    SectionPreset("КР", "Конструктивные решения", 4),
    SectionPreset("ИОС", "Инженерное оборудование, сети, системы", 5),
) + IOS_SUBSECTION_PRESET + (
    SectionPreset("ТХ", "Технологические решения", 12),
    SectionPreset("ПОС", "Проект организации строительства", 13),
    SectionPreset("ООС", "Мероприятия по охране окружающей среды", 14),
    SectionPreset("ПБ", "Мероприятия по обеспечению пожарной безопасности", 15),
    SectionPreset(
        "ТБЭ",
        "Требования к обеспечению безопасной эксплуатации объектов "
        "капитального строительства",
        16,
    ),
    SectionPreset("ОДИ", "Мероприятия по обеспечению доступа инвалидов", 17),
    SectionPreset(
        "СМ",
        "Смета на строительство, реконструкцию, капитальный ремонт, снос "
        "объекта капитального строительства",
        18,
    ),
    SectionPreset("ИД", "Иная документация", 19),
)

#: ПД-пресет линейного объекта — 10 строк: ПЗ + разделы ПП № 87 п. 3(2)
#: (`ПО`/`ТКР`/`ЗС`) + общие разделы. Раздела `ИОС` в нормативном составе
#: линейного объекта нет — нет и строк подразделов (`§3.3`).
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
#: (технологические решения у жилья не разрабатываются). Подразделов у РД нет.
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

#: ПП-пресет — **11 строк**: 5 кодов верхнего уровня (§1.3.1: собственных
#: разделов у стадии ПП нет, структура берётся из ПП № 87 в облегчённом
#: объёме) и 6 строк подразделов `ИОС1`…`ИОС6` (`parent_code='ИОС'`, порядок
#: 6…11) — как снимок К0-b (контракт §3.3, ред. 2.5). Коды верхнего уровня —
#: подмножество `PD_SECTION_CODES`; одинаковы для всех типов объекта.
PP_PRESET_11: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset(
        "ПЗУ", "Схема планировочной организации земельного участка", 2
    ),
    SectionPreset("АР", "Архитектурные решения", 3),
    SectionPreset("КР", "Конструктивные решения", 4),
    SectionPreset("ИОС", "Инженерное оборудование, сети, системы", 5),
) + IOS_SUBSECTION_PRESET

#: Пресеты СОД по паре «стадия + тип объекта» — 12 комбинаций, как у СОД
#: (`PRESETS`, `project_templates.py:513`). Иммутабельно: правка запрещена
#: (§8 Г2), расширение — решение владельца в СОД.
PRESETS: Mapping[tuple[str, str], tuple[SectionPreset, ...]] = MappingProxyType(
    {
        (StageType.PP.value, ObjectType.RESIDENTIAL.value): PP_PRESET_11,
        (StageType.PP.value, ObjectType.PUBLIC.value): PP_PRESET_11,
        (StageType.PP.value, ObjectType.INDUSTRIAL.value): PP_PRESET_11,
        (StageType.PP.value, ObjectType.LINEAR.value): PP_PRESET_11,
        (StageType.PD.value, ObjectType.RESIDENTIAL.value): (
            PD_PRESET_NONLINEAR_19
        ),
        (StageType.PD.value, ObjectType.PUBLIC.value): PD_PRESET_NONLINEAR_19,
        (StageType.PD.value, ObjectType.INDUSTRIAL.value): (
            PD_PRESET_NONLINEAR_19
        ),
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
DEFAULT_SECTION_PRESET: tuple[SectionPreset, ...] = PD_PRESET_NONLINEAR_19

#: Стадии, которым соответствует ПД-пресет (ПП и РД — свои, `EP` исключён, §1.3).
PD_STAGES: frozenset[str] = frozenset({StageType.PD.value})


def preset_top_level(
    preset: Iterable[SectionPreset],
) -> tuple[SectionPreset, ...]:
    """Строки верхнего уровня пресета (`parent_code is None`), `order` 1…n.

    `project_sections` пока плоская: колонки `parent_code` в ней нет (шаг Г5),
    поэтому в БД пишутся только разделы верхнего уровня, и их `order` — это
    места в составе проекта (1…13 у нелинейного ПД-пресета, 1…5 у ПП-пресета),
    а не позиции строк снимка К0-b (где за разделом `ИОС` идут подразделы).

    Args:
        preset: Пресет (полный набор строк, включая подразделы).

    Returns:
        Кортеж строк верхнего уровня с перенумерованным `order` от 1.
    """
    top_level = [row for row in preset if row.parent_code is None]
    return tuple(
        replace(row, order=position)
        for position, row in enumerate(top_level, start=1)
    )


def preset_top_level_codes(preset: Iterable[SectionPreset]) -> frozenset[str]:
    """Коды строк верхнего уровня пресета — то, что пишется в `project_sections`."""
    return frozenset(row.code for row in preset if row.parent_code is None)


def _assert_presets_are_sod_subsets(
    presets: Mapping[tuple[str, str], tuple[SectionPreset, ...]] | None = None,
) -> None:
    """Инвариант §3.3.1: пресет ⊆ справочник своей стадии, порядок сплошной.

    Гвард выполняется при импорте: локальная правка пресета, разошедшаяся со
    справочником СОД, обязана падать сразу и громко, а не жить как «свой»
    набор кодов (П1/Г2). I/O не требуется — все данные константы.

    Проверяется:

    - код **строки верхнего уровня** (`parent_code is None`) ⊆ справочник
      стадии; строка `PP` обязана совпадать с `PP_SECTION_CODES` (§1.3.1);
    - строки подразделов — **по родителю** (§3.3.1, оговорка ред. 2.5):
      родитель есть в пресете и в справочнике стадии, код выведен из родителя
      и номера (`ИОС1`…`ИОС6`), наименование — из `IOS_SUBSECTION_NAMES`,
      строки идут подряд сразу за родителем и покрывают справочник целиком
      (у пресета с разделом `ИОС` — все шесть подразделов);
    - `order` сплошной по всем строкам снимка (1…n), коды уникальны.

    Args:
        presets: Проверяемый набор (по умолчанию — модульный `PRESETS`);
            аргумент нужен тесту гварда. Пустой `Mapping` проверяется как
            пустой, а не подменяется модульным `PRESETS`.

    Raises:
        RuntimeError: Код верхнего уровня вне справочника своей стадии,
            неизвестная стадия, нарушение строк подраздела, неплотный порядок
            или дубли кодов.
    """
    source = presets if presets is not None else PRESETS
    for (stage, object_type), rows in source.items():
        allowed = SECTION_CODES_BY_STAGE.get(stage)
        if allowed is None:
            raise RuntimeError(
                f"пресет {stage}:{object_type}: стадия вне справочника СОД "
                f"({sorted(SECTION_CODES_BY_STAGE)}) — локальная правка "
                "пресета запрещена (контракт §3.3.1, §8 Г2)"
            )
        top_codes = {row.code for row in rows if row.parent_code is None}
        extra = top_codes - set(allowed)
        if extra:
            raise RuntimeError(
                "пресет "
                f"{stage}:{object_type} содержит коды вне справочника СОД "
                f"{stage}: {sorted(extra)} — локальная правка пресета "
                "запрещена (контракт §3.3.1, §8 Г2)"
            )
        if stage == StageType.PP.value and top_codes != set(PP_SECTION_CODES):
            raise RuntimeError(
                f"пресет {stage}:{object_type}: коды верхнего уровня "
                f"{sorted(top_codes)} не совпадают со справочником ПП "
                f"{list(PP_SECTION_CODES)} (контракт §1.3.1)"
            )
        orders = [row.order for row in rows]
        if orders != list(range(1, len(rows) + 1)):
            raise RuntimeError(
                f"пресет {stage}:{object_type}: порядок не сплошной: {orders}"
            )
        codes = [row.code for row in rows]
        if len(set(codes)) != len(codes):
            raise RuntimeError(f"пресет {stage}:{object_type}: дубли кодов")
        _assert_subsection_rows(
            rows, stage=stage, object_type=object_type, allowed=allowed
        )


def _assert_subsection_rows(
    rows: tuple[SectionPreset, ...],
    *,
    stage: str,
    object_type: str,
    allowed: Collection[str],
) -> None:
    """Строки подразделов пресета — по родителю и по справочнику имён (§3.3).

    Args:
        rows: Строки пресета вместе с подразделами.
        stage: Стадия пресета (для текста ошибки).
        object_type: Тип объекта пресета (для текста ошибки).
        allowed: Справочник кодов стадии — в нём обязан быть родитель.

    Raises:
        RuntimeError: Подраздел без раздела-владельца, родитель вне справочника
            стадии, код не выведен из родителя, наименование не из справочника
            СОД, строки идут не подряд или покрывают подразделы не целиком.
    """
    label = f"пресет {stage}:{object_type}"
    parents = {
        row.code: row for row in rows if row.parent_code is None
    }
    children: dict[str, list[SectionPreset]] = {}
    for row in rows:
        if row.parent_code is None:
            continue
        if row.parent_code not in parents:
            raise RuntimeError(
                f"{label}: подраздел {row.code} ссылается на раздел "
                f"{row.parent_code!r}, которого нет в пресете (контракт "
                "§3.3: подраздел идёт за строкой своего раздела)"
            )
        if row.parent_code not in allowed:
            raise RuntimeError(
                f"{label}: раздел-владелец {row.parent_code!r} вне справочника "
                f"стадии {stage} (контракт §3.3.1)"
            )
        children.setdefault(row.parent_code, []).append(row)

    for parent_code, group in children.items():
        parent = parents[parent_code]
        if parent_code != IOS_SECTION_CODE:
            raise RuntimeError(
                f"{label}: подразделы раздела {parent_code!r} не поддержаны — "
                "справочник подразделов в СОД есть только у раздела "
                f"{IOS_SECTION_CODE} (контракт §3.2)"
            )
        expected_codes = list(IOS_SUBSECTION_CODES)
        got_codes = [row.code for row in sorted(group, key=lambda row: row.order)]
        if got_codes != expected_codes:
            raise RuntimeError(
                f"{label}: подразделы {parent_code} — {got_codes}, ожидался "
                f"полный набор {expected_codes} (контракт §3.3, ред. 2.5)"
            )
        expected_orders = list(
            range(parent.order + 1, parent.order + len(expected_codes) + 1)
        )
        got_orders = [row.order for row in sorted(group, key=lambda row: row.order)]
        if got_orders != expected_orders:
            raise RuntimeError(
                f"{label}: порядок подразделов {got_orders}, ожидался сплошной "
                f"сразу за разделом {parent_code} (order={parent.order}): "
                f"{expected_orders}"
            )
        for row in group:
            if row.name != IOS_SUBSECTION_NAMES[row.code]:
                raise RuntimeError(
                    f"{label}: подраздел {row.code} назван {row.name!r} — "
                    "ожидалось наименование из справочника СОД "
                    f"{IOS_SUBSECTION_NAMES[row.code]!r}"
                )


_assert_presets_are_sod_subsets()


def _assert_ios_subsections_are_full(
    names: Mapping[str, str] | None = None,
) -> None:
    """Инвариант: подразделы ИОС названы **полно** по ПП № 87 (§3.2 СОД).

    Проверяется механизм, а не константы: код подраздела обязан быть
    `ИОС<номер>`, наименование — `Подраздел 5.<номер>. <непустое название>`,
    набор — непрерывный `ИОС1`…`ИОС6`. Сокращённое имя («Электроснабжение»),
    сдвиг номера или пропуск подраздела роняют импорт так же, как правка
    пресета вне словаря (П1: составы не должны отличаться от СОД).

    Args:
        names: Проверяемый справочник (по умолчанию — модульный
            `IOS_SUBSECTION_NAMES`); аргумент нужен тесту гварда.

    Raises:
        RuntimeError: Нарушен формат кода или наименования, набор неполон.
    """
    source = names if names is not None else IOS_SUBSECTION_NAMES
    # В справочнике СОД подразделов раздела 5 ровно шесть (`ИОС1`…`ИОС6`).
    expected_codes = [f"ИОС{number}" for number in range(1, 7)]
    if list(source) != expected_codes:
        raise RuntimeError(
            "подразделы ИОС: ожидался непрерывный набор "
            f"{expected_codes}, получено {list(source)} — справочник СОД "
            "содержит ровно шесть подразделов раздела 5 (§3.2)"
        )
    for position, (code, name) in enumerate(source.items(), start=1):
        prefix = f"Подраздел 5.{position}. "
        if not name.startswith(prefix) or not name[len(prefix) :].strip():
            raise RuntimeError(
                f"подразделы ИОС: {code} назван {name!r} — ожидалось полное "
                f"наименование по ПП № 87, начинающееся с {prefix!r}"
            )


_assert_ios_subsections_are_full()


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
        Пресет СОД для пары (полный набор строк, включая строки подразделов
        `ИОС1`…`ИОС6` у ПД-нелинейного и ПП-пресетов); при неизвестной
        стадии/типе объекта — набор стадии по умолчанию: ПД — 19 строк
        (13 разделов + 6 подразделов), РД — 11 марок, ПП — 11 строк (5 + 6),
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
        # У жилого РД-проекта с ещё не пришедшим типом объекта сид создаст
        # `ТХ` (11 марок вместо 10); после первого pull К0-a лишняя строка
        # получит `mirror_state="archived"` (не удалится, §3.4).
        return RD_PRESET_11
    if stage_code == StageType.PP.value:
        return PP_PRESET_11
    return DEFAULT_SECTION_PRESET


def preset_for_stage(stage: str | StageType | None) -> tuple[SectionPreset, ...]:
    """Пресет по стадии без типа объекта — совместимая обёртка над `preset_for`.

    Рантайм (роут `POST /api/projects`, CLI-сид) выбирает набор через
    `preset_for(stage, object_type)`: тип объекта приходит из СОД и меняет
    набор (линейный/жилой РД, ПП отдельного словаря). Эта обёртка оставлена
    как **совместимый вход** для внешних вызовов и тестов; она возвращает
    набор стадии по умолчанию и не является точкой выбора пресета.
    """
    return preset_for(stage)


def preset_codes(preset: Iterable[SectionPreset]) -> frozenset[str]:
    """Все коды пресета, включая строки подразделов (для тестов и сверки).

    Для «что попадёт в `project_sections`» используйте
    `preset_top_level_codes`: подразделы в плоскую таблицу пока не пишутся.
    """
    return frozenset(item.code for item in preset)


def normalize_codes(codes: Collection[str]) -> frozenset[str]:
    """Нормализовать список кодов раздела: обрезка пробелов, без пустых.

    Доменная функция без I/O: используется и валидатором гранулярности,
    и сервисом разделов.
    """
    return frozenset(code.strip() for code in codes if (code or "").strip())
