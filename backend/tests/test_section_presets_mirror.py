"""Пресеты = **построчное** зеркало пресетов СОД (Г1/Г2, контракт ред. 2.5).

Тесты не трогают БД: проверяются константы домена и гварды при импорте.

Источник ожидаемых значений — СОД и контракт спайна:

* `sod-project/storage/domain/project_templates.py`: `PRESETS` (12 пар
  «стадия × тип объекта»), `PD_SECTIONS[4]['subsections']` (6 подразделов
  раздела 5), `subsection_code` (код подраздела = раздел + номер);
* `SPINE_CONTRACTS_K1_K5.md` ред. 2.5, §3.3 (таблица строк подразделов: коды
  `ИОС1`…`ИОС6`, `parent_code='ИОС'`, порядок 6…11) и §3.3.1 (инвариант
  «пресет ⊆ справочник стадии», оговорка «по родителю» для подразделов).

Сверено 15.12.2026: коды, порядок и наименования совпадают с СОД один-к-одному,
размеры снимка К0-b — **19 строк** у нелинейного ПД-пресета (13 разделов +
6 подразделов) и **11** у ПП-пресета (5 + 6). Значения зафиксированы литералами
осознанно: тесты ГИП не должны зависеть от соседнего репозитория СОД (CI без
него), но обязаны падать при любом расхождении констант с этой записью.

Наименования строк верхнего уровня — локальный дефолт (СОД перезаписывает
`name`/`order` первым снимком К0-a, §3.4), поэтому проверяются коды и порядок,
а не префикс «Раздел N.». Наименования подразделов, наоборот, сверяются
дословно: единственный их источник — `IOS_SUBSECTION_NAMES`, и они попадают в
К0-b как есть.
"""

from __future__ import annotations

import pytest

from backend.src.domain.value_objects.enums import ObjectType, StageType
from backend.src.domain.value_objects.section_presets import (
    DEFAULT_SECTION_PRESET,
    IOS_SECTION_CODE,
    IOS_SECTION_ORDER,
    IOS_SUBSECTION_CODES,
    IOS_SUBSECTION_NAMES,
    IOS_SUBSECTION_PRESET,
    PD_PRESET_LINEAR_10,
    PD_PRESET_NONLINEAR_19,
    PD_SECTION_CODES,
    PD_STAGES,
    PP_PRESET_11,
    PP_SECTION_CODES,
    PRESETS,
    RD_PRESET_11,
    RD_PRESET_LINEAR_2,
    RD_PRESET_RESIDENTIAL_10,
    RD_SECTION_CODES,
    SECTION_CODES_BY_STAGE,
    SectionPreset,
    _assert_presets_are_sod_subsets,
    preset_codes,
    preset_for,
    preset_for_stage,
    preset_top_level,
    preset_top_level_codes,
)

# ---------- Ожидаемые значения из СОД (литералы, сверены 15.12.2026) ----------

#: ПП-пресет — 5 кодов верхнего уровня (§1.3.1: своего справочника у ПП нет).
_SOD_PP = ("ПЗ", "ПЗУ", "АР", "КР", "ИОС")

#: ПД-пресет нелинейного объекта — 13 кодов п. 3(1) ПП № 87.
_SOD_PD_NONLINEAR = (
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
)

#: ПД-пресет линейного объекта — 10 кодов п. 3(1)/3(2) ПП № 87.
_SOD_PD_LINEAR = (
    "ПЗ",
    "ПО",
    "ТКР",
    "ЗС",
    "ПОС",
    "ООС",
    "ПБ",
    "ТБЭ",
    "СМ",
    "ИД",
)

#: РД-пресеты — 10 марок (жилой) / 11 (с `ТХ`) / 2 линейные.
_SOD_RD_RESIDENTIAL = (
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
)
_SOD_RD_FULL = _SOD_RD_RESIDENTIAL + ("ТХ",)
_SOD_RD_LINEAR = ("СС", "АК")

#: Строки подразделов раздела 5 — дословно `PD_SECTIONS[4]['subsections']` СОД
#: (код из `subsection_code`, наименование из справочника, порядок из §3.3).
_SOD_IOS_SUBSECTION_ROWS = (
    ("ИОС1", "Подраздел 5.1. Система электроснабжения", 6),
    ("ИОС2", "Подраздел 5.2. Система водоснабжения", 7),
    ("ИОС3", "Подраздел 5.3. Система водоотведения", 8),
    ("ИОС4", (
        "Подраздел 5.4. Отопление, вентиляция и "
        "кондиционирование воздуха, тепловые сети"
    ), 9),
    ("ИОС5", "Подраздел 5.5. Сети связи", 10),
    ("ИОС6", "Подраздел 5.6. Система газоснабжения", 11),
)

