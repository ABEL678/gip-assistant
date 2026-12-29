# vitro/exclusions.py
"""
Единый механизм исключения листов из трекинга (v1.5).

ПРАВИЛО (одно, суффиксное)
--------------------------
Лист исключается, если его полный шифр в канонической форме

    canon(complex) + "-" + canon(sheet_number)

оканчивается на «ЗД», затем точку или дефис, затем номер (возможно
многосоставный):

    ЗД[.\\-]\\d+(?:[.\\-]\\d+)*$

Проверяется именно КОНЕЦ строки: «ЗД» в начале или середине шифра
(например, комплекс «АТ-РД-ЭМ.ОЗДС-С-00») под правило не попадает.

Исключение из правила (единственное, точное совпадение канонического
полного шифра): закладная деталь

    АТ-РД-КЖ2-ГК-01-ЗД-1-01

Она не исключается, хотя формально оканчивается на «ЗД-1-01».

Правило намеренно НЕ смотрит на название листа: под него попадают и
задания, и служебные листы с ЗД-индексами («Таблица сигналов…»,
«Журнал IP адресов», листы «на удаление»).

ГДЕ ХРАНИТСЯ
-----------
Таблица ``ui_exclusions`` в основной SQLite-базе. Новая схема — одна
строка::

    kind = 'suffix_zd', value = 'ЗД'

Наличие строки = правило включено; пустая таблица = выключено.
Старые правила (``sheet``, ``name_prefix``) при старте приложения
мигрируются: удаляются, вместо них записывается одно суффиксное
(``migrate_legacy_rules``).

Почему БД, а не session_state / JSON-файл:
  * приложение многопользовательское — настройка должна быть видна
    всем и переживать перезапуск;
  * SQLite уже является единственным хранилищем состояния приложения
    (план, категории, журнал), отдельный конфиг-файл добавил бы вторую
    точку правды и проблемы с правами/бэкапом;
  * изменение настройки — это коммит в БД, поэтому встроенный
    ``PRAGMA data_version`` (vitro/_cache.py) сам инвалидирует
    versioned-кэши.

ЕДИНАЯ ТОЧКА ПРИМЕНЕНИЯ
-----------------------
  * ``filter_df`` / ``filter_document_rows`` / ``filter_plan_df`` —
    pandas/списки строк;
  * ``sql_keep_doc`` / ``sql_keep_comment`` / ``sql_keep_plan`` —
    SQL-условие, которое вставляется в запросы, идущие мимо
    загрузчиков. Условие использует SQLite-функции
    ``vitro_keep_doc`` / ``vitro_keep_plan``, зарегистрированные в
    ``sqlite_db.get_conn``; когда правило выключено, возвращается
    «1=1» и запрос не замедляется.

Исключение — ТОЛЬКО чтение/подсчёт. Ни одна функция модуля не меняет
documents/comments/plan_drawings.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
#  Константы
# ---------------------------------------------------------------------------
KIND_SUFFIX = "suffix_zd"
SUFFIX_VALUE = "ЗД"

# Старые виды правил — только для миграции.
LEGACY_KINDS = ("sheet", "name_prefix")

# Полный шифр оканчивается на ЗД + ./- + номер (возможно многосоставный).
ZD_SUFFIX_RE = re.compile(r"ЗД[.\-]\d+(?:[.\-]\d+)*$")

# Единственное исключение: закладная деталь (не задание).
ZD_EXCEPTION = "АТ-РД-КЖ2-ГК-01-ЗД-1-01"

# Латинские двойники кириллицы — тот же набор, что в sheets._LAT2CYR.
_LAT2CYR = str.maketrans({
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К",
    "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х",
})

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ui_exclusions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    value      TEXT NOT NULL,
    created_at TEXT,
    created_by TEXT,
    UNIQUE(kind, value)
)
"""


# ---------------------------------------------------------------------------
#  Нормализация значений
# ---------------------------------------------------------------------------
def _text(value) -> str:
    """None/NaN → '', остальное → строка без пробелов по краям.

    Неразрывный пробел и табуляция приводятся к обычному пробелу:
    именно такие варианты встречаются в выгрузке Витро.
    """
    if value is None:
        return ""
    try:
        import pandas as pd
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        # pd.isna(list/array) → массив; для скалярных значений сюда
        # не попадаем, но не должны падать на нестандартном входе.
        pass
    return (str(value)
            .replace("\xa0", " ")
            .replace("\t", " ")
            .strip())


