"""Терпимое чтение статусов: все потребители (решение владельца M-3).

Политика единая для трёх сущностей (`tasks.status`, `cross_tasks.status`,
`import_logs.status`) и совпадает с уже принятой для `projects.stage`
(аудит Г12, S-1): неизвестное значение → `status=None` + фактический код в
`status_raw`, в ответах не падать; на записи строки с нераспознанным статусом
— внятный отказ (проверяется в `test_enum_mismatch.py`).

Защитный тест на каждом потребителе статуса:

1. список задач и карточка (DTO `TaskRead`, `status` + `status_raw`);
2. сводка матрицы (`MatrixService._aggregate_status`, `_is_overdue`);
3. расчёт просрочки в задачах пары (`GET /api/cross-tasks/{id}/tasks`);
4. отчётная строка ячейки (`description`: «Задач: N, просрочено: M, готово: K»);
5. фильтр списка задач: строка с нераспознанным статусом видна в общем
   списке и не видна при фильтре по конкретному статусу (живая БД,
   транзакция откатывается — данные теста в базу не попадают).
"""

from datetime import date, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.api.routes.tasks import list_cross_task_tasks
from backend.src.adapters.db.repositories.cross_task_repo import (
    SqlAlchemyCrossTaskRepository,
)
from backend.src.adapters.db.repositories.import_log_repo import (
    SqlAlchemyImportLogRepository,
)
from backend.src.adapters.db.repositories.task_mapping import (
    to_domain as task_to_domain,
)
from backend.src.application.dto.task import TaskRead
from backend.src.domain.entities.cross_task import CrossTask
from backend.src.domain.entities.task import Task
from backend.src.domain.services.matrix_service import MatrixService
from backend.src.domain.value_objects.enums import CrossTaskStatus, TaskStatus

# --------------------------------------------------- 1. DTO списка и карточки


def test_task_read_dto_keeps_unknown_status_visible() -> None:
    """DTO задачи: `status=null` + `status_raw`, ответ не падает."""
    task = Task(
        project_id=uuid4(),
        title="Задача",
        status=None,
        status_raw="BLOCKED",
        created_at=date.today(),
        updated_at=date.today(),
    )

    dto = TaskRead.model_validate(task, from_attributes=True)

    assert dto.status is None
    assert dto.status_raw == "BLOCKED"
    assert dto.model_dump()["status"] is None


def test_healthy_task_read_dto_has_no_raw_code() -> None:
    """Здоровая строка: `status` заполнен, `status_raw` — `null`."""
    task = Task(
        project_id=uuid4(),
        title="Задача",
        status=TaskStatus.IN_PROGRESS,
        created_at=date.today(),
        updated_at=date.today(),
    )

    dto = TaskRead.model_validate(task, from_attributes=True)

    assert dto.status is TaskStatus.IN_PROGRESS
    assert dto.status_raw is None


# ------------------------------------------------------- 2. Сводка матрицы


@pytest.fixture
def matrix_repos():
    """Репозитории матрицы (моки)."""
    from unittest.mock import AsyncMock

    return AsyncMock(), AsyncMock()


async def test_matrix_summary_tolerates_unknown_task_status(matrix_repos) -> None:
    """Сводка матрицы строится, если у задачи статус не распознан."""
    cross_task_repo, task_repo = matrix_repos
    project_id = uuid4()
    task_repo.get_by_project.return_value = [
        Task(
            project_id=project_id,
            title="T1",
            section_code="АР",
            to_section_code="ОВ",
            status=TaskStatus.IN_PROGRESS,
        ),
        Task(
            project_id=project_id,
            title="T2",
            section_code="АР",
            to_section_code="ОВ",
            status=None,
            status_raw="BLOCKED",
        ),
    ]
    cross_task_repo.find.return_value = None

    service = MatrixService(cross_task_repo, task_repo)
    created = await service.generate_matrix(project_id)

    assert created == 1
    saved = cross_task_repo.save.await_args.args[0]
    # Нераспознанная задача считается незавершённой, но в работу не записана:
    # ячейку определяет здоровая задача пары.
    assert saved.status is CrossTaskStatus.IN_PROGRESS


async def test_matrix_summary_marks_overdue_unknown_status(matrix_repos) -> None:
    """Нераспознанный статус с истёкшим сроком даёт ячейку OVERDUE."""
    cross_task_repo, task_repo = matrix_repos
    project_id = uuid4()
    task_repo.get_by_project.return_value = [
        Task(
            project_id=project_id,
            title="T1",
            section_code="АР",
            to_section_code="ОВ",
            status=None,
            status_raw="BLOCKED",
            deadline=date.today() - timedelta(days=3),
        ),
    ]
    cross_task_repo.find.return_value = None

    service = MatrixService(cross_task_repo, task_repo)
    await service.generate_matrix(project_id)

    saved = cross_task_repo.save.await_args.args[0]
    assert saved.status is CrossTaskStatus.OVERDUE


# --------------------------------------------- 3. Расчёт просрочки в ячейке


