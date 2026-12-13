"""RfiProposalService — 3 правила (spec_week_4.md §6) + дедупликация.

Правило «goal_без_данных» («когда данных нет», Веха 1) читает сохранённый
вердикт валидатора `Goal.verification_status`; второго валидатора нет.
"""

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.application.dto.rfi import RfiProposal
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.task import Task
from backend.src.domain.services.rfi_proposal_service import (
    ACTIVE_GOAL_STATES,
    DECISION_AGE_DAYS,
    RFI_DUE_DATE_DELTA_DAYS,
    RfiProposalService,
    goal_rfi_blocked_reason,
)
from backend.src.domain.value_objects.enums import (
    GoalState,
    VerificationStatus,
)


def _service(decision_repo=None, rfi_repo=None, goal_repo=None) -> RfiProposalService:
    """Собрать сервис; незаданные списки в репозиториях — пустые."""
    decision_repo = decision_repo or AsyncMock()
    rfi_repo = rfi_repo or AsyncMock()
    goal_repo = goal_repo or AsyncMock()
    if not isinstance(rfi_repo.list_rfis_by_project.return_value, list):
        rfi_repo.list_rfis_by_project.return_value = []
    if not isinstance(goal_repo.list_by_project.return_value, list):
        goal_repo.list_by_project.return_value = []
    return RfiProposalService(
        decision_repo=decision_repo,
        rfi_repo=rfi_repo,
        goal_repo=goal_repo,
    )


def _goal(
    project_id,
    *,
    goal_id=None,
    verification_status=VerificationStatus.NO_DATA,
    state=GoalState.PLAN,
    formulation="Разработать раздел ВК",
) -> Goal:
    """Цель с заданным вердиктом валидатора."""
    return Goal(
        project_id=project_id,
        formulation=formulation,
        state=state,
        verification_status=verification_status,
        id=goal_id or uuid4(),
    )


def _old_decision(project_id, decision_id=None, **kwargs) -> Decision:
    """Decision старше DECISION_AGE_DAYS без Premise."""
    created = date.today() - timedelta(days=DECISION_AGE_DAYS + 1)
    decision = Decision(
        project_id=project_id,
        formulation=kwargs.pop("formulation", "Передать расчёт ВК"),
        state=kwargs.pop("state", "plan"),
        premise_ids=kwargs.pop("premise_ids", []),
        created_at=datetime(created.year, created.month, created.day),
    )
    decision.id = decision_id or uuid4()
    return decision


def _rfi(
    project_id,
    *,
    rfi_state="open",
    rfi_due_date=None,
    rfi_cause_decision_id=None,
    title="RFI",
) -> Task:
    """RFI-Task с заданными состоянием и причиной."""
    rfi = Task(
        project_id=project_id,
        title=title,
        is_rfi=True,
        rfi_due_date=rfi_due_date,
        rfi_state=rfi_state,
        rfi_cause_decision_id=rfi_cause_decision_id,
    )
    return rfi


@pytest.mark.asyncio
async def test_decision_without_ids_old_no_premises():
    """Decision без Premise > 5д → предлагает create."""
    project_id = uuid4()
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [_old_decision(project_id)]
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    create_proposals = [p for p in proposals if isinstance(p, RfiProposal) and p.action == "create"]
    assert len(create_proposals) == 1
    assert create_proposals[0].rule == "decision_без_ид"

    rfi_repo.list_overdue.assert_called_once_with(
        date.today(), project_id
    )


@pytest.mark.asyncio
async def test_decision_without_ids_has_premises():
    """Decision с Premise → не предлагает."""
    project_id = uuid4()
    decision = Decision(
        project_id=project_id,
        formulation="Передать расчёт",
        state="plan",
        premise_ids=[uuid4()],
    )
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [decision]
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    create_proposals = [p for p in proposals if isinstance(p, RfiProposal) and p.action == "create"]
    assert len(create_proposals) == 0


@pytest.mark.asyncio
async def test_decision_without_ids_too_young():
    """Decision моложе 5д → не предлагает."""
    project_id = uuid4()
    decision = Decision(
        project_id=project_id,
        formulation="Новое решение",
        state="plan",
        premise_ids=[],
        created_at=datetime.now(),
    )
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [decision]
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    create_proposals = [p for p in proposals if isinstance(p, RfiProposal) and p.action == "create"]
    assert len(create_proposals) == 0


@pytest.mark.asyncio
async def test_rfi_overdue():
    """Просроченный RFI → предлагает escalate."""
    project_id = uuid4()
    rfi = _rfi(
        project_id, rfi_state="open", rfi_due_date=date.today() - timedelta(days=3)
    )
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = [rfi]
    rfi_repo.list_rfis_by_project.return_value = [rfi]
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    escalate_proposals = [p for p in proposals if isinstance(p, RfiProposal) and p.action == "escalate"]
    assert len(escalate_proposals) == 1
    assert escalate_proposals[0].rule == "rfi_просрочен"


