"""RfiService — CRUD + валидации (spec_week_4.md §6)."""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.domain.entities.decision_journal import (
    ACTION_MANUAL_ESCALATION,
    ENTITY_RFI,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.value_objects.enums import RfiState, TaskStatus, UserRole
from backend.tests.test_rfi_agent_service import FakeJournalRepository


def _make_project_repo(project_id):
    repo = AsyncMock()
    project = AsyncMock(id=project_id)
    repo.get_by_id.return_value = project
    return repo


def _make_decision_repo(decision_id, project_id):
    repo = AsyncMock()
    decision = AsyncMock(id=decision_id, project_id=project_id)
    repo.get_by_id.return_value = decision
    return repo


def _make_goal_repo(goal_id, project_id):
    repo = AsyncMock()
    goal = AsyncMock(id=goal_id, project_id=project_id)
    repo.get_by_id.return_value = goal
    return repo


def _make_task_repo():
    repo = AsyncMock()
    repo.save.side_effect = lambda t: t
    return repo


def _make_rfi_repo():
    repo = AsyncMock()
    repo.list_rfis_by_project.return_value = []
    return repo


@pytest.mark.asyncio
async def test_create_rfi_with_decision():
    """Создание RFI с причиной — решение."""
    project_id = uuid4()
    decision_id = uuid4()
    task_repo = _make_task_repo()
    project_repo = _make_project_repo(project_id)
    decision_repo = _make_decision_repo(decision_id, project_id)
    rfi_repo = _make_rfi_repo()

    service = RfiService(
        task_repo=task_repo,
        project_repo=project_repo,
        decision_repo=decision_repo,
        goal_repo=AsyncMock(),
        rfi_repo=rfi_repo,
    )

    result = await service.create(
        project_id=project_id,
        title="Запросить ИД",
        rfi_cause_decision_id=decision_id,
        rfi_due_date=date(2026, 12, 31),
    )

    assert result.is_rfi is True
    assert result.rfi_cause_decision_id == decision_id
    assert result.rfi_state == RfiState.OPEN
    assert result.status == TaskStatus.NOT_STARTED
    task_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_create_rfi_with_goal():
    """Создание RFI с причиной — цель."""
    project_id = uuid4()
    goal_id = uuid4()
    task_repo = _make_task_repo()
    project_repo = _make_project_repo(project_id)
    goal_repo = _make_goal_repo(goal_id, project_id)
    rfi_repo = _make_rfi_repo()

    service = RfiService(
        task_repo=task_repo,
        project_repo=project_repo,
        decision_repo=AsyncMock(),
        goal_repo=goal_repo,
        rfi_repo=rfi_repo,
    )

    result = await service.create(
        project_id=project_id,
        title="Запросить данные",
        rfi_cause_goal_id=goal_id,
    )

    assert result.is_rfi is True
    assert result.rfi_cause_goal_id == goal_id
    task_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_create_rfi_no_reason():
    """Без причины — ValueError."""
    service = RfiService(
        task_repo=AsyncMock(),
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="XOR"):
        await service.create(
            project_id=uuid4(),
            title="Без причины",
        )


@pytest.mark.asyncio
async def test_create_rfi_both_reasons():
    """Две причины — ValueError."""
    service = RfiService(
        task_repo=AsyncMock(),
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="XOR"):
        await service.create(
            project_id=uuid4(),
            title="Две причины",
            rfi_cause_decision_id=uuid4(),
            rfi_cause_goal_id=uuid4(),
        )


@pytest.mark.asyncio
async def test_create_rfi_wrong_project():
    """Причина из другого проекта — ValueError."""
    project_id = uuid4()
    other_id = uuid4()
    service = RfiService(
        task_repo=AsyncMock(),
        project_repo=_make_project_repo(project_id),
        decision_repo=_make_decision_repo(other_id, other_id),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=project_id,
            title="Не тот проект",
            rfi_cause_decision_id=other_id,
        )


@pytest.mark.asyncio
async def test_get_rfi_not_found():
    """Не-RFI Task → None."""
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = AsyncMock(is_rfi=False)
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    result = await service.get(uuid4())
    assert result is None


@pytest.mark.asyncio
async def test_escalate():
    """Эскалация RFI."""
    rfi = AsyncMock(is_rfi=True)
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = rfi
    task_repo.save.side_effect = lambda t: t
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    result = await service.escalate(uuid4())
    assert result.rfi_state == RfiState.ESCALATED


@pytest.mark.asyncio
async def test_list_by_project():
    """Список RFI проекта через rfi_repo."""
    project_id = uuid4()
    rfi = AsyncMock(is_rfi=True)
    rfi_repo = _make_rfi_repo()
    rfi_repo.list_rfis_by_project.return_value = [rfi]

    service = RfiService(
        task_repo=AsyncMock(),
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=rfi_repo,
    )
    result = await service.list_by_project(project_id)

    assert result == [rfi]
    rfi_repo.list_rfis_by_project.assert_called_once_with(project_id)


@pytest.mark.asyncio
async def test_update_rfi():
    """Обновление RFI."""
    rfi = AsyncMock(
        is_rfi=True,
        project_id=uuid4(),
        rfi_cause_decision_id=uuid4(),
        rfi_cause_goal_id=None,
    )
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = rfi
    task_repo.save.side_effect = lambda t: t
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    result = await service.update(rfi.id, title="Новый заголовок")
    assert result.title == "Новый заголовок"
    task_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_update_rfi_wrong_xor():
    """Обновление: одна причина → обе причины → ValueError."""
    project_id = uuid4()
    rfi = AsyncMock(
        is_rfi=True,
        project_id=project_id,
        rfi_cause_decision_id=uuid4(),
        rfi_cause_goal_id=None,
    )
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = rfi
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="XOR"):
        await service.update(
            rfi.id,
            rfi_cause_decision_id=uuid4(),
            rfi_cause_goal_id=uuid4(),
        )