async def test_cross_task_tasks_overdue_tolerates_unknown_status() -> None:
    """Просрочка задачи пары считается при нераспознанном статусе."""
    from unittest.mock import AsyncMock

    project_id = uuid4()
    cross_task = CrossTask(
        project_id=project_id, from_section_code="АР", to_section_code="ОВ"
    )
    cross_task_repo = AsyncMock()
    cross_task_repo.get_by_id.return_value = cross_task
    task_repo = AsyncMock()
    task_repo.get_by_pair.return_value = [
        Task(
            id=uuid4(),
            project_id=project_id,
            title="T1",
            status=None,
            status_raw="BLOCKED",
            deadline=date.today() - timedelta(days=2),
            created_at=date.today(),
            updated_at=date.today(),
        )
    ]

    dtos = await list_cross_task_tasks(
        cross_task.id, cross_task_repo, task_repo
    )

    assert len(dtos) == 1
    assert dtos[0].status is None
    assert dtos[0].status_raw == "BLOCKED"
    assert dtos[0].overdue_days == 2


# ------------------------------------------- 4. Отчётная строка описания


async def test_matrix_description_reports_unknown_status_as_unfinished(
    matrix_repos,
) -> None:
    """Отчёт ячейки: нераспознанный статус — «не готово», просрочка учтена."""
    cross_task_repo, task_repo = matrix_repos
    project_id = uuid4()
    task_repo.get_by_project.return_value = [
        Task(
            project_id=project_id,
            title="T1",
            section_code="АР",
            to_section_code="ОВ",
            status=TaskStatus.DONE,
        ),
        Task(
            project_id=project_id,
            title="T2",
            section_code="АР",
            to_section_code="ОВ",
            status=None,
            status_raw="BLOCKED",
            deadline=date.today() - timedelta(days=1),
        ),
    ]
    cross_task_repo.find.return_value = None

    service = MatrixService(cross_task_repo, task_repo)
    await service.generate_matrix(project_id)

    saved = cross_task_repo.save.await_args.args[0]
    assert saved.description == "Задач: 2, просрочено: 1, готово: 1"


# ------------------------------- 5. Фильтр списка задач (живая БД, rollback)


class TestTaskListFilterWithUnknownStatus:
    """Общий список показывает дефектную строку, фильтр — нет."""

    @pytest.fixture
    async def db_session(self):
        """Сессия с rollback-изоляцией: в БД ничего не остаётся."""
        from backend.src.adapters.db.session import AsyncSessionLocal

        async with AsyncSessionLocal() as session:
            try:
                yield session
            finally:
                await session.rollback()

    async def test_filter_hides_unknown_status_row(self, db_session) -> None:
        """`status=None` виден в общем списке и скрыт фильтром по статусу."""
        from sqlalchemy import text

        from backend.src.adapters.db.repositories.project_repo import (
            SqlAlchemyProjectRepository,
        )
        from backend.src.adapters.db.repositories.task_repo import (
            SqlAlchemyTaskRepository,
        )
        from backend.src.domain.entities.project import Project

        project = await SqlAlchemyProjectRepository(db_session).save(
            Project(name="Проект фильтра", code=f"FILTER-{uuid4().hex[:8]}")
        )
        repo = SqlAlchemyTaskRepository(db_session)

        await repo.save(
            Task(
                project_id=project.id,
                title="В работе",
                status=TaskStatus.IN_PROGRESS,
            )
        )
        # Дефектная строка: статус нормализован миграцией в NULL. Вставка
        # идёт мимо ORM-модели: у `TaskModel.status` есть python-default,
        # который подставил бы NOT_STARTED вместо NULL.
        await db_session.execute(
            text(
                "INSERT INTO tasks "
                "(id, project_id, title, status, sort_order, source) "
                "VALUES (:id, :project_id, :title, NULL, 0, 'manual')"
            ),
            {
                "id": uuid4(),
                "project_id": project.id,
                "title": "Без статуса",
            },
        )

        common = await repo.get_by_project(project.id)
        filtered = await repo.get_by_project(
            project.id, status=TaskStatus.IN_PROGRESS
        )

        assert len(common) == 2
        statuses = {t.status for t in common}
        assert None in statuses
        assert statuses - {None} == {TaskStatus.IN_PROGRESS}
        assert [t.status for t in filtered] == [TaskStatus.IN_PROGRESS]


# --------------------------- чтение трёх сущностей на уровне репозиториев


def test_all_three_entities_share_tolerant_mapping() -> None:
    """Один разбор на все три сущности: пара `(None, сырой код)`."""
    from backend.src.adapters.db.models.cross_task import (
        CrossTask as CrossTaskModel,
    )
    from backend.src.adapters.db.models.import_log import (
        ImportLog as ImportLogModel,
    )
    from backend.src.adapters.db.models.task import Task as TaskModel

    task = task_to_domain(
        TaskModel(id=uuid4(), project_id=uuid4(), title="T", status="X1")
    )
    cross = SqlAlchemyCrossTaskRepository._to_domain(
        CrossTaskModel(
            id=uuid4(),
            project_id=uuid4(),
            from_section_code="АР",
            to_section_code="ОВ",
            status="X2",
        )
    )
    log = SqlAlchemyImportLogRepository._to_domain(
        ImportLogModel(
            id=uuid4(), project_id=uuid4(), rows_imported=0, rows_failed=0,
            status="X3",
        )
    )

    assert (task.status, task.status_raw) == (None, "X1")
    assert (cross.status, cross.status_raw) == (None, "X2")
    assert (log.status, log.status_raw) == (None, "X3")
