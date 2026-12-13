"""Окно дат плана-графика: одна база отсчёта дней.

`created_at` в БД объявлен как `timestamptz` и приходит из asyncpg в UTC.
Если брать `.date()` от UTC-момента, задача, созданная в 01:00 по Москве,
получает **предыдущий** календарный день: левый край полосы и граница окна
`date_from` съезжают на день относительно того, что видит человек.

Поэтому день считается по одной явной зоне (`TIMELINE_TZ`), и «сегодня» для
признака просрочки — по ней же. Константа живёт здесь, чтобы SQL-фильтр окна
в репозитории (`func.timezone(TIMELINE_TZ_NAME, created_at)`) и `start_date`
в домене давали **один и тот же** день: две разные базы отсчёта — это ровно
тот дефект, который закрывает MINOR-4.

Модуль чистый: только стандартная библиотека.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

#: Зона, в которой считаются дни плана-графика (и «сегодня» для просрочки).
TIMELINE_TZ_NAME = "Europe/Moscow"

#: Та же зона объектом — для приведения моментов времени в домене.
TIMELINE_TZ = ZoneInfo(TIMELINE_TZ_NAME)


def local_day(moment: datetime) -> date:
    """Календарный день момента в зоне плана-графика.

    Naive-момент трактуется как локальное время процесса (как
    `datetime.astimezone()`), tz-aware — приводится к `TIMELINE_TZ`.
    """
    return moment.astimezone(TIMELINE_TZ).date()


def timeline_today(moment: datetime | None = None) -> date:
    """Сегодняшний день в зоне плана-графика (опорная дата просрочки)."""
    if moment is None:
        return datetime.now(TIMELINE_TZ).date()
    return local_day(moment)