#: 12 комбинаций «стадия × тип объекта»: коды верхнего уровня и размер снимка.
_SOD_PRESETS: dict[tuple[str, str], tuple[tuple[str, ...], int]] = {
    ("PP", "residential"): (_SOD_PP, 11),
    ("PP", "public"): (_SOD_PP, 11),
    ("PP", "industrial"): (_SOD_PP, 11),
    ("PP", "linear"): (_SOD_PP, 11),
    ("PD", "residential"): (_SOD_PD_NONLINEAR, 19),
    ("PD", "public"): (_SOD_PD_NONLINEAR, 19),
    ("PD", "industrial"): (_SOD_PD_NONLINEAR, 19),
    ("PD", "linear"): (_SOD_PD_LINEAR, 10),
    ("RD", "residential"): (_SOD_RD_RESIDENTIAL, 10),
    ("RD", "public"): (_SOD_RD_FULL, 11),
    ("RD", "industrial"): (_SOD_RD_FULL, 11),
    ("RD", "linear"): (_SOD_RD_LINEAR, 2),
}

#: Коды, которых в ПД-скоупе быть не должно (legacy-обозначения ГИП).
_LEGACY_PD_CODES = frozenset({"СХ", "ИО", "ТК", "ЭС", "ГС", "ПОД", "ЭОМ"})

#: Линейные марки РД — только в справочнике, не в пресетах (решение В13).
_SOD_RD_LINEAR_MARKS = frozenset(
    {"АД", "ПЖ", "ЭВ", "ЭК", "НВ", "НК", "ГСН", "ГСВ", "ТС", "ЭН"}
)

#: 16 кодов справочника ПД (13 разделов п. 3(1) + `ПО`/`ТКР`/`ЗС` п. 3(2)).
_SOD_PD_DICTIONARY = frozenset(_SOD_PD_NONLINEAR) | {"ПО", "ТКР", "ЗС"}


def _rows_with_subsections(top_level: tuple[str, ...]) -> tuple[str, ...]:
    """Последовательность строк снимка: за разделом `ИОС` — его подразделы."""
    position = top_level.index(IOS_SECTION_CODE)
    return (
        top_level[: position + 1]
        + tuple(row[0] for row in _SOD_IOS_SUBSECTION_ROWS)
        + top_level[position + 1 :]
    )


# ---------- Матрица 12 пар: коды, размер, порядок ----------


def test_presets_by_stage_and_object_type() -> None:
    """Пресет ГИП равен пресету СОД для каждой из 12 пар (§3.3.1).

    Контракт ред. 2.5: коды верхнего уровня — ПД 13/13/13/10, РД 10/11/11/2,
    ПП 5/5/5/5; строк в снимке К0-b — 19/19/19/10, 10/11/11/2, 11/11/11/11.
    Неизвестная стадия даёт ПД-набор как исторический дефолт сида, тип объекта
    `None` (до первого pull К0-a, §3.1.1) — нелинейный набор своей стадии.
    """
    assert set(PRESETS) == set(_SOD_PRESETS)
    for (stage, object_type), (codes, size) in _SOD_PRESETS.items():
        key = (stage, object_type)
        rows = PRESETS[key]
        assert preset_top_level_codes(rows) == set(codes), key
        assert len(rows) == size, key
        assert [row.order for row in rows] == list(range(1, size + 1)), key
        assert preset_for(stage, object_type) == rows, key

    # Enum-значения принимаются наравне со строками.
    assert preset_for(StageType.RD, ObjectType.LINEAR) == RD_PRESET_LINEAR_2
    assert PRESETS[("PD", "residential")] is PD_PRESET_NONLINEAR_19
    assert PRESETS[("PP", "linear")] is PP_PRESET_11

    # Стадия без типа объекта: нелинейный набор своей стадии (не линейный).
    assert preset_for_stage("PD") == PD_PRESET_NONLINEAR_19
    assert preset_for_stage(StageType.PD) == PD_PRESET_NONLINEAR_19
    assert preset_for_stage("PP") == PP_PRESET_11
    assert preset_for_stage(StageType.PP) == PP_PRESET_11
    assert preset_for_stage(StageType.RD) == RD_PRESET_11
    assert preset_for_stage(None) == DEFAULT_SECTION_PRESET
    assert preset_for_stage("XX") == DEFAULT_SECTION_PRESET
    assert preset_for_stage("EP") == DEFAULT_SECTION_PRESET
    assert preset_for("PD", "unknown") == PD_PRESET_NONLINEAR_19
    assert preset_for("RD", None) == RD_PRESET_11
    assert preset_for("PP", None) == PP_PRESET_11

    assert [item.order for item in RD_PRESET_11] == list(range(1, 12))
    assert [item.order for item in RD_PRESET_RESIDENTIAL_10] == list(range(1, 11))
    assert [item.order for item in PD_PRESET_LINEAR_10] == list(range(1, 11))


