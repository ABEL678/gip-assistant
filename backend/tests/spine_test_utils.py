"""Общие помощники тестов шага 5.2/5.3 (не pytest-модуль).

Реальная БД, savepoint-изоляция; мок-СОД через `httpx.MockTransport`
(в `SpineClient`) — сети нет.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
import pytest

from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.backlog_item_rfi_link_repo import (
    SqlAlchemyBacklogItemRfiLinkRepository,
)
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.repositories.presentation_outcome_repo import (
    SqlAlchemyPresentationOutcomeRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.spine_outbox_repo import (
    SqlAlchemySpineOutboxRepository,
)
from backend.src.adapters.db.repositories.stage_progress_repo import (
    SqlAlchemyStageProgressRepository,
)
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.spine.client import SpineClient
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
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.services.spine_sync_service import SpineSyncService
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
    spine_external_id: str | None = None,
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
            spine_external_id=spine_external_id,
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


# ---------- Шаг 5.3: мок-СОД для pull К3/К4/К5 ----------


class SodMock:
    """Мок СОД: ответы по подстроке пути, журнал запросов, коды ошибок."""

    def __init__(self) -> None:
        self.bodies: dict[str, dict[str, Any]] = {}
        self.status_codes: dict[str, int] = {}
        self.requests: list[httpx.Request] = []

    def _match(self, path: str) -> str | None:
        for key in [*self.bodies, *self.status_codes]:
            if key in path:
                return key
        return None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = self._match(request.url.path)
        if key is None:
            return httpx.Response(404, json={"error": "unknown path"})
        status_code = self.status_codes.get(key, 200)
        if status_code != 200:
            return httpx.Response(status_code, text="sod error")
        return httpx.Response(200, json=self.bodies.get(key, {}))


async def _no_sleep(_: float) -> None:  # pragma: no cover - задержек нет
    return None


class PullBundle:
    """Реальная БД + `SpineSyncService` с мок-СОД через MockTransport."""

    def __init__(self, session, sod: SodMock) -> None:
        self.session = session
        self.sod = sod
        self.spine_port = SpineClient(
            base_url="https://sod.test",
            api_token="test-api-token",
            scopes=None,
            enabled=True,
            max_attempts=1,
            backoff_jitter=0.0,
            transport=httpx.MockTransport(sod),
            sleep=_no_sleep,
        )
        self.stage_repo = SqlAlchemyReleaseStageRepository(session)
        self.milestone_repo = SqlAlchemyReleaseStageMilestoneRepository(session)
        self.project_repo = SqlAlchemyProjectRepository(session)
        self.section_repo = SqlAlchemyProjectSectionRepository(session)
        self.backlog_repo = SqlAlchemyBacklogItemRepository(session)
        self.link_repo = SqlAlchemyExternalIdLinkRepository(session)
        self.log_repo = SqlAlchemySpineCallLogRepository(session)
        self.task_repo = SqlAlchemyTaskRepository(session)
        self.decision_repo = SqlAlchemyDecisionRepository(session)
        self.progress_repo = SqlAlchemyStageProgressRepository(session)
        self.outcome_repo = SqlAlchemyPresentationOutcomeRepository(session)
        self.rfi_link_repo = SqlAlchemyBacklogItemRfiLinkRepository(session)
        self.outbox_repo = SqlAlchemySpineOutboxRepository(session)
        self.call_service = SpineCallService(
            port=self.spine_port, log_repo=self.log_repo
        )
        self.outbox_service = SpineOutboxService(
            outbox_repo=self.outbox_repo,
            link_repo=self.link_repo,
            decision_repo=SqlAlchemyManagementDecisionRepository(session),
            plan_repo=SqlAlchemyImplementationPlanRepository(session),
            call_service=self.call_service,
        )
        self.sync = SpineSyncService(
            stage_repo=self.stage_repo,
            milestone_repo=self.milestone_repo,
            project_repo=self.project_repo,
            backlog_repo=self.backlog_repo,
            link_repo=self.link_repo,
            log_repo=self.log_repo,
            user_repo=None,
            call_service=self.call_service,
            outbox_service=self.outbox_service,
            resolver=None,
            stage_progress_repo=self.progress_repo,
            presentation_outcome_repo=self.outcome_repo,
            task_repo=self.task_repo,
            decision_repo=self.decision_repo,
            section_repo=self.section_repo,
        )


def make_pull_bundle(session, sod: SodMock) -> PullBundle:
    """Собрать pull-контекст с мок-СОД."""
    return PullBundle(session, sod)


def k0_sections_body(
    project_code: str,
    *,
    schema: str = "k0-sections-v1",
    object_type: str | None = "residential",
    object_type_source: str | None = None,
    project_stage: str = "P",
    preset_key: str = "P:residential",
    sections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Конверт снимка К0-a (состав разделов проекта, §3.1).

    `object_type=None` даёт `"object_type": null`; чтобы проверить **отсутствие**
    поля, ключ удаляется в самом тесте (`del body["object_type"]`) — это
    отдельный случай контракта (§3.1), который не сводится к `null`.
    `object_type_source` (§3.1, ред. 2.5): `"sod"`/`"gip"`/`None`; по умолчанию
    `null` — «признак не сообщён», чтобы прежние тесты не меняли поведение.
    """
    return {
        "schema_version": schema,
        "project_code": project_code,
        "project_stage": project_stage,
        "object_type": object_type,
        "object_type_source": object_type_source,
        "preset_key": preset_key,
        "payload_version": "k0-sections-v1.abc123abc123",
        "generated_at": "2026-05-01T10:00:00+00:00",
        "sections": sections
        if sections is not None
        else [
            {
                "code": "ПЗ",
                "name": "Пояснительная записка",
                "order": 1,
                "state": "active",
                "origin": "preset",
                "canonical_mark": None,
                "payload_version": "k0-sections-v1.aaa111aaa111",
                "updated_at": "2026-05-01T09:00:00+00:00",
            },
            {
                "code": "АР",
                "name": "Архитектурные решения",
                "order": 2,
                "state": "active",
                "origin": "preset",
                "canonical_mark": "АР",
                "payload_version": "k0-sections-v1.bbb222bbb222",
                "updated_at": "2026-05-01T09:00:00+00:00",
            },
        ],
    }


