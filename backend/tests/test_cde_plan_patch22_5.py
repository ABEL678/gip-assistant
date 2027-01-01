"""Портированные регресс-тесты test_patch22_5 (39 проверок, pandas/openpyxl).

Оригинал: vitro-tracker/scripts/test_patch22_5.py. Проверяют:
БЛОК 1 — журнал загрузок плана: в колонке «Строк» нет "", тип — nullable
Int64 (иначе падение Arrow); БЛОК 2 — детальная таблица плана: позиция с
qty = NULL не теряется и не роняет сборку.
"""

from __future__ import annotations

import pandas as pd
import pytest

from backend.src.domain.cde.vitro_core.plan_core import (
    STATUS_PLANNED,
    build_import_log_rows,
    build_overview,
    build_sheet_plan_table,
)

try:  # pyarrow не обязателен в окружении тестов
    import pyarrow as pa
except ImportError:  # pragma: no cover
    pa = None


def _arrow_conversion(df: pd.DataFrame) -> None:
    """Проверка Arrow-конверсии; без pyarrow — эквивалентные инварианты."""
    if pa is not None:
        pa.Table.from_pandas(df)
        return
    # Без pyarrow проверяем то же свойство: в колонке нет смеси строк и чисел
    for col in df.columns:
        values = [
            v
            for v in df[col].tolist()
            if v is not None and not (isinstance(v, float) and pd.isna(v))
        ]
        kinds = {type(v) for v in values}
        assert not (
            any(isinstance(v, str) for v in values)
            and any(
                isinstance(v, (int, float)) and not isinstance(v, bool)
                for v in values
            )
        ), f"колонка «{col}» смешивает строки и числа: {kinds}"


def _arrow_type_of(df: pd.DataFrame, col: str) -> str:
    if pa is not None:
        return str(pa.Table.from_pandas(df).schema.field(col).type)
    return str(df[col].dtype)


def log_rows(*specs):
    return [
        {
            "timestamp": ts,
            "event": ev,
            "message": msg,
            "rows": rw,
            "status": st,
        }
        for ts, ev, msg, rw, st in specs
    ]


# ---------------------------------------------------------------------------
#  БЛОК 1 — журнал загрузок: никаких "" в колонке «Строк»
# ---------------------------------------------------------------------------


def test_import_log_no_empty_strings_and_int64() -> None:
    rows = log_rows(
        ("2026-11-19T18:40:00", "plan_import", "Ведомость чертежей: 12 листов", 12, "OK"),
        ("2026-11-19T18:41:00", "plan_clear", "План выдачи очищен", 0, "OK"),
        ("2026-11-19T18:42:00", "plan_import", "Замечания разбора (комплекты)", 0, "WARN"),
        ("2026-11-19T18:43:00", "plan_import", "Ведомость без числа строк", None, "OK"),
    )
    df = build_import_log_rows(rows)

    assert len(df) == 4
    assert str(df["Строк"].dtype) == "Int64"
    assert not any(isinstance(v, str) for v in df["Строк"].tolist())
    assert (
        pd.isna(df["Строк"].iloc[1])
        and pd.isna(df["Строк"].iloc[2])
        and pd.isna(df["Строк"].iloc[3])
    )
    assert df["Строк"].iloc[0] == 12
    assert df["Событие"].iloc[1] == "Очистка плана"
    assert df["Статус"].iloc[2] == "WARN"

    df_null_ts = build_import_log_rows(
        log_rows((None, "plan_import", "Без даты", 3, "OK"))
    )
    assert df_null_ts["Дата (МСК)"].iloc[0] == ""

    try:
        _arrow_conversion(df)
        assert True
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")

    assert _arrow_type_of(df, "Строк") in ("Int64", "int64", "large_string")
    if pa is not None:
        assert pa.types.is_integer(pa.Table.from_pandas(df).schema.field("Строк").type)

    df_only_nums = build_import_log_rows(
        log_rows(
            ("2026-11-19T18:40:00", "plan_import", "Ведомость: 5", 5, "OK"),
            ("2026-11-19T18:41:00", "plan_import", "Ведомость: 7", 7, "OK"),
        )
    )
    assert str(df_only_nums["Строк"].dtype) == "Int64"
    assert df_only_nums["Строк"].tolist() == [5, 7]

    df_all_empty = build_import_log_rows(
        log_rows(
            ("2026-11-19T18:40:00", "plan_clear", "Очистка", 0, "OK"),
            ("2026-11-19T18:41:00", "plan_clear", "Очистка", None, "OK"),
        )
    )
    try:
        _arrow_conversion(df_all_empty)
        assert True
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")

    df_empty = build_import_log_rows([])
    assert df_empty.empty
    assert list(df_empty.columns) == [
        "Дата (МСК)",
        "Событие",
        "Строк",
        "Статус",
        "Сообщение",
    ]
    try:
        _arrow_conversion(df_empty)
        assert True
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")

    df_text = build_import_log_rows(
        log_rows(
            ("2026-11-19T18:40:00", "plan_import", "«12» текстом", "12", "OK"),
            ("2026-11-19T18:41:00", "plan_import", "мусор", "n/a", "OK"),
            ("2026-11-19T18:42:00", "plan_import", "дробное", 12.7, "OK"),
        )
    )
    assert df_text["Строк"].iloc[0] == 12
    assert pd.isna(df_text["Строк"].iloc[1])
    assert pd.isna(df_text["Строк"].iloc[2])
    try:
        _arrow_conversion(df_text)
        assert True
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
#  БЛОК 2 — детальная таблица: позиция БЕЗ планового количества
# ---------------------------------------------------------------------------
KIT = "АТ-РД-КЖ1-1-00"
KIT_NOQTY = "АТ-РД-КЖ2-1-00"

