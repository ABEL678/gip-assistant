"""Общие помощники тестов шага 5.2 (не pytest-модуль).

Реальная БД, savepoint-изоляция; фейковый транспорт спайна.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpinePort,
    SpineRequest,
    SpineResponse,
)
from backend.src.domain.value_objects.enums import (
    MilestoneType,
    ReleaseStageStatus,
    SpineCallStatus,
    StageType,
    UserRole,
)


@pytest.fixture
async def spine_session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def seed_project(session, code: str | None = None) -> Project:
    project = Project(
        id=uuid4(),
        name="Spine Test Project",
        code=code or f"SP-{uuid4().hex[:8]}",
        stage="PD",
    )
    session.add(project)
    await session.flush()
    return project


async def seed_stage(
    session,
    project_id,
    *,
    name: str = "Этап ПД по договору",
) -> ReleaseStage:
    repo = SqlAlchemyReleaseStageRepository(session)
    return await repo.save(
        ReleaseStage(
            project_id=project_id,
            name=name,
            stage=StageType.PD,
            status=ReleaseStageStatus.IN_PROGRESS,
            planned_start_date=date(2026, 1, 15),
            planned_end_date=date(2026, 6, 30),
            section_codes=["АР"],
        )
    )


async def seed_milestone(
    session,
    stage_id,
    *,
    formulation: str = "Приёмка этапа ПД",
) -> ReleaseStageMilestone:
    repo = SqlAlchemyReleaseStageMilestoneRepository(session)
    return await repo.save(
        ReleaseStageMilestone(
            release_stage_id=stage_id,
            formulation=formulation,
            milestone_type=MilestoneType.ACCEPTANCE,
            planned_date=date(2026, 6, 30),
        )
    )


async def seed_backlog_item(
    session,
    project_id,
    stage_id,
    *,
    formulation: str = "Разработка архитектурных решений",
    hours: str = "120.00",
) -> BacklogItem:
    repo = SqlAlchemyBacklogItemRepository(session)
    return await repo.save(
        BacklogItem(
            project_id=project_id,
            release_stage_id=stage_id,
            formulation=formulation,
            estimate_norm_hours=Decimal(hours),
            priority=2,
            section_code="АР",
            order_index=1,
        )
    )


async def seed_user(session, role: UserRole = UserRole.GIP) -> User:
    user = User(
        id=uuid4(),
        name=f"User {role.value}",
        email=f"{uuid4().hex[:8]}@example.test",
        role=role,
    )
    from backend.src.adapters.db.repositories.user_repo import (
        SqlAlchemyUserRepository,
    )

    return await SqlAlchemyUserRepository(session).save(user)


class FakeSpinePort(SpinePort):
    """Фейковый транспорт: задаёт ответы/исключения по контракту."""

    def __init__(self) -> None:
        self.calls: list[SpineRequest] = []
        self.responses: dict[str, SpineResponse] = {}
        self.default_status = SpineCallStatus.OK
        self.raise_for: dict[str, Exception] = {}

    async def send(self, request: SpineRequest) -> SpineResponse:
        self.calls.append(request)
        contract = request.contract.value
        if contract in self.raise_for:
            raise self.raise_for[contract]
        response = self.responses.get(contract)
        if response is not None:
            return response
        return SpineResponse(
            final_status=self.default_status,
            http_status=200 if self.default_status == SpineCallStatus.OK else None,
            body={"ok": True},
            error=None,
            attempts=[
                SpineAttempt(
                    status=self.default_status,
                    http_status=200
                    if self.default_status == SpineCallStatus.OK
                    else None,
                    duration_ms=3,
                )
            ],
        )


def ok_response() -> SpineResponse:
    return SpineResponse(
        final_status=SpineCallStatus.OK,
        http_status=200,
        body={"ok": True},
        error=None,
        attempts=[
            SpineAttempt(
                status=SpineCallStatus.OK, http_status=200, duration_ms=2
            )
        ],
    )


def failed_response() -> SpineResponse:
    return SpineResponse(
        final_status=SpineCallStatus.FAILED,
        http_status=500,
        body=None,
        error="HTTP 500",
        attempts=[
            SpineAttempt(
                status=SpineCallStatus.FAILED,
                http_status=500,
                duration_ms=2,
                error="HTTP 500",
            )
        ],
    )
