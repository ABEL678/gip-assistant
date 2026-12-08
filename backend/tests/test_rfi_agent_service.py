"""Unit-тесты RfiAgentService (6.12e): list_overdue, эскалация, AgentLog.

Агент проверяется на уровне доменного сервиса: без БД, поверх фейкового
RfiService (проекция) и in-memory AgentLogRepository.
"""

from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import AgentLogRepository
from backend.src.domain.services.rfi_agent_service import RfiAgentService
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.value_objects.enums import RfiState

TODAY = date(2026, 12, 8)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)


class FakeAgentLogRepository(AgentLogRepository):
    """In-memory журнал агента."""

    def __init__(self) -> None:
        self.entries: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        self.entries.append(entry)
        return entry

    async def list_recent(
        self,
        *,
        project_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        self.last_query = {"project_id": project_id, "limit": limit}
        rows = [
            e
            for e in self.entries
            if project_id is None or e.project_id == project_id
        ]
        return rows[-limit:][::-1]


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
) -> Task:
    return Task(
        project_id=project_id,
        title=title,
        is_rfi=True,
        rfi_state=state,
        rfi_due_date=due,
        rfi_cause_decision_id=uuid4(),
    )


@pytest.fixture
def project_id() -> UUID:
    return uuid4()


@pytest.fixture
def log_repo() -> FakeAgentLogRepository:
    return FakeAgentLogRepository()


def build_service(
    rfis: list[Task], log_repo: FakeAgentLogRepository
) -> tuple[RfiAgentService, FakeRfiService]:
    rfi_service = FakeRfiService(rfis)
    service = RfiAgentService(rfi_service=rfi_service, log_repo=log_repo)
    return service, rfi_service


# ---------- list_overdue ----------


@pytest.mark.asyncio
async def test_list_overdue_filters_by_date_and_state(project_id, log_repo):
    """Просрочка: due < today и состояние не терминальное."""
    overdue_open = make_rfi(project_id=project_id, state=RfiState.OPEN)
    overdue_sent = make_rfi(project_id=project_id, state=RfiState.SENT)
    future = make_rfi(
        project_id=project_id, state=RfiState.OPEN, due=TOMORROW
    )
    terminal = [
        make_rfi(project_id=project_id, state=state)
        for state in (
            RfiState.CLOSED,
            RfiState.ANSWERED,
            RfiState.REGISTERED,
            RfiState.ESCALATED,
        )
    ]
    no_due_date = make_rfi(
        project_id=project_id, state=RfiState.OPEN, due=None
    )
    service, _ = build_service(
        [overdue_open, overdue_sent, future, *terminal, no_due_date],
        log_repo,
    )

    result = await service.list_overdue(project_id, today=TODAY)

    assert [r.id for r in result] == [overdue_open.id, overdue_sent.id]


@pytest.mark.asyncio
async def test_list_overdue_only_project_scope(project_id, log_repo):
    """Проекция ограничена проектом: чужие RFI не видны."""
    own = make_rfi(project_id=project_id)
    foreign = make_rfi(project_id=uuid4())
    service, rfi_service = build_service([own, foreign], log_repo)

    result = await service.list_overdue(project_id, today=TODAY)

    assert [r.id for r in result] == [own.id]
    assert rfi_service.project_requests == [project_id]


@pytest.mark.asyncio
async def test_list_overdue_empty(project_id, log_repo):
    service, _ = build_service([], log_repo)

    assert await service.list_overdue(project_id, today=TODAY) == []


# ---------- run: эскалация ----------


@pytest.mark.asyncio
async def test_run_escalates_all_overdue(project_id, log_repo):
    """Два просроченных RFI → оба escalated через RfiService.escalate."""
    first = make_rfi(project_id=project_id, title="Первый")
    second = make_rfi(
        project_id=project_id, state=RfiState.SENT, title="Второй"
    )
    service, rfi_service = build_service([first, second], log_repo)

    result = await service.run(project_id, today=TODAY)

    assert result.checked == 2
    assert {r.id for r in result.escalated} == {first.id, second.id}
    assert result.failed == ()
    assert set(rfi_service.escalate_calls) == {first.id, second.id}
    assert first.rfi_state is RfiState.ESCALATED
    assert second.rfi_state is RfiState.ESCALATED


@pytest.mark.asyncio
async def test_run_skips_non_overdue(project_id, log_repo):
    """Будущий и терминальные RFI не эскалируются."""
    future = make_rfi(project_id=project_id, due=TOMORROW)
    closed = make_rfi(project_id=project_id, state=RfiState.CLOSED)
    service, rfi_service = build_service([future, closed], log_repo)

    result = await service.run(project_id, today=TODAY)

    assert result.checked == 0
    assert rfi_service.escalate_calls == []
    assert future.rfi_state is RfiState.OPEN
    assert closed.rfi_state is RfiState.CLOSED


