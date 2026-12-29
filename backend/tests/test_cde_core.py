"""Тесты перенесённого ядра CDE-tracker (vitro_core): текст, календарь, листы, исключения."""

from datetime import date

from backend.src.domain.cde.vitro_core import (
    disciplines,
    exclusions,
    filename_utils,
    sheets,
    text_utils,
    workdays,
)


class TestTextUtils:
    def test_normalize_homoglyphs(self) -> None:
        assert text_utils.normalize_homoglyphs("АВС") == "ABC"
        assert text_utils.normalize_homoglyphs("abc") == "abc"

    def test_clean_leaf_key_strips_pdf(self) -> None:
        assert text_utils.clean_leaf_key("АВС.PDF") == "ABC"
        assert text_utils.clean_leaf_key("") == ""


class TestWorkdays:
    def test_holidays_and_workdays(self) -> None:
        assert not workdays.is_workday(date(2025, 1, 1))
        assert workdays.is_workday(date(2025, 1, 9))

    def test_add_workdays(self) -> None:
        assert workdays.add_workdays(date(2025, 1, 9), 1) == date(2025, 1, 10)
        # 10.01 (пт) + 1 раб. день = 13.01 (пн)
        assert workdays.add_workdays(date(2025, 1, 10), 1) == date(2025, 1, 13)

    def test_workdays_between(self) -> None:
        # 09.01 → 13.01: 10.01 (пт) и 13.01 (пн)
        assert workdays.workdays_between(date(2025, 1, 9), date(2025, 1, 13)) == 2
        assert workdays.workdays_between(date(2025, 1, 13), date(2025, 1, 9)) == 0


class TestSheets:
    def test_normalize_kit_code(self) -> None:
        assert sheets.normalize_kit_code(" ат-рд-ов2-c-00 ") == "АТ-РД-ОВ2-С-00"
        assert sheets.normalize_kit_code(None) == ""

    def test_is_valid_kit_code(self) -> None:
        assert sheets.is_valid_kit_code("АТ-РД-КЖ1-1-00")
        assert sheets.is_valid_kit_code("АТ-РД-ЛВС.АИС-С-00")
        assert not sheets.is_valid_kit_code("АТ-РД-КЖ1,2-С-П2.3.ВР")

    def test_unique_vitro_sheets_picks_latest_revision(self) -> None:
        rows = [
            {
                "id": 1,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "B",
                "status_date": "2026-01-01",
                "revision": "2.0",
            },
            {
                "id": 2,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "A",
                "status_date": "2026-02-01",
                "revision": "10.0",
            },
        ]
        uniq = sheets.unique_vitro_sheets(rows)
        assert len(uniq) == 1
        assert uniq[0]["id"] == 2

    def test_annulment_is_sticky(self) -> None:
        rows = [
            {
                "id": 1,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "АННУЛИРОВАНО",
                "status_date": "2026-01-01",
            },
            {
                "id": 2,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "C",
                "status_date": "2026-02-01",
            },
        ]
        uniq = sheets.unique_vitro_sheets(rows)
        assert uniq[0]["status"] == "АННУЛИРОВАНО"

    def test_kit_statuses_and_revision(self) -> None:
        rows = [
            {
                "id": 1,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "A",
                "status_date": "2026-01-01",
                "revision": "2.0",
            },
            {
                "id": 2,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.2",
                "status": "B",
                "status_date": "2026-02-15",
                "revision": "10.0",
            },
        ]
        sheets.configure_source(lambda: rows)
        try:
            statuses = sheets.get_kit_statuses(["ат-рд-кж1-с-00"])
            assert statuses == {"АТ-РД-КЖ1-С-00": "B"}
            rev = sheets.get_kit_revision_info(["АТ-РД-КЖ1-С-00"])
            assert rev["АТ-РД-КЖ1-С-00"] == {
                "revision": "10.0",
                "date": "15.02.2026",
            }
        finally:
            sheets.configure_source(lambda: [])

    def test_revision_compare_is_numeric(self) -> None:
        rows = [
            {
                "id": 1,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.1",
                "status": "A",
                "status_date": "2026-01-01",
                "revision": "2.0",
            },
            {
                "id": 2,
                "complex": "АТ-РД-КЖ1-С-00",
                "sheet_number": "1.2",
                "status": "A",
                "status_date": "2026-01-02",
                "revision": "10.0",
            },
        ]
        rev = sheets.get_kit_revision_info(["АТ-РД-КЖ1-С-00"], )
        assert rev  # источник пуст по умолчанию
        sheets.configure_source(lambda: rows)
        try:
            rev = sheets.get_kit_revision_info(["АТ-РД-КЖ1-С-00"])
            assert rev["АТ-РД-КЖ1-С-00"]["revision"] == "10.0"
        finally:
            sheets.configure_source(lambda: [])


class TestExclusions:
    def teardown_method(self) -> None:
        exclusions.configure(False)

    def test_suffix_zd_rule(self) -> None:
        exclusions.configure(True)
        assert exclusions.is_excluded("АТ-РД-КЖ1-С-00", "ЗД.01")
        assert exclusions.keep_sheet("АТ-РД-КЖ2-ГК-01", "ЗД-1-01")  # исключение
        assert exclusions.keep_sheet("АТ-РД-КЖ1-С-00", "1.1")

    def test_rule_disabled_by_default(self) -> None:
        assert not exclusions.has_rules()
        assert exclusions.keep_sheet("АТ-РД-КЖ1-С-00", "ЗД.01")


class TestFilenameUtils:
    def teardown_method(self) -> None:
        filename_utils.configure_project("", "", "")

    def test_export_filename_sanitizes(self) -> None:
        filename_utils.configure_project("ПР", "Объект", "Объект")
        name = filename_utils.export_filename("Отчет: КЖ/1", ext="xlsx", stamp=False)
        assert name == "ПР_Объект_Отчет_ КЖ_1.xlsx"

    def test_discipline_name(self) -> None:
        assert disciplines.discipline_name("01_АР") == "Архитектурные решения"
        assert disciplines.discipline_name("неизвестно") == "неизвестно"
