"""Чистый старт по СОД: в сиде и пресетах нет кодов вне словаря СОД.

Основание — решение владельца от 14.12.2026: старые данные ГИП не переносятся,
база разворачивается с нуля, архивов нет, СОД — единственный источник истины,
состав проекта и комплектов РД не должен отличаться от СОД. Поэтому проверяется
не «файл существует», а инварианты чистого старта:

- (а) пресеты и вмороженный пресет сид-миграции `d0e1f2a3b4c5` состоят только
  из кодов словаря СОД (пресет ⊆ справочник своей стадии);
- (б) раздела `ПОД` нет нигде (по ПП № 87 он входит в `ПОС`), `ПОС` — есть;
- (в) подразделы ИОС названы **полно** по ПП № 87 («Подраздел 5.1. Система
  электроснабжения» … «Подраздел 5.6. Система газоснабжения»);
- (г) карт переименования legacy-кодов (`СХ→ПЗУ`, `ИО→ИОС`, `ТК→ТХ`,
  `ВК→ИОС2`+`ИОС3`) в коде и в ревизиях нет — переносить нечего;
- (д) цепочка Alembic линейна, у неё одна голова, и ревизии переноса кодов
  `c4e6a8b0d2f4` в ней больше нет.

Тесты не трогают БД: проверяются константы, файлы ревизий и гварды домена.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

from backend.src.domain.value_objects.section_presets import (
    IOS_SECTION_CODE,
    IOS_SUBSECTION_CODES,
    IOS_SUBSECTION_NAMES,
    IOS_SUBSECTION_PRESET,
    PD_PRESET_NONLINEAR_19,
    PD_SECTION_CODES,
    PP_PRESET_11,
    PRESETS,
    RD_SECTION_CODES,
    SECTION_CODES_BY_STAGE,
    SectionPreset,
    _assert_ios_subsections_are_full,
    preset_codes,
    preset_top_level_codes,
)

_BACKEND = Path(__file__).resolve().parents[1]
_VERSIONS_DIR = _BACKEND / "alembic" / "versions"
_SRC_DIR = _BACKEND / "src"
_SCRIPTS_DIR = _BACKEND / "scripts"

#: Ревизия переноса старых кодов в данных (шаг Г3, отчёт В10) — удалена по
#: решению владельца: переносить нечего, база пересоздаётся.
_REMOVED_MIGRATION_REVISION = "c4e6a8b0d2f4"

#: Коды локального справочника ГИП, которых в словаре разделов СОД нет.
#: `ОВ`/`ВК`/`СС` — законные **марки РД**, поэтому запрещены только там, где
#: действует ПД-справочник (проверяется отдельно, ниже); `ЭОМ` — тоже
#: законная РД-марка, но в ПД-скоупе это legacy-обозначение (аудит m5).
_LEGACY_PD_CODES = frozenset({"СХ", "ИО", "ТК", "ЭС", "ГС", "ПОД", "ЭОМ"})

#: Полные наименования подразделов раздела 5 по ПП № 87 из справочника СОД
#: (`PD_SECTIONS[4]['subsections']`, контракт спайна §3.2) — дословно.
_SOD_IOS_SUBSECTIONS = {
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


def _load_seed_migration() -> Any:
    """Загрузить модуль сид-миграции по пути (Alembic не публикует ревизии)."""
    path = _VERSIONS_DIR / "d0e1f2a3b4c5_seed_project_sections.py"
    spec = importlib.util.spec_from_file_location("gip_seed_sections_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_migration = _load_seed_migration()


# ---------- (а) только коды словаря СОД ----------


def test_presets_contain_only_sod_dictionary_codes() -> None:
    """Коды верхнего уровня каждого пресета — подмножество справочника стадии.

    Строки подразделов проверяются по родителю (§3.3.1, оговорка ред. 2.5):
    их коды (`ИОС1`…`ИОС6`) не коды словаря и в справочник не входят.
    """
    for (stage, object_type), rows in PRESETS.items():
        top_codes = preset_top_level_codes(rows)
        assert top_codes <= set(SECTION_CODES_BY_STAGE[stage]), (
            stage,
            object_type,
        )
        # Строки подразделов — единственные строки вне словаря стадии.
        assert preset_codes(rows) - top_codes <= set(IOS_SUBSECTION_CODES)
    assert preset_top_level_codes(PD_PRESET_NONLINEAR_19) <= set(PD_SECTION_CODES)
    assert preset_top_level_codes(PP_PRESET_11) <= set(PD_SECTION_CODES)


def test_seed_migration_preset_contains_only_sod_dictionary_codes() -> None:
    """Вмороженный в сид-миграцию пресет — тоже только словарь СОД.

    Ревизия `d0e1f2a3b4c5` держит копию пресета «на дату» и накатывается на
    новой базе до появления проектов (no-op), но её константы обязаны совпадать
    со словарём СОД: иначе сид — при любом проекте в базе — снова завёл бы
    legacy-коды.
    """
    pd_codes = {row[0] for row in seed_migration.PD_PRESET}
    rd_codes = {row[0] for row in seed_migration.RD_PRESET}
    assert pd_codes <= set(PD_SECTION_CODES), pd_codes - set(PD_SECTION_CODES)
    assert rd_codes <= set(RD_SECTION_CODES), rd_codes - set(RD_SECTION_CODES)

    # Тринадцать кодов ПП № 87 п. 3(1) и 11 базовых марок РД, порядок сплошной.
    # Строк подразделов в вмороженном пресете нет: `project_sections` плоская,
    # подразделы приходят снимком К0-a (шаг Г5).
    assert pd_codes == set(preset_top_level_codes(PD_PRESET_NONLINEAR_19))
    assert [row[2] for row in seed_migration.PD_PRESET] == list(range(1, 14))
    assert [row[2] for row in seed_migration.RD_PRESET] == list(range(1, 12))
    # Наименования — как у строк верхнего уровня пресета приложения (одна
    # копия справочника СОД).
    assert {row[0]: row[1] for row in seed_migration.PD_PRESET} == {
        row.code: row.name
        for row in PD_PRESET_NONLINEAR_19
        if row.parent_code is None
    }


# ---------- (б) ПОД нет, ПОС есть ----------


def test_pod_section_is_absent_and_pos_is_present() -> None:
    """`ПОД` отдельного раздела нет (входит в `ПОС`), `ПОС` — есть.

    По ПП № 87 «Проект организации работ по сносу» отдельным разделом не
    является: он входит в `ПОС` (решение владельца 14.12.2026). Проверяются
    все места, где мог бы появиться код: пресеты, справочники, сид-миграция.
    """
    everywhere = {
        "PD_SECTION_CODES": set(PD_SECTION_CODES),
        "RD_SECTION_CODES": set(RD_SECTION_CODES),
        "PD_PRESET": {row.code for row in PD_PRESET_NONLINEAR_19},
        "PP_PRESET": {row.code for row in PP_PRESET_11},
        "seed_PD_PRESET": {row[0] for row in seed_migration.PD_PRESET},
        "seed_RD_PRESET": {row[0] for row in seed_migration.RD_PRESET},
    }
    for (stage, object_type), rows in PRESETS.items():
        everywhere[f"preset:{stage}:{object_type}"] = preset_codes(rows)

    for label, codes in everywhere.items():
        assert "ПОД" not in codes, f"ПОД вернулся в {label}"

    # `ПОС` — в каждом ПД-пресете (13/13/13/10) и ни в ПП-, ни в РД-пресете.
    for (stage, object_type), rows in PRESETS.items():
        assert ("ПОС" in preset_codes(rows)) is (stage == "PD"), (
            stage,
            object_type,
        )


# ---------- (в) полные наименования подразделов ИОС ----------


def test_ios_subsections_have_full_pp87_names() -> None:
    """Подразделы ИОС названы полно по ПП № 87 (не «Электроснабжение» и т. п.).

    С ред. 2.5 строки подразделов — **часть** пресета (19 строк у нелинейного
    ПД, 11 у ПП), а не отдельная константа: каждая из них берёт наименование из
    `IOS_SUBSECTION_NAMES`, поэтому проверяется и справочник, и строки.
    """
    assert dict(IOS_SUBSECTION_NAMES) == _SOD_IOS_SUBSECTIONS
    assert IOS_SUBSECTION_CODES == ("ИОС1", "ИОС2", "ИОС3", "ИОС4", "ИОС5", "ИОС6")
    for position, (code, name) in enumerate(IOS_SUBSECTION_NAMES.items(), start=1):
        assert name.startswith(f"Подраздел 5.{position}. ")
        assert name.split(". ", 1)[1].strip(), f"{code}: пустое наименование"

    # Коды подразделов — производные: в словаре разделов их нет (§3.3.1).
    assert not set(IOS_SUBSECTION_CODES) & set(PD_SECTION_CODES)
    assert not set(IOS_SUBSECTION_CODES) & set(RD_SECTION_CODES)

    # Строки подразделов входят ровно в те пресеты, где есть раздел `ИОС`,
    # и называют их дословно тем же справочником.
    for (stage, object_type), rows in PRESETS.items():
        subsections = [row for row in rows if row.parent_code is not None]
        has_ios = IOS_SECTION_CODE in preset_top_level_codes(rows)
        assert bool(subsections) is has_ios, (stage, object_type)
        for row in subsections:
            assert row.parent_code == IOS_SECTION_CODE, (stage, object_type)
            assert row.name == IOS_SUBSECTION_NAMES[row.code], (
                stage,
                object_type,
                row,
            )
    assert [
        (row.code, row.name) for row in IOS_SUBSECTION_PRESET
    ] == list(IOS_SUBSECTION_NAMES.items())


def test_short_ios_subsection_name_is_rejected() -> None:
    """Гвард подразделов падает на сокращённом имени и неполном наборе."""
    short = dict(IOS_SUBSECTION_NAMES)
    short["ИОС1"] = "Электроснабжение"
    with pytest.raises(RuntimeError, match="полное наименование"):
        _assert_ios_subsections_are_full(short)

    renamed = dict(IOS_SUBSECTION_NAMES)
    renamed["ИОС2"] = "Подраздел 5.3. Система водоснабжения"  # номер не тот
    with pytest.raises(RuntimeError, match="полное наименование"):
        _assert_ios_subsections_are_full(renamed)

    empty_title = dict(IOS_SUBSECTION_NAMES)
    empty_title["ИОС5"] = "Подраздел 5.5. "
    with pytest.raises(RuntimeError, match="полное наименование"):
        _assert_ios_subsections_are_full(empty_title)

    incomplete = {
        code: name for code, name in IOS_SUBSECTION_NAMES.items() if code != "ИОС6"
    }
    with pytest.raises(RuntimeError, match="непрерывный набор"):
        _assert_ios_subsections_are_full(incomplete)

    _assert_ios_subsections_are_full()  # модульный справочник гвард проходит


# ---------- (г) нет карт переименования legacy-кодов ----------

#: Пара «legacy-код → код СОД» в литерале словаря (`"СХ": "ПЗУ"`, `'ИО': 'ИОС'`).
_LEGACY_CODE_PAIR_RE = re.compile(
    r"""["'](?:СХ|ИО|ТК|ВК)["']\s*:\s*["'](?:ПЗУ|ИОС|ИОС2|ИОС3|ТХ)["']"""
)


