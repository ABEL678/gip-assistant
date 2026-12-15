"""Модель CorrectiveAction (таблица `corrective_actions`).

Пакет 2 плана `docs/tasks/management_methods_plan.md` (онтология DOMAIN §6.2):
корректирующее действие PDCA «Act». Якорь — либо корневая причина дерева
(`root_cause_node_id`), либо релиз-этап разбора цикла (`release_stage_id`);
`ck_corrective_actions_anchor` требует хотя бы один (домен — ровно один).
Утверждение создаёт черновик `Goal` или `Task` и связывает его
(`linked_goal_id` / `linked_task_id`).
"""

import uuid

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import CorrectiveActionState


class CorrectiveActionModel(Base, TimestampMixin):
    """Корректирующее действие."""

    __tablename__ = "corrective_actions"
    __table_args__ = (
        CheckConstraint(
            "root_cause_node_id IS NOT NULL OR release_stage_id IS NOT NULL",
            name="ck_corrective_actions_anchor",
        ),
        CheckConstraint(
            "length(btrim(formulation)) > 0",
            name="ck_corrective_actions_formulation_not_empty",
        ),
        Index("ix_corrective_actions_project", "project_id"),
        Index("ix_corrective_actions_root_cause", "root_cause_node_id"),
        Index("ix_corrective_actions_release_stage", "release_stage_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    root_cause_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("root_cause_nodes.id", ondelete="CASCADE"),
        nullable=True,
    )
    release_stage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=True,
    )
    formulation: Mapped[str] = mapped_column(String(1000), nullable=False)
    state: Mapped[CorrectiveActionState] = mapped_column(
        Enum(
            CorrectiveActionState,
            name="corrective_action_state",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
        default=CorrectiveActionState.PROPOSED,
        server_default=text("'proposed'"),
    )
    linked_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("goals.id", ondelete="SET NULL"),
        nullable=True,
    )
    linked_task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