@pytest.mark.asyncio
async def test_rfi_closed_not_overdue():
    """Закрытый RFI в списке overdue → сервис фильтрует."""
    project_id = uuid4()
    closed_rfi = _rfi(
        project_id,
        title="Закрытый RFI",
        rfi_state="closed",
        rfi_due_date=date.today() - timedelta(days=3),
    )
    # Репозиторий возвращает closed RFI (фильтр репо не отфильтровал)
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = [closed_rfi]
    rfi_repo.list_rfis_by_project.return_value = [closed_rfi]
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    # Правило 2 должно отфильтровать closed RFI
    assert len(proposals) == 0


@pytest.mark.asyncio
async def test_rfi_not_overdue():
    """Непросроченный RFI → не предлагает."""
    project_id = uuid4()
    future_rfi = _rfi(
        project_id,
        title="Актуальный RFI",
        rfi_state="open",
        rfi_due_date=date.today() + timedelta(days=5),
    )
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = [future_rfi]
    rfi_repo.list_rfis_by_project.return_value = [future_rfi]
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)
    # future_rfi в списке overdue → guard _rule_rfi_overdue отфильтрует
    assert len(proposals) == 0


@pytest.mark.asyncio
async def test_cross_project_rfi_not_in_proposals():
    """RFI из другого проекта → не попадает в propose_rfis."""
    project_id = uuid4()
    rfi_repo = AsyncMock()
    # Репозиторий с project_id фильтром вернёт пустой список
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = []
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)

    # list_overdue должен был вызван с project_id
    rfi_repo.list_overdue.assert_called_once_with(
        date.today(), project_id
    )
    assert len(proposals) == 0


# ---------- Дедупликация ----------


@pytest.mark.asyncio
async def test_create_suppressed_when_open_rfi_for_decision_exists():
    """Дедупликация: по причине уже есть открытый RFI → create не предлагается."""
    project_id = uuid4()
    decision_id = uuid4()
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [
        _old_decision(project_id, decision_id)
    ]
    existing = _rfi(project_id, rfi_cause_decision_id=decision_id)
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = [existing]

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []
    rfi_repo.list_rfis_by_project.assert_awaited_once_with(project_id)


@pytest.mark.asyncio
async def test_create_proposed_again_when_rfi_closed():
    """Дедупликация: RFI по причине закрыт → предложение снова возвращается."""
    project_id = uuid4()
    decision_id = uuid4()
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [
        _old_decision(project_id, decision_id)
    ]
    closed = _rfi(
        project_id, rfi_state="closed", rfi_cause_decision_id=decision_id
    )
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = [closed]

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)

    assert len(proposals) == 1
    assert proposals[0].reason_decision_id == decision_id


@pytest.mark.asyncio
async def test_escalate_suppressed_when_rfi_already_escalated():
    """Дедупликация: RFI уже эскалирован → escalate повторно не предлагается."""
    project_id = uuid4()
    rfi = _rfi(
        project_id,
        rfi_state="escalated",
        rfi_due_date=date.today() - timedelta(days=3),
    )
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = [rfi]
    rfi_repo.list_rfis_by_project.return_value = [rfi]
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_dedup_ignores_closed_cause_for_other_decision():
    """Дедупликация: закрытый RFI другой причины не подавляет предложение."""
    project_id = uuid4()
    decision_id = uuid4()
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = [
        _old_decision(project_id, decision_id)
    ]
    other_closed = _rfi(
        project_id,
        rfi_state="closed",
        rfi_cause_decision_id=uuid4(),
    )
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = [other_closed]

    service = _service(decision_repo, rfi_repo)
    proposals = await service.propose_rfis(project_id)

    assert len(proposals) == 1
    assert proposals[0].reason_decision_id == decision_id


# ---------- Правило 3: «когда данных нет» (Веха 1) ----------


def _repos(goals=(), rfis=()):
    """Пустые решения + заданные цели и RFI."""
    decision_repo = AsyncMock()
    decision_repo.list_by_project.return_value = []
    rfi_repo = AsyncMock()
    rfi_repo.list_overdue.return_value = []
    rfi_repo.list_rfis_by_project.return_value = list(rfis)
    goal_repo = AsyncMock()
    goal_repo.list_by_project.return_value = list(goals)
    return decision_repo, rfi_repo, goal_repo