@pytest.mark.asyncio
async def test_delete_rfi():
    """Удаление RFI."""
    rfi = AsyncMock(is_rfi=True)
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = rfi
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    await service.delete(rfi.id)
    task_repo.delete.assert_called_once_with(rfi.id)


@pytest.mark.asyncio
async def test_update_rfi_wrong_project():
    """Обновление: причина из другого проекта → ValueError."""
    project_id = uuid4()
    other_id = uuid4()
    rfi = AsyncMock(
        is_rfi=True,
        project_id=project_id,
        rfi_cause_decision_id=None,
        rfi_cause_goal_id=None,
    )
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = rfi
    decision_repo = _make_decision_repo(other_id, other_id)
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=decision_repo,
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.update(
            rfi.id,
            rfi_cause_decision_id=other_id,
        )


@pytest.mark.asyncio
async def test_delete_non_rfi_raises():
    """Удаление не-RFI Task → ValueError."""
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = AsyncMock(is_rfi=False)
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
    )
    with pytest.raises(ValueError, match="не найден"):
        await service.delete(uuid4())


# ---------- MINOR-1: ручная эскалация (ГИП/ADMIN + журнал) ----------


class _FakeAgentLogRepo:
    """In-memory AgentLog: только save (его зовёт ручная эскалация)."""

    def __init__(self) -> None:
        self.saved: list = []

    async def save(self, entry):
        self.saved.append(entry)
        return entry


def _manual_escalate_service():
    project_id = uuid4()
    task = Task(
        id=uuid4(),
        project_id=project_id,
        title="Просроченный RFI",
        is_rfi=True,
        rfi_state=RfiState.OPEN,
    )
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = task
    task_repo.save.side_effect = lambda t: t
    journal = FakeJournalRepository()
    log_repo = _FakeAgentLogRepo()
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
        journal_repo=journal,
        log_repo=log_repo,
    )
    return service, task, task_repo, journal, log_repo


@pytest.mark.asyncio
async def test_escalate_manual_gip_sets_state_and_writes_journal():
    """ГИП: ручная эскалация применяется и пишется в decision_journal + AgentLog."""
    service, task, task_repo, journal, log_repo = _manual_escalate_service()
    actor = User(name="ГИП", role=UserRole.GIP)

    result = await service.escalate_manual(
        task.id, actor=actor, reason="  Просрочка по КР  "
    )

    assert result.rfi_state == RfiState.ESCALATED
    task_repo.save.assert_awaited_once()
    assert len(journal.entries) == 1
    entry = journal.entries[0]
    assert entry.action == ACTION_MANUAL_ESCALATION == "manual_escalation"
    assert entry.entity_type == ENTITY_RFI
    assert entry.entity_id == task.id
    assert entry.project_id == task.project_id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == UserRole.GIP.value
    assert entry.reason == "Просрочка по КР"
    assert entry.from_status == "open"
    assert entry.to_status == "escalated"
    assert entry.created_at is not None
    assert entry.details == {
        "manual": True,
        "result": "success",
        "reason": "Просрочка по КР",
    }
    assert entry.proposal_id is None
    assert len(log_repo.saved) == 1
    log_entry = log_repo.saved[0]
    assert log_entry.action == "manual_escalation"
    assert log_entry.actor_user_id == actor.id
    assert log_entry.project_id == task.project_id
    assert log_entry.entity_type == "rfi"
    assert log_entry.entity_id == task.id
    assert log_entry.result == "success"
    assert log_entry.evidence == {
        "manual": True,
        "previous_state": "open",
        "new_state": "escalated",
        "reason": "Просрочка по КР",
        "result": "success",
    }


@pytest.mark.asyncio
async def test_escalate_manual_admin_without_reason_records_manual():
    """ADMIN без причины: основание «manual», актор — администратор."""
    service, task, _task_repo, journal, log_repo = _manual_escalate_service()
    actor = User(name="Админ", role=UserRole.ADMIN, is_admin=False)

    await service.escalate_manual(task.id, actor=actor, reason="   ")

    assert task.rfi_state == RfiState.ESCALATED
    assert journal.entries[0].reason == "manual"
    assert journal.entries[0].actor_role == UserRole.ADMIN.value
    assert journal.entries[0].actor_user_id == actor.id
    assert log_repo.saved[0].evidence["reason"] == "manual"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role", [UserRole.GROUP_LEAD, UserRole.ORG_HEAD, UserRole.OBSERVER]
)
async def test_escalate_manual_non_decider_denied_without_audit(role):
    """GROUP_LEAD/ORG_HEAD/OBSERVER: PermissionError, RFI не меняется, журнала нет."""
    service, task, task_repo, journal, log_repo = _manual_escalate_service()
    actor = User(name="Не ГИП", role=role)

    with pytest.raises(PermissionError):
        await service.escalate_manual(task.id, actor=actor, reason="хочу")

    assert task.rfi_state == RfiState.OPEN
    task_repo.save.assert_not_awaited()
    assert journal.entries == []
    assert log_repo.saved == []


@pytest.mark.asyncio
async def test_escalate_manual_unknown_rfi_value_error_without_audit():
    """Неизвестный RFI → ValueError (400 на границе API), журнал не пишется."""
    service, _task, _task_repo, journal, log_repo = _manual_escalate_service()
    service._task_repo.get_by_id.return_value = None
    actor = User(name="ГИП", role=UserRole.GIP)

    with pytest.raises(ValueError, match="не найден"):
        await service.escalate_manual(uuid4(), actor=actor)

    assert journal.entries == []
    assert log_repo.saved == []