@pytest.mark.asyncio
async def test_run_is_idempotent(project_id, log_repo):
    """Повторный запуск не эскалирует уже эскалированные RFI."""
    rfi = make_rfi(project_id=project_id)
    service, rfi_service = build_service([rfi], log_repo)

    first = await service.run(project_id, today=TODAY)
    second = await service.run(project_id, today=TODAY)

    assert first.checked == 1
    assert len(first.escalated) == 1
    assert second.checked == 0
    assert second.escalated == ()
    assert rfi_service.escalate_calls == [rfi.id]


# ---------- run: AgentLog ----------


@pytest.mark.asyncio
async def test_run_writes_log_for_run_and_escalations(project_id, log_repo):
    """Журнал: запись запуска + запись на каждую эскалацию."""
    actor_id = uuid4()
    first = make_rfi(project_id=project_id)
    second = make_rfi(project_id=project_id, state=RfiState.SENT)
    service, _ = build_service([first, second], log_repo)

    result = await service.run(
        project_id, actor_user_id=actor_id, today=TODAY
    )

    actions = [e.action for e in log_repo.entries]
    assert actions.count(RfiAgentService.ACTION_ESCALATE) == 2
    assert actions.count(RfiAgentService.ACTION_RUN) == 1

    escalation_logs = [
        e
        for e in log_repo.entries
        if e.action == RfiAgentService.ACTION_ESCALATE
    ]
    for entry in escalation_logs:
        assert entry.agent_name == RfiAgentService.AGENT_NAME
        assert entry.actor_user_id == actor_id
        assert entry.project_id == project_id
        assert entry.entity_type == "rfi"
        assert entry.result == "success"
        assert entry.evidence["rfi_due_date"] == YESTERDAY.isoformat()
        assert entry.evidence["new_state"] == RfiState.ESCALATED.value

    run_log = next(
        e for e in log_repo.entries if e.action == RfiAgentService.ACTION_RUN
    )
    assert run_log.entity_type == "project"
    assert run_log.entity_id == project_id
    assert run_log.result == "success"
    assert run_log.evidence == {"checked": 2, "escalated": 2, "failed": 0}
    assert result.log_id == run_log.id


@pytest.mark.asyncio
async def test_run_logs_skipped_when_nothing_overdue(project_id, log_repo):
    """Нет просрочки → запись запуска с result=skipped."""
    service, _ = build_service([], log_repo)

    await service.run(project_id, today=TODAY)

    assert len(log_repo.entries) == 1
    assert log_repo.entries[0].action == RfiAgentService.ACTION_RUN
    assert log_repo.entries[0].result == "skipped"


@pytest.mark.asyncio
async def test_run_logs_failure_and_continues(project_id, log_repo):
    """Ошибка эскалации одного RFI логируется, остальные обрабатываются."""
    broken = make_rfi(project_id=project_id, title="Сломанный")
    healthy = make_rfi(project_id=project_id, title="Рабочий")
    service, rfi_service = build_service([broken, healthy], log_repo)
    rfi_service.fail_on(broken.id)

    result = await service.run(project_id, today=TODAY)

    assert result.failed == (broken.id,)
    assert [r.id for r in result.escalated] == [healthy.id]

    failed_logs = [e for e in log_repo.entries if e.result == "failed"]
    assert len(failed_logs) == 1
    assert failed_logs[0].entity_id == broken.id
    assert failed_logs[0].error is not None

    run_log = next(
        e for e in log_repo.entries if e.action == RfiAgentService.ACTION_RUN
    )
    assert run_log.result == "partial"
    assert run_log.evidence["failed"] == 1


@pytest.mark.asyncio
async def test_list_log_delegates_to_repository(project_id, log_repo):
    """Журнал читается из репозитория с фильтром проекта и лимитом."""
    service, _ = build_service([], log_repo)

    await service.list_log(project_id=project_id, limit=10)

    assert log_repo.last_query == {"project_id": project_id, "limit": 10}


# ---------- границы автономии ----------


def test_allowed_actions_are_fixed():
    """Границы автономии — константа сервиса (расширяется решением владельца)."""
    assert RfiAgentService.ALLOWED_ACTIONS == {
        "list_overdue",
        "escalate_rfi",
    }


def test_forbidden_action_raises(log_repo):
    """Действие вне границ автономии → ValueError."""
    service, _ = build_service([], log_repo)

    with pytest.raises(ValueError, match="вне границ автономии"):
        service.ensure_action_allowed("delete_rfi")


@pytest.mark.asyncio
async def test_agent_has_no_other_mutations(project_id, log_repo):
    """Кроме эскалации агент ничего не меняет: только rfi_state RFI."""
    rfi = make_rfi(project_id=project_id)
    title_before = rfi.title
    due_before = rfi.rfi_due_date
    service, _ = build_service([rfi], log_repo)

    await service.run(project_id, today=TODAY)

    assert rfi.title == title_before
    assert rfi.rfi_due_date == due_before
    assert rfi.is_rfi is True
    assert rfi.rfi_state is RfiState.ESCALATED
