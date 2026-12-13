"""DTO плана-графика («Ось времени»).

Форма ответа плоская: строка = задача, даты начала/окончания, статус и признак
просрочки. Тяжёлых вложенных структур нет — страница рисует шкалу сама.
"""

import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import TaskStatus


class TimelineRowRead(BaseModel):
    """Строка плана-графика (одна задача).

    Args:
        task_id: Идентификатор задачи.
        title: Заголовок задачи.
        status: Статус; `None` — статус строки не распознан (терпимое чтение).
        status_raw: Фактический код нераспознанного статуса.
        start_date: Начало полосы (дата создания задачи).
        end_date: Срок; `None` — задача без срока.
        is_overdue: Срок истёк, задача не закрыта — в UI красным.
        overdue_days: Дней просрочки (0 — не просрочено).
        on_critical_path: На критическом пути (в UI жирным); `False`, пока в
            модели нет зависимостей между задачами.
        section_code: Раздел-источник задания.
        to_section_code: Раздел-получатель задания.
    """

    model_config = ConfigDict(from_attributes=True)

    task_id: uuid.UUID
    title: str
    status: TaskStatus | None
    status_raw: str | None
    start_date: date
    end_date: date | None
    is_overdue: bool
    overdue_days: int
    on_critical_path: bool
    section_code: str | None
    to_section_code: str | None


class CriticalPathRead(BaseModel):
    """Состояние критического пути.

    `available=False` + `reason` — честный ответ «считать нечем»; UI обязан
    показать причину, а не рисовать произвольную подсветку.
    """

    available: bool
    reason: str | None = None
    task_ids: list[uuid.UUID] = Field(default_factory=list)


class TimelineRead(BaseModel):
    """План-график проекта.

    Args:
        project_id: Проект выборки.
        range_start: Начало шкалы по данным (`None` — задач в выборке нет).
        range_end: Конец шкалы по данным (`None` — задач в выборке нет).
        rows: Строки графика.
        critical_path: Состояние критического пути.
        truncated: В окне строк больше, чем помещается в `limit`: показана
            только часть, и страница это подписывает.
    """

    project_id: uuid.UUID
    range_start: date | None
    range_end: date | None
    rows: list[TimelineRowRead]
    critical_path: CriticalPathRead
    truncated: bool = False