FLT = {
    "disc": [],
    "section": [],
    "kits": [],
    "block_codes": [],
    "marka": "",
    "extra": {"kit_status": (), "only_dated": False},
}


def _plan_kits_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "code": KIT,
                "name": "Комплект КЖ1",
                "discipline": "КЖ",
                "section": "Раздел 1",
                "plan_status": "План",
                "due_date": None,
            }
        ]
    )


def _drawings_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "kit_code": KIT,
                "sheet_no": "1",
                "title": "Лист без количества",
                "discipline": "",
                "section": "",
                "qty": None,
                "planned_date": None,
            },
            {
                "kit_code": KIT,
                "sheet_no": "2",
                "title": "Лист с количеством",
                "discipline": "",
                "section": "",
                "qty": 3,
                "planned_date": "2026-12-01",
            },
        ]
    )


def test_detail_table_null_qty_keeps_rows() -> None:
    plan_kits = _plan_kits_df()
    drawings = _drawings_df()
    overview = build_overview(plan_kits, drawings, [], include_vitro_only=True)
    assert len(overview) == 1
    assert int(overview["sheets_plan"].iloc[0]) == 3

    detail = build_sheet_plan_table(
        overview, drawings, [], plan_kits, FLT, None, None
    )
    assert len(detail) == 2
    assert "1" in detail["Номер листа"].tolist()
    assert "Лист без количества" in detail["Наименование листа"].tolist()

    for col in ("Комплект(ы)", "Номер листа", "Наименование листа"):
        series = detail[col]
        assert not pd.api.types.is_numeric_dtype(series)

    try:
        _arrow_conversion(detail)
        assert True
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")

    assert pd.isna(
        detail.loc[detail["Номер листа"] == "1", "Плановая дата"].iloc[0]
    )
    assert (
        str(detail.loc[detail["Номер листа"] == "2", "Плановая дата"].iloc[0])
        == "2026-12-01"
    )


def test_detail_table_all_null_qty() -> None:
    plan_kits = pd.concat(
        [
            _plan_kits_df(),
            pd.DataFrame(
                [
                    {
                        "code": KIT_NOQTY,
                        "name": "Комплект КЖ2",
                        "discipline": "КЖ",
                        "section": "Раздел 2",
                        "plan_status": "План",
                        "due_date": None,
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    drawings = pd.concat(
        [
            _drawings_df(),
            pd.DataFrame(
                [
                    {
                        "kit_code": KIT_NOQTY,
                        "sheet_no": no,
                        "title": f"Лист {no} без количества",
                        "discipline": "",
                        "section": "",
                        "qty": None,
                        "planned_date": None,
                    }
                    for no in ("1", "2", "3")
                ]
            ),
        ],
        ignore_index=True,
    )
    overview = build_overview(plan_kits, drawings, [], include_vitro_only=True)
    row_noqty = overview[overview["code"] == KIT_NOQTY]
    assert len(row_noqty) == 1
    assert int(row_noqty["sheets_plan"].iloc[0]) == 0

    detail = build_sheet_plan_table(
        overview, drawings, [], plan_kits, FLT, None, None
    )
    detail_noqty = detail[detail["Комплект(ы)"] == KIT_NOQTY].reset_index(
        drop=True
    )
    assert len(detail_noqty) == 3
    assert sorted(detail_noqty["Номер листа"].tolist()) == ["1", "2", "3"]
    assert bool(detail_noqty["Плановая дата"].isna().all())
    assert set(detail_noqty["Статус выдачи"].tolist()) == {STATUS_PLANNED}

    try:
        _arrow_conversion(detail_noqty)
        assert True
        arrow_date_type = _arrow_type_of(detail_noqty, "Плановая дата")
        assert "string" not in arrow_date_type
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"Arrow-конверсия не прошла: {type(exc).__name__}: {exc}")