def test_no_legacy_code_maps_in_sources() -> None:
    """Карт `СХ→ПЗУ` / `ИО→ИОС` / `ТК→ТХ` / `ВК→ИОС2`+`ИОС3` в коде нет.

    Переносить старые значения не нужно (база пересоздаётся), поэтому словари
    переименования и любые «алиасы» кодов не должны вернуться ни в домен, ни в
    ревизии Alembic, ни в скрипты: скан идёт по `backend/src`,
    `backend/alembic/versions` **и** `backend/scripts` (аудит m5 — раньше
    `scripts` не проверялся).

    Ищется не только конкретное имя (`RENAME_MAP`, `SPLIT_MAP`,
    `migrate_section_codes`), но и **характерный признак** карты: имя
    константы/функции про переименование или разбиение кодов разделов, а также
    пара «legacy-код → код СОД» в литерале словаря. Так карта под другим именем
    (`LEGACY_ALIASES`, `SECTION_CODE_MAP`, …) тоже падает.
    """
    forbidden_markers = (
        "RENAME_MAP",
        "SPLIT_MAP",
        "migrate_section_codes",
        "rename_section_codes",
        "split_section_codes",
        "SECTION_CODE_MAP",
        "SECTION_CODE_ALIASES",
        "SECTION_CODE_RENAME",
        "CODE_RENAME",
    )
    scanned = [path for path in _SRC_DIR.rglob("*.py")]
    scanned += [path for path in _VERSIONS_DIR.glob("*.py")]
    scanned += [path for path in _SCRIPTS_DIR.rglob("*.py")]
    assert _SCRIPTS_DIR.is_dir(), "каталог backend/scripts не найден — скан неполон"

    hits = [
        f"{path.name}:{marker}"
        for path in scanned
        for marker in forbidden_markers
        if marker in path.read_text(encoding="utf-8")
    ]
    assert not hits, f"найдены карты переименования кодов: {hits}"

    # Пара «legacy → код СОД» в литерале словаря: `"СХ": "ПЗУ"` и т. п.
    pair_hits = [
        f"{path.name}:{match.group(0)}"
        for path in scanned
        for match in _LEGACY_CODE_PAIR_RE.finditer(
            path.read_text(encoding="utf-8")
        )
    ]
    assert not pair_hits, f"найдена карта переименования кодов: {pair_hits}"