def canon_sheet(value) -> str:
    """Каноническая форма номера/шифра листа.

    « зд.01. » → «ЗД.01»; «ЗД.01…» → «ЗД.01»; латинские двойники →
    кириллица. Внутренние точки и дефисы сохраняются: «ЗД.01-1» —
    отдельный лист и не склеивается с «ЗД.01».
    """
    s = _text(value).upper().translate(_LAT2CYR)
    # Транслитерация «AT-RD-…» → «АТ-РД-…» (типовая запись из Excel).
    s = s.replace("-RD-", "-РД-")
    s = (s.replace("…", ".")
          .replace("–", "-")
          .replace("—", "-")
          .replace(",", "."))
    s = " ".join(s.split())
    return s.rstrip(". ")


def canon_complex(value) -> str:
    """Каноническая форма шифра комплекта (без изменения структуры)."""
    s = _text(value).upper().translate(_LAT2CYR)
    return " ".join(s.split())


def _full_cipher(complex_code, sheet_number) -> str:
    """Полный шифр листа в канонической форме (или '' без номера)."""
    sheet = canon_sheet(sheet_number)
    if not sheet:
        return ""
    complex_code = canon_complex(complex_code)
    return f"{complex_code}-{sheet}" if complex_code else sheet


def _is_zd_suffix(full_cipher: str) -> bool:
    """True, если полный шифр оканчивается на ЗД + ./- + номер."""
    return bool(full_cipher) and bool(ZD_SUFFIX_RE.search(full_cipher))


def _is_excluded_full(full_cipher: str) -> bool:
    """True, если шифр подпадает под правило И не является исключением."""
    return (_is_zd_suffix(full_cipher)
            and full_cipher != ZD_EXCEPTION)


def _row_get(row, key):
    """Достать поле из dict / sqlite3.Row, устойчиво к отсутствию."""
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


# ---------------------------------------------------------------------------
#  Чтение / запись правил
# ---------------------------------------------------------------------------
# В vitro-tracker настройка жила в SQLite-таблице `ui_exclusions`
# (приложение было однопроцессным). В ГИП-Ассистенте хранилище —
# PostgreSQL и доступ идёт через репозиторий; ядро не знает про БД,
# поэтому правило задаётся снаружи (сервисом/адаптером) через
# configure(enabled=...), а load_rules() читает текущее состояние.
# Правила НЕ влияют на вычисления, только на отбор строк (как и раньше).
_RULES_ENABLED: bool = False


def configure(enabled: bool) -> None:
    """Задать активность правила «суффикс ЗД» (внешнее хранилище)."""
    global _RULES_ENABLED
    _RULES_ENABLED = bool(enabled)


def load_rules() -> dict:
    """Текущая настройка.

    Возвращает dict:
      enabled   — включено ли правило «суффикс ЗД»;
      signature — отпечаток для ключей кэша (() / ((kind, value),)).
    """
    enabled = bool(_RULES_ENABLED)
    signature = ((KIND_SUFFIX, SUFFIX_VALUE),) if enabled else ()
    return {"enabled": enabled, "signature": signature}


def has_rules(rules: dict | None = None) -> bool:
    """True, если правило «суффикс ЗД» включено."""
    r = rules if rules is not None else load_rules()
    return bool(r.get("enabled"))


def signature() -> tuple:
    """Отпечаток настройки для ключей кэша."""
    return load_rules()["signature"]


def save_rules(enabled: bool, user: str = "") -> dict:
    """Включить/выключить правило «суффикс ЗД» и вернуть сохранённое.

    Хранение в БД — на стороне адаптера/сервиса; ядро только применяет
    значение. Данные documents/comments/plan_drawings НЕ изменяются.
    """
    configure(enabled)
    return load_rules()


# ---------------------------------------------------------------------------
#  Сопоставление
# ---------------------------------------------------------------------------
def _keep(complex_code, sheet_number, enabled: bool) -> bool:
    """Ядро сопоставления без обращения к БД.

    True — лист НЕ исключён (учитывается).
    """
    if not enabled:
        return True
    return not _is_excluded_full(_full_cipher(complex_code, sheet_number))


def is_excluded(complex_code, sheet_number) -> bool:
    """True, если лист попадает под текущее правило."""
    rules = load_rules()
    return not _keep(complex_code, sheet_number, rules["enabled"])


def keep_sheet(complex_code, sheet_number) -> bool:
    """True, если лист НЕ исключён (учитывается)."""
    rules = load_rules()
    return _keep(complex_code, sheet_number, rules["enabled"])


