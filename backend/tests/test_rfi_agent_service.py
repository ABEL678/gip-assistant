"""Unit-тесты RfiAgentService (G-B05): предложение эскалации без мутаций.

Проверяется на уровне доменного сервиса: без БД, поверх фейкового
RfiService (проекция + эскалация), in-memory журналов AgentLog и
decision_journal и in-memory репозитория предложений.

Ключевые инварианты G-B05:
* `run` не меняет `rfi_state` — только создаёт предложение с основанием;
* `confirm` (только ГИП/ADMIN) применяет эскалацию, идемпотентен, пишет
  кто/когда/основание/результат в журнал;
* `reject` ничего не меняет, но сохраняется; повтор идемпотентен.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.decision_journal import (
    ACTION_CONFIRM_ESCALATION,
    ACTION_PROPOSE_ESCALATION,
    ACTION_REJECT_ESCALATION,
    ENTITY_RFI_ESCALATION_PROPOSAL,
    DecisionJournalEntry,
    RfiEscalationProposal,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.ports.decision_journal import (
    DecisionJournalRepository,
    RfiEscalationProposalRepository,
)
from backend.src.domain.ports.repositories import AgentLogRepository
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.rfi_agent_service import RfiAgentService
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.value_objects.enums import (
    RfiEscalationProposalStatus,
    RfiState,
    UserRole,
)

TODAY = date(2026, 12, 8)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)


class FakeAgentLogRepository(AgentLogRepository):
    """In-memory журнал агента."""

    def __init__(self) -> None:
        self.entries: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        if entry.id is None:
            entry.id = uuid4()
        self.entries.append(entry)
        return entry

    async def list_recent(
        self,
        *,
        project_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        rows = [
            e
            for e in self.entries
            if project_id is None or e.project_id == project_id
        ]
        return rows[-limit:][::-1]


class FakeJournalRepository(DecisionJournalRepository):
    """In-memory decision_journal."""

    def __init__(self) -> None:
        self.entries: list[DecisionJournalEntry] = []

    async def save(self, entry: DecisionJournalEntry) -> DecisionJournalEntry:
        if entry.id is None:
            entry.id = uuid4()
        if entry.created_at is None:
            entry.created_at = datetime.now(UTC)
        self.entries.append(entry)
        return entry

    async def list_recent(
        self,
        *,
        project_id=None,
        entity_type=None,
        entity_id=None,
        action=None,
        proposal_id=None,
        limit: int = 100,
    ) -> list[DecisionJournalEntry]:
        rows = [
            e
            for e in self.entries
            if (project_id is None or e.project_id == project_id)
            and (entity_type is None or e.entity_type == entity_type)
            and (entity_id is None or e.entity_id == entity_id)
            and (action is None or e.action == action)
            and (proposal_id is None or e.proposal_id == proposal_id)
        ]
        return list(reversed(rows))[:limit]

    async def latest_rejection(self, *, project_id, proposal_id):
        rows = [
            e
            for e in self.entries
            if e.project_id == project_id
            and e.proposal_id == proposal_id
            and e.action == "reject_proposal"
        ]
        return rows[-1] if rows else None

    async def list_rejections(self, *, project_id, entity_types):
        types = set(entity_types)
        return [
            e
            for e in self.entries
            if e.project_id == project_id
            and e.action == "reject_proposal"
            and e.entity_type in types
        ]

    async def list_transitions(self, *, entity_type, entity_id):
        return [
            e
            for e in self.entries
            if e.entity_type == entity_type
            and e.entity_id == entity_id
            and e.action == "status_transition"
        ]


class FakeProposalRepository(RfiEscalationProposalRepository):
    """In-memory rfi_escalation_proposals."""

    def __init__(self) -> None:
        self.rows: dict[UUID, RfiEscalationProposal] = {}

    async def save(self, proposal: RfiEscalationProposal):
        if proposal.created_at is None:
            proposal.created_at = datetime.now(UTC)
        proposal.updated_at = datetime.now(UTC)
        self.rows[proposal.id] = proposal
        return proposal

    async def get(self, proposal_id: UUID):
        return self.rows.get(proposal_id)

    async def get_for_update(self, proposal_id: UUID):
        return self.rows.get(proposal_id)

    async def list_by_project(
        self, project_id: UUID, *, status=None, limit: int = 50
    ):
        rows = [
            p
            for p in self.rows.values()
            if p.project_id == project_id
            and (status is None or p.status == status)
        ]
        rows.sort(key=lambda p: p.created_at or datetime.min.replace(tzinfo=UTC))
        return list(reversed(rows))[:limit]


class FakeRfiService(RfiService):
    """Проекция RFI + эскалация в памяти (без TaskRepository)."""

    def __init__(self, rfis: list[Task]) -> None:
        self.rfis = rfis
        self.escalate_calls: list[UUID] = []
        self.project_requests: list[UUID] = []
        self._fail_ids: set[UUID] = set()

    def fail_on(self, rfi_id: UUID) -> None:
        self._fail_ids.add(rfi_id)

    async def list_by_project(self, project_id: UUID) -> list[Task]:
        self.project_requests.append(project_id)
        return [r for r in self.rfis if r.project_id == project_id]

    async def escalate(self, task_id: UUID) -> Task:
        self.escalate_calls.append(task_id)
        if task_id in self._fail_ids:
            raise ValueError(f"RFI {task_id} не найден")
        for rfi in self.rfis:
            if rfi.id == task_id:
                rfi.rfi_state = RfiState.ESCALATED
                return rfi
        raise ValueError(f"RFI {task_id} не найден")


def make_rfi(
    *,
    project_id: UUID,
    state: RfiState = RfiState.OPEN,
    due: date | None = YESTERDAY,
    title: str = "RFI",
    cause_decision_id: UUID | None = None,
    cause_goal_id: UUID | None = None,
) -> Task:
    return Task(
        project_id=project_id,
        title=title,
        is_rfi=True,
        rfi_state=state,
        rfi_due_date=due,
        rfi_cause_decision_id=(
            cause_decision_id
            if cause_decision_id is not None or cause_goal_id is not None
            else uuid4()
        ),
        rfi_cause_goal_id=cause_goal_id,
    )


def gip() -> User:
    return User(name="ГИП", email="gip@example.com", role=UserRole.GIP)


def admin() -> User:
    return User(name="ADMIN", email="admin@example.com", role=UserRole.ADMIN)


def lead() -> User:
    return User(
        name="Руководитель группы",
        email="lead@example.com",
        role=UserRole.GROUP_LEAD,
    )


class Env:
    """Сборка сервиса с in-memory фейками."""

    def __init__(self, rfis: list[Task]) -> None:
        self.rfi_service = FakeRfiService(rfis)
        self.log_repo = FakeAgentLogRepository()
        self.proposal_repo = FakeProposalRepository()
        self.journal_repo = FakeJournalRepository()
        self.service = RfiAgentService(
            rfi_service=self.rfi_service,
            log_repo=self.log_repo,
            proposal_repo=self.proposal_repo,
            journal_repo=self.journal_repo,
        )


def build(rfis: list[Task]) -> Env:
    return Env(rfis)


@pytest.fixture
def project_id() -> UUID:
    return uuid4()


# ---------- list_overdue ----------


@pytest.mark.asyncio
async def test_list_overdue_filters_by_date_and_state(project_id):
    """Просрочка: due < today и состояние не терминальное."""
    overdue_open = make_rfi(project_id=project_id, state=RfiState.OPEN)
    overdue_sent = make_rfi(project_id=project_id, state=RfiState.SENT)
    future = make_rfi(project_id=project_id, state=RfiState.OPEN, due=TOMORROW)
    terminal = [
        make_rfi(project_id=project_id, state=state)
        for state in (
            RfiState.CLOSED,
            RfiState.ANSWERED,
            RfiState.REGISTERED,
            RfiState.ESCALATED,
        )
    ]
    no_due = make_rfi(project_id=project_id, state=RfiState.OPEN, due=None)
    env = build([overdue_open, overdue_sent, future, *terminal, no_due])

    result = await env.service.list_overdue(project_id, today=TODAY)

    assert [r.id for r in result] == [overdue_open.id, overdue_sent.id]


@pytest.mark.asyncio
async def test_list_overdue_only_project_scope(project_id):
    """Проекция ограничена проектом: чужие RFI не видны."""
    own = make_rfi(project_id=project_id)
    foreign = make_rfi(project_id=uuid4())
    env = build([own, foreign])

    result = await env.service.list_overdue(project_id, today=TODAY)

    assert [r.id for r in result] == [own.id]
    assert env.rfi_service.project_requests == [project_id]


@pytest.mark.asyncio
async def test_list_overdue_empty(project_id):
    env = build([])
    assert await env.service.list_overdue(project_id, today=TODAY) == []


# ---------- run: предложение, а не мутация ----------


@pytest.mark.asyncio
async def test_run_does_not_mutate_rfi_state(project_id):
    """G-B05: запуск создаёт предложение и НЕ меняет rfi_state."""
    first = make_rfi(project_id=project_id, title="Первый")
    second = make_rfi(project_id=project_id, state=RfiState.SENT, title="Второй")
    env = build([first, second])

    result = await env.service.run(project_id, today=TODAY)

    assert result.checked == 2
    assert result.status == "proposed"
    assert result.proposal_id is not None
    assert [i.rfi_id for i in result.items] == [first.id, second.id]
    # Ни одной эскалации, состояния не тронуты.
    assert env.rfi_service.escalate_calls == []
    assert first.rfi_state is RfiState.OPEN
    assert second.rfi_state is RfiState.SENT
    assert first.title == "Первый"
    assert first.rfi_due_date is YESTERDAY
    stored = env.proposal_repo.rows[result.proposal_id]
    assert stored.status is RfiEscalationProposalStatus.PROPOSED
    assert stored.decided_by is None


@pytest.mark.asyncio
async def test_run_item_has_basis_and_consequence(project_id):
    """Основание: просрочка/статус/причина; последствие — эскалация."""
    cause = uuid4()
    rfi = make_rfi(
        project_id=project_id,
        state=RfiState.OPEN,
        cause_decision_id=cause,
        title="Нет ИД",
    )
    env = build([rfi])

    result = await env.service.run(project_id, today=TODAY, actor_user_id=uuid4())

    item = result.items[0]
    assert item.days_overdue == 1
    assert YESTERDAY.isoformat() in item.basis
    assert "просрочено на 1 дн." in item.basis
    assert "open" in item.basis
    assert str(cause) in item.basis
    assert item.cause_type == "decision"
    assert item.cause_id == cause
    assert "escalated" in item.consequence
    assert item.rfi_due_date == YESTERDAY.isoformat()


@pytest.mark.asyncio
async def test_run_empty_when_nothing_overdue(project_id):
    """Нет просрочки → предложение не создаётся, статус empty."""
    future = make_rfi(project_id=project_id, due=TOMORROW)
    closed = make_rfi(project_id=project_id, state=RfiState.CLOSED)
    env = build([future, closed])

    result = await env.service.run(project_id, today=TODAY)

    assert result.checked == 0
    assert result.status == "empty"
    assert result.proposal_id is None
    assert result.items == ()
    assert env.proposal_repo.rows == {}
    assert len(env.log_repo.entries) == 1
    assert env.log_repo.entries[0].action == RfiAgentService.ACTION_RUN
    assert env.log_repo.entries[0].result == "skipped"
    assert [e.action for e in env.journal_repo.entries] == []


@pytest.mark.asyncio
async def test_run_writes_log_for_run_and_proposed_items(project_id):
    """Журнал: запуск + пункт на каждый предложенный RFI (без эскалаций)."""
    actor_id = uuid4()
    first = make_rfi(project_id=project_id)
    second = make_rfi(project_id=project_id, state=RfiState.SENT)
    env = build([first, second])

    result = await env.service.run(
        project_id, actor_user_id=actor_id, today=TODAY
    )

    actions = [e.action for e in env.log_repo.entries]
    assert actions.count(RfiAgentService.ACTION_PROPOSE) == 2
    assert actions.count(RfiAgentService.ACTION_RUN) == 1
    assert "escalate_rfi" not in actions

    propose_logs = [
        e
        for e in env.log_repo.entries
        if e.action == RfiAgentService.ACTION_PROPOSE
    ]
    for entry in propose_logs:
        assert entry.agent_name == RfiAgentService.AGENT_NAME
        assert entry.actor_user_id == actor_id
        assert entry.project_id == project_id
        assert entry.entity_type == "rfi"
        assert entry.result == "proposed"
        assert entry.evidence["proposal_id"] == str(result.proposal_id)
        assert entry.evidence["rfi_due_date"] == YESTERDAY.isoformat()
        assert "basis" in entry.evidence

    run_log = next(
        e for e in env.log_repo.entries if e.action == RfiAgentService.ACTION_RUN
    )
    assert run_log.entity_type == "project"
    assert run_log.entity_id == project_id
    assert run_log.result == "success"
    assert run_log.evidence == {
        "checked": 2,
        "proposed": 2,
        "proposal_id": str(result.proposal_id),
        "reused": False,
        "mutated": False,
    }
    assert result.log_id == run_log.id


@pytest.mark.asyncio
async def test_run_writes_journal_propose_entry(project_id):
    """Единый журнал: запись propose_escalation со ссылкой на предложение."""
    actor_id = uuid4()
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])

    result = await env.service.run(
        project_id, actor_user_id=actor_id, today=TODAY
    )

    entries = [
        e
        for e in env.journal_repo.entries
        if e.action == ACTION_PROPOSE_ESCALATION
    ]
    assert len(entries) == 1
    entry = entries[0]
    assert entry.entity_type == ENTITY_RFI_ESCALATION_PROPOSAL
    assert entry.entity_id == result.proposal_id
    assert entry.proposal_id == result.proposal_id
    assert entry.actor_user_id == actor_id
    assert entry.to_status == "proposed"
    assert entry.details["checked"] == 1
    assert entry.details["items"][0]["rfi_id"] == str(rfi.id)


@pytest.mark.asyncio
async def test_run_twice_reuses_open_proposal_for_same_set(project_id):
    """Повторный запуск по тому же набору не плодит предложения."""
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])

    first = await env.service.run(project_id, today=TODAY)
    second = await env.service.run(project_id, today=TODAY)

    assert first.proposal_id == second.proposal_id
    assert len(env.proposal_repo.rows) == 1
    assert env.rfi_service.escalate_calls == []
    assert rfi.rfi_state is RfiState.OPEN
    run_logs = [
        e for e in env.log_repo.entries if e.action == RfiAgentService.ACTION_RUN
    ]
    assert len(run_logs) == 2
    assert run_logs[-1].evidence["reused"] is True
    assert (
        sum(
            1
            for e in env.journal_repo.entries
            if e.action == ACTION_PROPOSE_ESCALATION
        )
        == 1
    )


# ---------- confirm ----------


@pytest.mark.asyncio
async def test_confirm_requires_gip_or_admin(project_id):
    """Роль без права (GROUP_LEAD/OBSERVER) → PermissionError, мутаций нет."""
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    for user in (lead(), User(name="obs", role=UserRole.OBSERVER)):
        with pytest.raises(PermissionError):
            await env.service.confirm(
                project_id, run.proposal_id, user=user, today=TODAY
            )

    assert env.rfi_service.escalate_calls == []
    assert rfi.rfi_state is RfiState.OPEN
    assert (
        env.proposal_repo.rows[run.proposal_id].status
        is RfiEscalationProposalStatus.PROPOSED
    )


@pytest.mark.asyncio
async def test_confirm_escalates_and_records_journal(project_id):
    """Подтверждение ГИП: эскалирует перечисленные RFI и пишет след."""
    actor = gip()
    first = make_rfi(project_id=project_id, title="Первый")
    second = make_rfi(project_id=project_id, state=RfiState.SENT)
    env = build([first, second])
    run = await env.service.run(project_id, today=TODAY)

    confirmed = await env.service.confirm(
        project_id,
        run.proposal_id,
        user=actor,
        reason="  Просрочка критична  ",
        today=TODAY,
    )

    assert confirmed.status is RfiEscalationProposalStatus.CONFIRMED
    assert confirmed.decided_by == actor.id
    assert confirmed.decided_at is not None
    assert confirmed.reason == "Просрочка критична"
    assert confirmed.outcome["escalated_count"] == 2
    assert {r["new_state"] for r in confirmed.outcome["escalated"]} == {
        "escalated"
    }
    assert set(env.rfi_service.escalate_calls) == {first.id, second.id}
    assert first.rfi_state is RfiState.ESCALATED
    assert second.rfi_state is RfiState.ESCALATED

    entries = [
        e
        for e in env.journal_repo.entries
        if e.action == ACTION_CONFIRM_ESCALATION
    ]
    assert len(entries) == 1
    entry = entries[0]
    assert entry.entity_type == ENTITY_RFI_ESCALATION_PROPOSAL
    assert entry.entity_id == run.proposal_id
    assert entry.proposal_id == run.proposal_id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == UserRole.GIP.value
    assert entry.reason == "Просрочка критична"
    assert entry.from_status == "proposed"
    assert entry.to_status == "confirmed"
    assert entry.details["outcome"]["escalated_count"] == 2
    assert str(first.id) in entry.details["basis"]

    # AgentLog: запись на каждый эскалированный RFI + записи запуска/предложения.
    confirm_logs = [
        e
        for e in env.log_repo.entries
        if e.action == ACTION_CONFIRM_ESCALATION
    ]
    assert len(confirm_logs) == 2
    assert {e.entity_id for e in confirm_logs} == {first.id, second.id}
    assert all(e.actor_user_id == actor.id for e in confirm_logs)


@pytest.mark.asyncio
async def test_confirm_admin_allowed(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    confirmed = await env.service.confirm(
        project_id, run.proposal_id, user=admin(), today=TODAY
    )

    assert confirmed.status is RfiEscalationProposalStatus.CONFIRMED
    assert rfi.rfi_state is RfiState.ESCALATED


@pytest.mark.asyncio
async def test_confirm_is_idempotent(project_id):
    """Повторное подтверждение не дублирует мутации и записи журнала."""
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    first = await env.service.confirm(
        project_id, run.proposal_id, user=gip(), today=TODAY
    )
    second = await env.service.confirm(
        project_id, run.proposal_id, user=gip(), today=TODAY
    )

    assert first.id == second.id
    assert second.status is RfiEscalationProposalStatus.CONFIRMED
    assert env.rfi_service.escalate_calls == [rfi.id]
    assert len(
        [
            e
            for e in env.journal_repo.entries
            if e.action == ACTION_CONFIRM_ESCALATION
        ]
    ) == 1


@pytest.mark.asyncio
async def test_confirm_stale_proposal_conflict_without_mutations(project_id):
    """RFI уже не требует эскалации → 409-конфликт, мутаций и журнала нет."""
    first = make_rfi(project_id=project_id)
    second = make_rfi(project_id=project_id)
    env = build([first, second])
    run = await env.service.run(project_id, today=TODAY)
    second.rfi_state = RfiState.CLOSED  # состояние изменилось после показа

    with pytest.raises(ProposalConflictError) as exc:
        await env.service.confirm(
            project_id, run.proposal_id, user=gip(), today=TODAY
        )

    assert str(second.id) in str(exc.value)
    assert env.rfi_service.escalate_calls == []
    assert first.rfi_state is RfiState.OPEN
    assert (
        env.proposal_repo.rows[run.proposal_id].status
        is RfiEscalationProposalStatus.PROPOSED
    )
    assert [
        e
        for e in env.journal_repo.entries
        if e.action == ACTION_CONFIRM_ESCALATION
    ] == []


@pytest.mark.asyncio
async def test_confirm_rejected_proposal_conflict(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)
    await env.service.reject(
        project_id, run.proposal_id, user=gip(), reason="не сейчас"
    )

    with pytest.raises(ProposalConflictError):
        await env.service.confirm(
            project_id, run.proposal_id, user=gip(), today=TODAY
        )
    assert env.rfi_service.escalate_calls == []
    assert rfi.rfi_state is RfiState.OPEN


@pytest.mark.asyncio
async def test_confirm_foreign_project_not_found(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    with pytest.raises(ProposalNotFoundError):
        await env.service.confirm(
            uuid4(), run.proposal_id, user=gip(), today=TODAY
        )
    assert env.rfi_service.escalate_calls == []


# ---------- reject ----------


@pytest.mark.asyncio
async def test_reject_does_not_mutate_and_records(project_id):
    """Отклонение: состояние RFI не меняется, отказ сохраняется в журнале."""
    actor = gip()
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)
    confirm_count = len(env.journal_repo.entries)

    rejected = await env.service.reject(
        project_id,
        run.proposal_id,
        user=actor,
        reason="  ждём ответа заказчика ",
    )

    assert rejected.status is RfiEscalationProposalStatus.REJECTED
    assert rejected.decided_by == actor.id
    assert rejected.reason == "ждём ответа заказчика"
    assert rejected.outcome is None
    assert env.rfi_service.escalate_calls == []
    assert rfi.rfi_state is RfiState.OPEN

    entries = [
        e
        for e in env.journal_repo.entries
        if e.action == ACTION_REJECT_ESCALATION
    ]
    assert len(env.journal_repo.entries) == confirm_count + 1
    assert len(entries) == 1
    entry = entries[0]
    assert entry.entity_type == ENTITY_RFI_ESCALATION_PROPOSAL
    assert entry.proposal_id == run.proposal_id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == UserRole.GIP.value
    assert entry.reason == "ждём ответа заказчика"
    assert entry.from_status == "proposed"
    assert entry.to_status == "rejected"
    assert entry.details["mutated"] is False
    assert entry.details["items"][0]["rfi_id"] == str(rfi.id)


@pytest.mark.asyncio
async def test_reject_is_idempotent(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    first = await env.service.reject(
        project_id, run.proposal_id, user=gip(), reason="причина"
    )
    second = await env.service.reject(
        project_id, run.proposal_id, user=gip(), reason="другая"
    )

    assert first.id == second.id
    assert second.reason == "причина"
    assert (
        len(
            [
                e
                for e in env.journal_repo.entries
                if e.action == ACTION_REJECT_ESCALATION
            ]
        )
        == 1
    )


@pytest.mark.asyncio
async def test_reject_confirmed_proposal_conflict(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)
    await env.service.confirm(
        project_id, run.proposal_id, user=gip(), today=TODAY
    )

    with pytest.raises(ProposalConflictError):
        await env.service.reject(project_id, run.proposal_id, user=gip())
    assert (
        env.proposal_repo.rows[run.proposal_id].status
        is RfiEscalationProposalStatus.CONFIRMED
    )


@pytest.mark.asyncio
async def test_reject_requires_gip_or_admin(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)

    with pytest.raises(PermissionError):
        await env.service.reject(project_id, run.proposal_id, user=lead())
    assert (
        env.proposal_repo.rows[run.proposal_id].status
        is RfiEscalationProposalStatus.PROPOSED
    )


@pytest.mark.asyncio
async def test_reject_unknown_proposal_not_found(project_id):
    env = build([])
    with pytest.raises(ProposalNotFoundError):
        await env.service.reject(project_id, uuid4(), user=gip())


# ---------- list_proposals / list_log ----------


@pytest.mark.asyncio
async def test_list_proposals_filters_by_status(project_id):
    rfi = make_rfi(project_id=project_id)
    env = build([rfi])
    run = await env.service.run(project_id, today=TODAY)
    await env.service.reject(project_id, run.proposal_id, user=gip())

    proposed = await env.service.list_proposals(
        project_id, status=RfiEscalationProposalStatus.PROPOSED
    )
    rejected = await env.service.list_proposals(
        project_id, status=RfiEscalationProposalStatus.REJECTED
    )
    assert proposed == []
    assert [p.id for p in rejected] == [run.proposal_id]


@pytest.mark.asyncio
async def test_list_log_delegates_to_repository(project_id):
    env = build([])
    await env.service.run(project_id, today=TODAY)
    entries = await env.service.list_log(project_id=project_id, limit=10)
    assert len(entries) == 1
    assert entries[0].action == RfiAgentService.ACTION_RUN


# ---------- границы автономии ----------


def test_allowed_actions_are_proposal_only():
    """Границы автономии: агент только читает и предлагает (не эскалирует)."""
    assert RfiAgentService.ALLOWED_ACTIONS == {
        "list_overdue",
        "propose_escalation",
    }


def test_forbidden_action_raises():
    env = build([])
    with pytest.raises(ValueError, match="вне границ автономии"):
        env.service.ensure_action_allowed("escalate_rfi")


@pytest.mark.asyncio
async def test_agent_run_has_no_other_mutations(project_id):
    """Кроме создания предложения, run ничего не меняет у RFI."""
    rfi = make_rfi(project_id=project_id)
    title_before, due_before = rfi.title, rfi.rfi_due_date
    env = build([rfi])

    await env.service.run(project_id, today=TODAY)

    assert rfi.title == title_before
    assert rfi.rfi_due_date == due_before
    assert rfi.is_rfi is True
    assert rfi.rfi_state is RfiState.OPEN