def test_no_legacy_pd_codes_in_pd_scope() -> None:
    """`СХ`/`ИО`/`ТК`/`ЭС`/`ГС`/`ПОД` нет ни в справочнике ПД, ни в ПД-пресетах."""
    assert not _LEGACY_PD_CODES & set(PD_SECTION_CODES)
    for (stage, object_type), rows in PRESETS.items():
        if stage == "RD":
            continue
        assert not _LEGACY_PD_CODES & preset_codes(rows), (stage, object_type)


# ---------- (д) цепочка ревизий линейна, переноса кодов в ней нет ----------

_REVISION_RE = re.compile(
    r"^revision(?::\s*[^=]+)?\s*=\s*['\"]([^'\"]+)['\"]", re.MULTILINE
)
_DOWN_REVISION_RE = re.compile(
    r"^down_revision(?::\s*[^=]+)?\s*=\s*(?:['\"]([^'\"]+)['\"]|None)",
    re.MULTILINE,
)


def _revisions() -> dict[str, str | None]:
    """Карта «ревизия → down_revision» по файлам `alembic/versions`."""
    result: dict[str, str | None] = {}
    for path in _VERSIONS_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        revision_match = _REVISION_RE.search(text)
        if revision_match is None:
            continue  # `__init__.py`
        down_match = _DOWN_REVISION_RE.search(text)
        result[revision_match.group(1)] = (
            down_match.group(1) if down_match and down_match.group(1) else None
        )
    return result