# ---------------------------------------------------------------------------
#  Фильтрация DataFrame / списков строк
# ---------------------------------------------------------------------------
def filter_df(df, complex_col: str = "complex",
              sheet_col: str = "sheet_number",
              name_col: str = "name"):  # noqa: ARG001 — единый контракт
    """Убрать из DataFrame строки исключённых листов.

    Колонки могут отсутствовать (например, у plan_drawings нет
    ``complex``, там ``kit_code``): проверяется только то, что есть.
    Если правило выключено — df возвращается как есть, без копии.
    ``name_col`` сохранён в сигнатуре для единого контракта с прежней
    версией, но правило названия больше не использует.
    """

    if df is None or len(df) == 0:
        return df
    rules = load_rules()
    if not rules["enabled"]:
        return df
    if not sheet_col or sheet_col not in df.columns:
        return df

    sheet = df[sheet_col].map(canon_sheet).fillna("").astype(str)
    if complex_col and complex_col in df.columns:
        cx = df[complex_col].map(canon_complex).fillna("").astype(str)
        full = cx + "-" + sheet
        # Если комплект пуст — не добавляем ведущий дефис.
        full = full.where(cx != "", sheet)
    else:
        full = sheet

    excluded = full.map(_is_excluded_full).astype(bool)
    return df[~excluded]


def filter_document_rows(rows):
    """Отфильтровать список строк documents (dict / sqlite3.Row)."""
    rows = list(rows or [])
    rules = load_rules()
    if not rules["enabled"]:
        return rows
    enabled = True
    return [
        r for r in rows
        if _keep(_row_get(r, "complex"), _row_get(r, "sheet_number"),
                 enabled)
    ]


def filter_plan_df(df):
    """Убрать из DataFrame plan_drawings исключённые листы.

    Шифр комплекта — колонка ``kit_code`` (для точного исключения
    закладной детали и любых будущих полных правил).
    """
    return filter_df(df, complex_col="kit_code", sheet_col="sheet_no",
                     name_col="title")


# ---------------------------------------------------------------------------
#  SQL-условия (для запросов мимо загрузчиков)
# ---------------------------------------------------------------------------
def sql_keep_doc(alias: str = "d") -> str:
    """SQL-условие «строка documents не исключена» (для JOIN d)."""
    if not has_rules():
        return "1=1"
    return (f"vitro_keep_doc({alias}.complex, {alias}.sheet_number, "
            f"{alias}.name) = 1")


def sql_keep_comment(comment_alias: str = "c") -> str:
    """SQL-условие «замечание относится к неисключённому листу».

    Для запросов без JOIN documents: EXISTS по первичному ключу
    documents.id — дешёвая проверка на каждую строку comments.
    """
    if not has_rules():
        return "1=1"
    return (f"EXISTS (SELECT 1 FROM documents _exd "
            f"WHERE _exd.id = {comment_alias}.doc_id "
            f"AND vitro_keep_doc(_exd.complex, _exd.sheet_number, "
            f"_exd.name) = 1)")


def sql_keep_plan(alias: str = "pd", complex_col: str = "") -> str:
    """SQL-условие «строка plan_drawings не исключена».

    complex_col — имя колонки с шифром комплекта (``kit_code``):
    позволяет проверить точное исключение закладной детали.
    """
    if not has_rules():
        return "1=1"
    if complex_col:
        return (f'vitro_keep_doc({alias}."{complex_col}", {alias}.sheet_no, '
                f"{alias}.title) = 1")
    return (f"vitro_keep_plan({alias}.sheet_no, {alias}.title) = 1")


def register_sql_functions(conn) -> None:
    """Зарегистрировать SQLite-функции фильтра на соединении.

    Вызывается из ``sqlite_db.get_conn``. Настройка читается один раз
    на соединение; функции возвращают 1 для учитываемого листа и 0 для
    исключённого.
    """
    rules = load_rules()
    enabled = bool(rules["enabled"])

    def _keep_doc(complex_code, sheet_number, name):
        return 1 if _keep(complex_code, sheet_number, enabled) else 0

    def _keep_plan(sheet_no, title):
        return 1 if _keep("", sheet_no, enabled) else 0

    try:
        conn.create_function("vitro_keep_doc", 3, _keep_doc,
                             deterministic=True)
        conn.create_function("vitro_keep_plan", 2, _keep_plan,
                             deterministic=True)
    except TypeError:  # старый Python/SQLite без deterministic
        conn.create_function("vitro_keep_doc", 3, _keep_doc)
        conn.create_function("vitro_keep_plan", 2, _keep_plan)


# ---------------------------------------------------------------------------
#  Человекочитаемое описание (UI / журнал)
# ---------------------------------------------------------------------------
def describe(rules: dict | None = None) -> str:
    """Короткое описание активного правила для подписи/баннера."""
    r = rules if rules is not None else load_rules()
    if not r.get("enabled"):
        return ""
    return ("все листы, чей полный шифр оканчивается на ЗД.номер или "
            "ЗД-номер; не исключается только закладная деталь "
            f"{ZD_EXCEPTION}")