# ---------- Построчное зеркало: 19 строк ПД, 11 строк ПП ----------


def test_non_linear_pd_preset_is_line_by_line_mirror_of_sod() -> None:
    """Нелинейный ПД-пресет — 19 строк снимка К0-b, порядок и коды те же.

    13 разделов п. 3(1) + 6 строк подразделов `ИОС1`…`ИОС6` сразу за разделом
    `ИОС` (`parent_code='ИОС'`, порядок 6…11). Это и есть «пресеты ГИП
    совпадают с К0-b построчно» (§13, критерий готовности К0).
    """
    assert [row.code for row in PD_PRESET_NONLINEAR_19] == list(
        _rows_with_subsections(_SOD_PD_NONLINEAR)
    )
    assert [row.order for row in PD_PRESET_NONLINEAR_19] == list(range(1, 20))
    assert [
        (row.code, row.parent_code, row.order)
        for row in PD_PRESET_NONLINEAR_19
    ] == [
        (code, None, code_order)
        for code_order, code in enumerate(_SOD_PD_NONLINEAR[:5], start=1)
    ] + [
        (code, IOS_SECTION_CODE, order)
        for code, _, order in _SOD_IOS_SUBSECTION_ROWS
    ] + [
        (code, None, order)
        for order, code in enumerate(_SOD_PD_NONLINEAR[5:], start=12)
    ]


def test_pp_preset_is_line_by_line_mirror_of_sod() -> None:
    """ПП-пресет — 11 строк снимка К0-b: 5 кодов + 6 подразделов ИОС."""
    assert [row.code for row in PP_PRESET_11] == list(
        _rows_with_subsections(_SOD_PP)
    )
    assert [row.order for row in PP_PRESET_11] == list(range(1, 12))
    assert len(PP_PRESET_11) == 11


def test_linear_pd_and_rd_presets_have_no_subsection_rows() -> None:
    """У `PD:linear` и всех РД-пресетов строк подразделов нет (§3.3)."""
    assert not any(row.parent_code for row in PD_PRESET_LINEAR_10)
    assert not any(row.parent_code for row in RD_PRESET_RESIDENTIAL_10)
    assert not any(row.parent_code for row in RD_PRESET_11)
    assert not any(row.parent_code for row in RD_PRESET_LINEAR_2)

    # Подразделы входят ровно в те пресеты, где есть раздел `ИОС`.
    for (stage, object_type), rows in PRESETS.items():
        has_ios = IOS_SECTION_CODE in preset_top_level_codes(rows)
        has_subsections = any(row.parent_code for row in rows)
        assert has_ios == has_subsections, (stage, object_type)


# ---------- Единственный источник имён подразделов ----------


