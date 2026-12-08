"""RfiAgentService — агент RFI (6.12e).

Периметр агента (DOMAIN.md §9.2.1, RULES.md §12.5):
- читает только проекцию существующих сервисов (`RfiService.list_by_project`);
- прямого доступа к БД/SQL не имеет;
- единственная мутация — эскалация RFI через `RfiService.escalate`;
- каждое действие пишется в `AgentLog` (RULES.md §12.5.5).

До шага 4.3 (`gip-mcp-gateway`) агент работает внутри backend, без сетевых
вызовов и сторонних MCP. Планировщика нет — только ручной запуск.
"""

import logging
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import AgentLogRepository
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.value_objects.enums import RfiState

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RfiAgentRunResult:
    """Итог ручного запуска агента RFI."""

    project_id: UUID
    checked: int
    escalated: tuple[Task, ...]
    failed: tuple[UUID, ...]
    log_id: UUID | None


class RfiAgentService:
    """Агент RFI: просрочка → эскалация → журнал."""

    AGENT_NAME = "rfi_agent"

    # Действия агента (границы автономии)
    ACTION_RUN = "run"
    ACTION_LIST_OVERDUE = "list_overdue"
    ACTION_ESCALATE = "escalate_rfi"

    # Расширяется только решением владельца (план шага 4.2, §1.2).
    ALLOWED_ACTIONS: frozenset[str] = frozenset(
        {ACTION_LIST_OVERDUE, ACTION_ESCALATE}
    )

    # RFI в этих состояниях агент не трогает (design: closed/answered/registered
    # — ответ получен или вопрос снят; escalated — уже обработан агентом).
    TERMINAL_STATES: frozenset[RfiState] = frozenset(
        {
            RfiState.CLOSED,
            RfiState.ANSWERED,
            RfiState.REGISTERED,
            RfiState.ESCALATED,
        }
    )

    def __init__(
        self,
        rfi_service: RfiService,
        log_repo: AgentLogRepository,
    ) -> None:
        self._rfi_service = rfi_service
        self._log_repo = log_repo

    # ---------- Границы автономии ----------

    def ensure_action_allowed(self, action: str) -> None:
        """Проверить, что действие входит в границы автономии агента.

        Raises:
            ValueError: действие не разрешено агенту.
        """
        if action not in self.ALLOWED_ACTIONS:
            raise ValueError(
                f"Действие {action!r} вне границ автономии агента "
                f"{self.AGENT_NAME}: разрешены {sorted(self.ALLOWED_ACTIONS)}"
            )

    # ---------- Чтение (проекция) ----------

    @classmethod
    def is_overdue(cls, rfi: Task, today: date) -> bool:
        """Просрочен ли RFI на дату `today` (без учёта терминальных состояний)."""
        if rfi.rfi_due_date is None:
            return False
        if rfi.rfi_state in cls.TERMINAL_STATES:
            return False
        return rfi.rfi_due_date < today

    async def list_overdue(
        self,
        project_id: UUID,
        *,
        today: date | None = None,
    ) -> list[Task]:
        """Просроченные RFI проекта: `rfi_due_date < today` и состояние не терминальное.

        Данные — проекция `RfiService.list_by_project` (без прямых SQL-запросов).
        """
        self.ensure_action_allowed(self.ACTION_LIST_OVERDUE)
        reference_date = today or date.today()
        rfis = await self._rfi_service.list_by_project(project_id)
        return [
            rfi for rfi in rfis if self.is_overdue(rfi, reference_date)
        ]

    # ---------- Мутация: эскалация просроченных ----------

    async def run(
        self,
        project_id: UUID,
        *,
        actor_user_id: UUID | None = None,
        today: date | None = None,
    ) -> RfiAgentRunResult:
        """Найти просроченные RFI и эскалировать их (идемпотентно).

        Повторный запуск не эскалирует уже эскалированные RFI: они попадают
        в `TERMINAL_STATES` и не входят в `list_overdue`.
        """
        reference_date = today or date.today()
        overdue = await self.list_overdue(project_id, today=reference_date)

        escalated: list[Task] = []
        failed: list[UUID] = []

        for rfi in overdue:
            self.ensure_action_allowed(self.ACTION_ESCALATE)
            previous_state = rfi.rfi_state
            try:
                escalated_rfi = await self._rfi_service.escalate(rfi.id)
            except ValueError as err:
                failed.append(rfi.id)
                logger.warning(
                    "RFI %s не эскалирован агентом: %s", rfi.id, err
                )
                await self._write_log(
                    action=self.ACTION_ESCALATE,
                    project_id=project_id,
                    actor_user_id=actor_user_id,
                    entity_type="rfi",
                    entity_id=rfi.id,
                    result="failed",
                    error=str(err),
                    evidence={"rfi_due_date": _iso(rfi.rfi_due_date)},
                )
                continue

            escalated.append(escalated_rfi)
            await self._write_log(
                action=self.ACTION_ESCALATE,
                project_id=project_id,
                actor_user_id=actor_user_id,
                entity_type="rfi",
                entity_id=rfi.id,
                result="success",
                evidence={
                    "rfi_due_date": _iso(rfi.rfi_due_date),
                    "previous_state": _state_value(previous_state),
                    "new_state": escalated_rfi.rfi_state.value
                    if escalated_rfi.rfi_state is not None
                    else None,
                },
            )

        if not overdue:
            result = "skipped"
        elif failed:
            result = "partial"
        else:
            result = "success"

        run_log = await self._write_log(
            action=self.ACTION_RUN,
            project_id=project_id,
            actor_user_id=actor_user_id,
            entity_type="project",
            entity_id=project_id,
            result=result,
            evidence={
                "checked": len(overdue),
                "escalated": len(escalated),
                "failed": len(failed),
            },
        )

        return RfiAgentRunResult(
            project_id=project_id,
            checked=len(overdue),
            escalated=tuple(escalated),
            failed=tuple(failed),
            log_id=run_log.id,
        )

    # ---------- Журнал ----------

    async def list_log(
        self,
        *,
        project_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        """Последние записи журнала агента."""
        return await self._log_repo.list_recent(
            project_id=project_id, limit=limit
        )

    async def _write_log(
        self,
        *,
        action: str,
        project_id: UUID | None,
        actor_user_id: UUID | None,
        entity_type: str | None,
        entity_id: UUID | None,
        result: str,
        error: str | None = None,
        evidence: dict | None = None,
    ) -> AgentLogEntry:
        entry = AgentLogEntry(
            action=action,
            agent_name=self.AGENT_NAME,
            actor_user_id=actor_user_id,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            result=result,
            error=error,
            evidence=evidence,
        )
        return await self._log_repo.save(entry)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _state_value(state: RfiState | str | None) -> str | None:
    if state is None:
        return None
    return state.value if isinstance(state, RfiState) else str(state)