@pytest.mark.asyncio
async def test_goal_no_data_proposes_create():
    """Цель с вердиктом валидатора no_data → create с причиной-целью."""
    project_id = uuid4()
    goal_id = uuid4()
    decision_repo, rfi_repo, goal_repo = _repos(
        goals=[_goal(project_id, goal_id=goal_id)]
    )

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal.action == "create"
    assert proposal.rule == "goal_без_данных"
    assert proposal.reason_goal_id == goal_id
    assert proposal.reason_decision_id is None
    assert proposal.existing_rfi_id is None
    assert proposal.rfi_due_date == date.today() + timedelta(
        days=RFI_DUE_DATE_DELTA_DAYS
    )
    # Причина в тексте: вердикт «нет данных» и где создаётся RFI
    assert "no_data" in (proposal.rationale or "")
    assert "RFI" in (proposal.rationale or "")
    # Эфемерное предложение: в БД ничего не пишется
    assert proposal.id is not None
    goal_repo.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_goal_with_data_not_proposed():
    """Цель с доказанными данными (confirmed) → предложения нет."""
    project_id = uuid4()
    goal = _goal(
        project_id, verification_status=VerificationStatus.CONFIRMED
    )
    decision_repo, rfi_repo, goal_repo = _repos(goals=[goal])

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_goal_requires_check_not_proposed():
    """Вердикт требует проверки (не no_data) → предложения нет."""
    project_id = uuid4()
    goal = _goal(
        project_id, verification_status=VerificationStatus.REQUIRES_CHECK
    )
    decision_repo, rfi_repo, goal_repo = _repos(goals=[goal])

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_goal_no_data_cancelled_not_proposed():
    """Отменённая цель с no_data → предложения нет."""
    project_id = uuid4()
    goal = _goal(project_id, state=GoalState.CANCELLED)
    decision_repo, rfi_repo, goal_repo = _repos(goals=[goal])

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_goal_no_data_achieved_not_proposed():
    """Достигнутая цель с устаревшим no_data → предложения нет (И-3).

    Белый список активных состояний: `achieved` — терминальное состояние,
    RFI по достигнутой цели — ложный сигнал.
    """
    project_id = uuid4()
    goal = _goal(project_id, state=GoalState.ACHIEVED)
    decision_repo, rfi_repo, goal_repo = _repos(goals=[goal])

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_goal_no_data_in_progress_proposed():
    """Активная цель in_progress с no_data → предложение есть (белый список)."""
    project_id = uuid4()
    goal = _goal(project_id, state=GoalState.IN_PROGRESS)
    decision_repo, rfi_repo, goal_repo = _repos(goals=[goal])

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert len(proposals) == 1
    assert proposals[0].reason_goal_id == goal.id


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_goal_no_data_suppressed_when_open_rfi_for_goal_exists():
    """Дедупликация: открытый RFI по той же цели → предложения нет."""
    project_id = uuid4()
    goal_id = uuid4()
    goal = _goal(project_id, goal_id=goal_id)
    open_rfi = _rfi(project_id, rfi_state="open")
    open_rfi.rfi_cause_goal_id = goal_id
    decision_repo, rfi_repo, goal_repo = _repos(
        goals=[goal], rfis=[open_rfi]
    )

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert proposals == []


@pytest.mark.asyncio
async def test_goal_no_data_proposed_again_when_rfi_closed():
    """Дедупликация: RFI по причине-цели закрыт → предложение возвращается."""
    project_id = uuid4()
    goal_id = uuid4()
    goal = _goal(project_id, goal_id=goal_id)
    closed_rfi = _rfi(project_id, rfi_state="closed")
    closed_rfi.rfi_cause_goal_id = goal_id
    decision_repo, rfi_repo, goal_repo = _repos(
        goals=[goal], rfis=[closed_rfi]
    )

    service = _service(decision_repo, rfi_repo, goal_repo)
    proposals = await service.propose_rfis(project_id)

    assert len(proposals) == 1
    assert proposals[0].reason_goal_id == goal_id


# ---------- И-1 аудита: перепроверка основания на подтверждении ----------


def test_active_goal_states_whitelist():
    """Белый список активных состояний — ровно plan/in_progress (И-3)."""
    assert {s for s in ACTIVE_GOAL_STATES} == {
        GoalState.PLAN,
        GoalState.IN_PROGRESS,
    }


def test_goal_blocked_reason_none_for_fresh_no_data_goal():
    """Активная цель с последним вердиктом no_data — основание в силе."""
    goal = _goal(uuid4())

    assert goal_rfi_blocked_reason(goal) is None


def test_goal_blocked_reason_names_new_verdict():
    """Вердикт перестал быть no_data — причина отказа называет вердикт."""
    goal = _goal(uuid4(), verification_status=VerificationStatus.CONFIRMED)

    reason = goal_rfi_blocked_reason(goal)

    assert reason is not None
    assert "confirmed" in reason
    assert "no_data" in reason


def test_goal_blocked_reason_names_closed_state():
    """Цель закрыта — причина отказа называет состояние и активные."""
    goal = _goal(uuid4(), state=GoalState.CANCELLED)

    reason = goal_rfi_blocked_reason(goal)

    assert reason is not None
    assert "cancelled" in reason
    assert "plan" in reason and "in_progress" in reason