def test_ios_subsection_rows_come_from_the_name_dictionary() -> None:
    """Строки подразделов строятся из `IOS_SUBSECTION_NAMES`, а не дублируются.

    Наименования — дословно СОД (`PD_SECTIONS[4]['subsections']`), порядок —
    6…11 сразу за разделом `ИОС`, `parent_code` — `ИОС`, коды — производные
    (`ИОС` + номер), в словаре кодов разделов их нет.
    """
    assert [
        (row.code, row.name, row.order) for row in IOS_SUBSECTION_PRESET
    ] == list(_SOD_IOS_SUBSECTION_ROWS)
    assert IOS_SUBSECTION_PRESET == tuple(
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
    assert IOS_SUBSECTION_CODES == tuple(
        row[0] for row in _SOD_IOS_SUBSECTION_ROWS
    )
    # Коды подразделов — не коды словаря разделов (§3.3.1).
    assert not set(IOS_SUBSECTION_CODES) & set(PD_SECTION_CODES)
    assert not set(IOS_SUBSECTION_CODES) & set(RD_SECTION_CODES)


def test_subsection_row_edited_locally_is_rejected() -> None:
    """Правка строки подраздела (имя, код, родитель, пропуск) роняет гвард."""
    stage, object_type = StageType.PD.value, "residential"

    renamed = tuple(
        SectionPreset(row.code, "Электроснабжение", row.order, row.parent_code)
        if row.code == "ИОС1"
        else row
        for row in PD_PRESET_NONLINEAR_19
    )
    with pytest.raises(RuntimeError, match="наименование из справочника СОД"):
        _assert_presets_are_sod_subsets({(stage, object_type): renamed})

    # Код подраздела вне справочника (`ИОС7`): набор подразделов неполон.
    foreign_code = tuple(
        SectionPreset("ИОС7", row.name, row.order, row.parent_code)
        if row.code == "ИОС1"
        else row
        for row in PD_PRESET_NONLINEAR_19
    )
    with pytest.raises(RuntimeError, match="полный набор"):
        _assert_presets_are_sod_subsets({(stage, object_type): foreign_code})

    # Подраздел, приписанный чужому разделу (`ПЗ` подразделов не имеет).
    bad_parent = tuple(
        SectionPreset(row.code, row.name, row.order, "ПЗ")
        if row.code == "ИОС1"
        else row
        for row in PD_PRESET_NONLINEAR_19
    )
    with pytest.raises(RuntimeError, match="не поддержаны"):
        _assert_presets_are_sod_subsets({(stage, object_type): bad_parent})

    # Пропавший подраздел (`ИОС6`) ломает сплошной порядок снимка.
    missing = tuple(
        row for row in PD_PRESET_NONLINEAR_19 if row.code != "ИОС6"
    )
    with pytest.raises(RuntimeError):
        _assert_presets_are_sod_subsets({(stage, object_type): missing})

    # Модульные пресеты гвард проходят (это же проверяет импорт модуля).
    _assert_presets_are_sod_subsets()


# ---------- Инвариант §3.3.1 и запрет локальной правки (Г2) ----------


def test_every_preset_is_sod_subset() -> None:
    """Инвариант §3.3.1: пресет ⊆ справочник своей стадии; ПП ⊆ ПД-справочника.

    Строки верхнего уровня сверяются со справочником стадии, подразделы — по
    родителю (§3.3.1, оговорка ред. 2.5). Заодно проверяются асимметрии
    решения В13/ред. 2.5: `ПО`/`ТКР`/`ЗС` есть только в `PD:linear`, линейные
    марки РД — только в справочнике.
    """
    for (stage, object_type), rows in PRESETS.items():
        allowed = set(SECTION_CODES_BY_STAGE[stage])
        assert preset_top_level_codes(rows) <= allowed, (stage, object_type)
        for row in rows:
            if row.parent_code is not None:
                assert row.parent_code in allowed, (stage, object_type, row)

    assert SECTION_CODES_BY_STAGE["PP"] == PD_SECTION_CODES
    assert SECTION_CODES_BY_STAGE["PD"] == PD_SECTION_CODES
    assert SECTION_CODES_BY_STAGE["RD"] == RD_SECTION_CODES
    assert set(PD_SECTION_CODES) == _SOD_PD_DICTIONARY
    assert len(PD_SECTION_CODES) == 16
    assert set(RD_SECTION_CODES) == set(_SOD_RD_FULL) | _SOD_RD_LINEAR_MARKS
    assert len(RD_SECTION_CODES) == 21
    assert set(PP_SECTION_CODES) == set(_SOD_PP)

    for object_type in ("residential", "public", "industrial"):
        codes = preset_top_level_codes(PRESETS[("PD", object_type)])
        assert not codes & {"ПО", "ТКР", "ЗС"}, object_type
    assert {"ПО", "ТКР", "ЗС"} <= preset_top_level_codes(
        PRESETS[("PD", "linear")]
    )
    for rows in PRESETS.values():
        assert not preset_codes(rows) & _SOD_RD_LINEAR_MARKS

    # Кодов вне словаря СОД нет — ни legacy-обозначений, ни «своих» наборов.
    for (stage, object_type), rows in PRESETS.items():
        if stage == "RD":
            continue
        assert not preset_top_level_codes(rows) & _LEGACY_PD_CODES, (
            stage,
            object_type,
        )


def test_local_preset_edit_is_rejected() -> None:
    """Локальная правка пресета запрещена (Г2): гвард инварианта падает.

    Проверяется сам механизм, а не константы: набор с кодом вне справочника
    стадии, с неплотным порядком, с дублем кодов, с неизвестной стадией и с
    пустым `Mapping` (пустой проверяется как пустой, а не подменяется
    модульным `PRESETS`).
    """
    stage = StageType.PD.value
    bad_code = {
        (stage, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("СХ", "Схема планировочной организации", 2),
        )
    }
    with pytest.raises(RuntimeError, match="вне справочника СОД"):
        _assert_presets_are_sod_subsets(bad_code)

    bad_order = {
        (stage, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("АР", "Архитектурные решения", 3),
        )
    }
    with pytest.raises(RuntimeError, match="порядок не сплошной"):
        _assert_presets_are_sod_subsets(bad_order)

    duplicated = {
        (stage, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("ПЗ", "Пояснительная записка", 2),
        )
    }
    with pytest.raises(RuntimeError, match="дубли кодов"):
        _assert_presets_are_sod_subsets(duplicated)

    # Неизвестная стадия — `RuntimeError`, а не `KeyError` (правило гварда).
    with pytest.raises(RuntimeError, match="стадия вне справочника СОД"):
        _assert_presets_are_sod_subsets(
            {("XX", "residential"): (SectionPreset("ПЗ", "ПЗ", 1),)}
        )

    # ПП-пресет обязан совпадать со своим справочником кодов (§1.3.1).
    with pytest.raises(RuntimeError, match="не совпадают со справочником ПП"):
        _assert_presets_are_sod_subsets(
            {
                (StageType.PP.value, "public"): (
                    SectionPreset("ПЗ", "Пояснительная записка", 1),
                )
            }
        )

    # Пустой `Mapping` — это пустой набор, а не «проверить модульные PRESETS».
    _assert_presets_are_sod_subsets({})

    # Модульные пресеты гвард проходят.
    _assert_presets_are_sod_subsets()


# ---------- Что из пресета попадает в БД (плоская `project_sections`) ----------


def test_preset_top_level_is_what_goes_to_project_sections() -> None:
    """В `project_sections` идут 13 разделов ПД / 5 ПП, `order` — 1…n.

    Колонки `parent_code` в таблице нет до шага Г5, поэтому строки подразделов
    остаются в зеркале пресета и приходят в проект снимком К0-a. Проверяется
    именно поведение сида: перенумерация без «дыр» от подразделов.
    """
    pd_rows = preset_top_level(PD_PRESET_NONLINEAR_19)
    assert len(pd_rows) == 13
    assert [row.code for row in pd_rows] == list(_SOD_PD_NONLINEAR)
    assert [row.order for row in pd_rows] == list(range(1, 14))
    assert all(row.parent_code is None for row in pd_rows)

    pp_rows = preset_top_level(PP_PRESET_11)
    assert [row.code for row in pp_rows] == list(_SOD_PP)
    assert [row.order for row in pp_rows] == list(range(1, 6))

    # `preset_codes` — все строки зеркала, `preset_top_level_codes` — только БД.
    assert len(preset_codes(PD_PRESET_NONLINEAR_19)) == 19
    assert len(preset_top_level_codes(PD_PRESET_NONLINEAR_19)) == 13
    assert len(preset_codes(PP_PRESET_11)) == 11
    assert len(preset_top_level_codes(PP_PRESET_11)) == 5


def test_pd_preset_is_mirror_of_sod() -> None:
    """ПД-пресет — 13 кодов ПД-справочника верхнего уровня, legacy-кодов нет."""
    assert len(PD_PRESET_NONLINEAR_19) == 19
    assert DEFAULT_SECTION_PRESET is PD_PRESET_NONLINEAR_19
    assert PD_STAGES == {"PD"}
    assert preset_top_level_codes(PD_PRESET_NONLINEAR_19) == set(
        _SOD_PD_NONLINEAR
    )
    assert not preset_top_level_codes(PD_PRESET_NONLINEAR_19) & _LEGACY_PD_CODES


def test_pp_preset_is_exactly_five_sod_codes() -> None:
    """ПП-пресет — 5 кодов верхнего уровня (§1.3.1) и ⊆ ПД-пресета по кодам."""
    assert preset_top_level_codes(PP_PRESET_11) == set(_SOD_PP)
    assert [row.code for row in preset_top_level(PP_PRESET_11)] == list(_SOD_PP)
    assert all(row.name.strip() for row in PP_PRESET_11)
    assert preset_top_level_codes(PP_PRESET_11) < preset_top_level_codes(
        PD_PRESET_NONLINEAR_19
    )