def k0_preset_body(
    *,
    schema: str = "k0-preset-v1",
    stage: str = "P",
    object_type: str = "linear",
    template: str = "PD_87",
    sections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Конверт пресета-образца К0-b (§3.3)."""
    return {
        "schema_version": schema,
        "preset_key": f"{stage}:{object_type}",
        "stage": stage,
        "object_type": object_type,
        "template": template,
        "payload_version": "k0-preset-v1.abc123abc123",
        "generated_at": "2026-05-01T10:00:00+00:00",
        "sections": sections
        if sections is not None
        else [
            {
                "code": "ПЗ",
                "name": "Пояснительная записка",
                "order": 1,
                "parent_code": None,
                "canonical_mark": None,
                "note": None,
            },
            {
                "code": "ТХ",
                "name": "Технологические решения",
                "order": 2,
                "parent_code": None,
                "canonical_mark": "ТХ",
                "note": (
                    "разрабатывается при наличии требования в задании "
                    "на проектирование"
                ),
            },
        ],
    }


def k3_body(
    project_code: str,
    stage_external_id: str,
    *,
    schema: str = "k3-sets-v1",
    increments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": schema,
        "project_code": project_code,
        "release_stage_external_id": stage_external_id,
        "notified_by_owner": False,
        "increments": increments
        if increments is not None
        else [
            {
                "external_id": "INC-1",
                "status": "accepted",
                "status_changed_at": "2026-05-01T10:00:00+00:00",
                "backlog_item_external_ids": ["BI-1"],
            }
        ],
    }


def k4_body(
    project_code: str,
    stage_external_id: str,
    *,
    schema: str = "k4-speed-v1",
    norm_hours_accepted: str = "120.50",
) -> dict[str, Any]:
    return {
        "schema_version": schema,
        "project_code": project_code,
        "release_stage_external_id": stage_external_id,
        "notified_by_owner": False,
        "forecast": {
            "acceptance_date": "2026-07-15",
            "generated_at": "2026-06-01T08:00:00+00:00",
        },
        "burnup": [
            {
                "section_code": "АР",
                "accepted_norm_hours": norm_hours_accepted,
                "total_norm_hours": "200.00",
            }
        ],
        "increments": [
            {"external_id": "INC-1", "norm_hours_accepted": norm_hours_accepted}
        ],
        "norm_hours_accepted": norm_hours_accepted,
        "norm_hours_total": "200.00",
        "plan_deviation_norm_hours": "-10.00",
        "plan_deviation_days": -2,
    }


def k5_body(
    project_code: str,
    stage_external_id: str,
    *,
    schema: str = "k5-presentations-v1",
    presentations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": schema,
        "project_code": project_code,
        "release_stage_external_id": stage_external_id,
        "notified_by_owner": False,
        "presentations": presentations
        if presentations is not None
        else [
            {
                "external_id": "PR-1",
                "increment_external_id": "INC-1",
                "backlog_item_external_ids": ["BI-1"],
                "outcome": "accepted_with_remarks",
                "presented_at": "2026-05-05T10:00:00+00:00",
                "remarks": [
                    {
                        "external_id": "RM-1",
                        "formulation": "Уточнить узел А",
                        "severity": "blocking",
                        "section_code": "АР",
                        "due_date": "2026-05-20",
                    }
                ],
            }
        ],
    }