def test_alembic_chain_is_linear_with_single_head() -> None:
    """Одна голова, цепочка без пропусков, ревизии переноса кодов нет."""
    revisions = _revisions()
    assert revisions, "ревизии Alembic не найдены"
    assert _REMOVED_MIGRATION_REVISION not in revisions

    referenced = {down for down in revisions.values() if down is not None}
    heads = set(revisions) - referenced
    assert len(heads) == 1, f"ожидалась одна голова, найдено {sorted(heads)}"

    # Цепочка от головы до базовой ревизии проходит через все файлы.
    ordered: list[str] = []
    current: str | None = heads.pop()
    while current is not None:
        assert current in revisions, f"down_revision {current!r} без файла ревизии"
        ordered.append(current)
        current = revisions[current]
    assert sorted(ordered) == sorted(revisions)
    assert len(ordered) == len(revisions)


def test_pd_presets_do_not_use_short_ios_subsection_names() -> None:
    """В ПД/ПП-пресетах (где есть раздел `ИОС`) нет сокращённых имён подразделов.

    Марки РД (`СС` = «Сети связи» и т. п.) — самостоятельные разделы, а не
    подразделы, поэтому проверка ограничена стадиями с разделом `ИОС`.
    """
    short_names = {name.split(". ", 1)[1] for name in _SOD_IOS_SUBSECTIONS.values()}
    for (stage, object_type), rows in PRESETS.items():
        if stage == "RD":
            continue
        for row in rows:
            assert isinstance(row, SectionPreset)
            assert row.name.strip() not in short_names, (stage, object_type, row)
