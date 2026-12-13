"""Батч-загрузка premise_ids в TaskRepository (без N+1).

Интеграционные тесты (реальная БД, savepoint-изоляция):
`get_by_project` / `get_overdue` собирают premise_ids одним запросом
и не теряют их у RFI-рядов.
"""

from datetime import date, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.document import DocumentModel
from backend.src.adapters.db.models.document_type import DocumentTypeModel
from backend.src.adapters.db.models.goal import GoalModel
from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.value_objects.document import (
    DocumentKind,
    LifecycleStatus,
)
from backend.src.domain.value_objects.enums import PremiseCategory, RfiState


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed(session, *, deadline: date | None = None):
    """Проект с 2 RFI (у каждого Document + Premise) и 1 обычной задачей.

    У каждого RFI своя причина-цель: частичный уникальный индекс
    `uq_tasks_rfi_open_cause_goal` (миграция `e4b7c1a9d2f6`) допускает
    только один **открытый** RFI на цель. Предмет проверки — батч-загрузка
    `premise_ids` по строкам RFI, а не общая причина, поэтому причина
    разводится по строкам без ослабления утверждений.

    Returns:
        (project_id, rfi1_id, rfi2_id, normal_id, premise_ids_by_rfi)
    """
    project_id = uuid4()
    document_type_id = uuid4()

    session.add(
        Project(
            id=project_id,
            name="Test Project",
            code=f"TEST-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    session.add(
        DocumentTypeModel(
            id=document_type_id,
            code=f"TEST-DT-{uuid4().hex[:8]}",
            name="Test Document Type",
        )
    )
    await session.flush()

    premise_ids_by_rfi: dict = {}
    rfi_ids = []
    for index in (1, 2):
        goal_id = uuid4()
        session.add(
            GoalModel(
                id=goal_id,
                project_id=project_id,
                formulation=f"Test goal {index}",
            )
        )
        await session.flush()

        rfi_id = uuid4()
        session.add(
            TaskModel(
                id=rfi_id,
                project_id=project_id,
                title=f"RFI {index}",
                is_rfi=True,
                rfi_cause_goal_id=goal_id,
                rfi_state=RfiState.OPEN,
                status="NOT_STARTED",
                sort_order=index,
                source="manual",
                deadline=deadline,
            )
        )
        await session.flush()

        doc_id = uuid4()
        session.add(
            DocumentModel(
                id=doc_id,
                guid=uuid4(),
                project_id=project_id,
                document_type_id=document_type_id,
                document_name=f"Ответ на RFI {index}",
                cipher="TEST-001",
                document_kind=DocumentKind.PD.value,
                lifecycle_status=LifecycleStatus.DRAFT.value,
                rfi_id=rfi_id,
            )
        )
        await session.flush()

        premise_ids = []
        for prem_index in (1, 2):
            premise_id = uuid4()
            premise_ids.append(premise_id)
            session.add(
                PremiseModel(
                    id=premise_id,
                    project_id=project_id,
                    category=PremiseCategory.SOURCE_DATA,
                    name=f"ИД RFI {index}.{prem_index}",
                    source_document_id=doc_id,
                )
            )
        await session.flush()

        premise_ids_by_rfi[rfi_id] = set(premise_ids)
        rfi_ids.append(rfi_id)

    normal_id = uuid4()
    session.add(
        TaskModel(
            id=normal_id,
            project_id=project_id,
            title="Обычная задача",
            is_rfi=False,
            status="NOT_STARTED",
            sort_order=10,
            source="manual",
            deadline=deadline,
        )
    )
    await session.flush()

    return (
        project_id,
        rfi_ids[0],
        rfi_ids[1],
        normal_id,
        premise_ids_by_rfi,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_get_by_project_batch_premise_ids(session):
    """get_by_project: premise_ids у всех RFI, у обычной задачи — пусто."""
    (
        project_id,
        rfi1_id,
        rfi2_id,
        normal_id,
        expected,
    ) = await _seed(session)

    repo = SqlAlchemyTaskRepository(session)
    tasks = await repo.get_by_project(project_id)

    by_id = {t.id: t for t in tasks}
    assert set(by_id) == {rfi1_id, rfi2_id, normal_id}
    assert set(by_id[rfi1_id].premise_ids) == expected[rfi1_id]
    assert set(by_id[rfi2_id].premise_ids) == expected[rfi2_id]
    assert by_id[normal_id].premise_ids == []


@pytest.mark.asyncio(loop_scope="function")
async def test_get_overdue_batch_premise_ids(session):
    """get_overdue: просроченные RFI приходят с premise_ids (батч)."""
    (
        project_id,
        rfi1_id,
        rfi2_id,
        normal_id,
        expected,
    ) = await _seed(session, deadline=date.today() - timedelta(days=3))

    repo = SqlAlchemyTaskRepository(session)
    tasks = await repo.get_overdue(as_of=date.today())

    overdue = {t.id: t for t in tasks if t.project_id == project_id}
    assert set(overdue) == {rfi1_id, rfi2_id, normal_id}
    assert set(overdue[rfi1_id].premise_ids) == expected[rfi1_id]
    assert set(overdue[rfi2_id].premise_ids) == expected[rfi2_id]
    assert overdue[normal_id].premise_ids == []
