"""Тесты маршрутов дерева причин, корректирующих действий и разбора цикла.

FastAPI 0.143 + middleware несовместимы с sync `TestClient`, поэтому —
`httpx.AsyncClient` + `ASGITransport` и отдельное приложение из роутеров
`root_causes` + `release_stages` (образец — `test_tasks_roles_routes.py`).

Гварды **живые**: `enforce_ownership` и `require_permission` не глушатся.
Подменяются только актор, сессия, репозитории, которые читает гвард, и
доменные сервисы (собраны из тех же фейковых репозиториев, не заглушки).
Проверяются 404 на чужое/несуществующее (общее тело `NOT_FOUND_DETAIL`),
422 на нарушенный инвариант и сборка «Check» разбора цикла.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.api.routes.release_stages import router as stages_router
from backend.src.adapters.api.routes.root_causes import router as root_causes_router
from backend.src.domain.entities.corrective_action import CorrectiveAction
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.root_cause import RootCauseNode
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.user import User
from backend.src.domain.services.corrective_action_service import (
    CorrectiveActionService,
)
from backend.src.domain.services.cycle_review_service import CycleReviewService
from backend.src.domain.services.root_cause_service import RootCauseService
from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    CorrectiveActionState,
    GoalState,
    PresentationOutcomeStatus,
    ProjectMemberRole,
    SpineContract,
    StageType,
    TaskStatus,
    UserRole,
)


class _RootCauseRepo:
    def __init__(self, nodes=()):
        self.nodes = {node.id: node for node in nodes}
        self.saved = []

    async def get_by_id(self, node_id):
        return self.nodes.get(node_id)

    async def list_by_source(
        self, project_id, source_type, source_id, source_key=None
    ):
        rows = [
            node
            for node in self.nodes.values()
            if node.project_id == project_id
            and node.source_type == source_type
            and node.source_id == source_id
            and node.source_key == source_key
        ]
        rows.sort(key=lambda node: node.depth)
        return rows

    async def list_by_project(self, project_id):
        return [
            node for node in self.nodes.values() if node.project_id == project_id
        ]

    async def save(self, node):
        self.nodes[node.id] = node
        self.saved.append(node)
        return node


class _ActionRepo:
    def __init__(self, actions=()):
        self.actions = {item.id: item for item in actions}
        self.saved = []

    async def get_by_id(self, action_id):
        return self.actions.get(action_id)

    async def list_by_project(self, project_id):
        return [
            item
            for item in self.actions.values()
            if item.project_id == project_id
        ]

    async def list_by_release_stage(self, release_stage_id):
        return [
            item
            for item in self.actions.values()
            if item.release_stage_id == release_stage_id
        ]

    async def list_by_root_cause(self, node_id):
        return [
            item
            for item in self.actions.values()
            if item.root_cause_node_id == node_id
        ]

    async def save(self, action):
        self.actions[action.id] = action
        self.saved.append(action)
        return action


class _OutcomeRepo:
    def __init__(self, outcomes=()):
        self.outcomes = {item.id: item for item in outcomes}

    async def get_by_id(self, outcome_id):
        return self.outcomes.get(outcome_id)

    async def list_by_stage(self, release_stage_id):
        return [
            item
            for item in self.outcomes.values()
            if item.release_stage_id == release_stage_id
        ]


class _StageRepo:
    def __init__(self, stages=()):
        self.stages = {item.id: item for item in stages}

    async def get(self, stage_id):
        return self.stages.get(stage_id)


class _ProgressRepo:
    def __init__(self, rows=()):
        self.rows = list(rows)

    async def list_by_stage(self, release_stage_id, *, contract=None):
        return [
            row
            for row in self.rows
            if row.release_stage_id == release_stage_id
            and (contract is None or row.contract == contract)
        ]


class _SaveRepo:
    """Фейк репозитория с одним `save` (Goal/Task/StopFlag/Revision/Document)."""

    def __init__(self):
        self.saved = []

    async def save(self, item):
        self.saved.append(item)
        return item


class _ByIdRepo:
    def __init__(self, items=()):
        self.items = {item.id: item for item in items}

    async def get_by_id(self, item_id):
        return self.items.get(item_id)


async def _empty_session():
    yield None


def _project(project_id):
    now = datetime.now(UTC)
    return Project(
        id=project_id,
        name="Проект",
        code="P-2",
        owner_user_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def _actor():
    return User(name="gip", role=UserRole.GIP)


def _stage(project_id):
    return ReleaseStage(project_id=project_id, name="Этап", stage=StageType.PD)


def _outcome(stage_id, *, remarks=()):
    return PresentationOutcome(
        release_stage_id=stage_id,
        external_id="PR-1",
        outcome=PresentationOutcomeStatus.REJECTED,
        payload_version="k5.test",
        remarks=list(remarks),
    )


class _Ctx:
    """Фейки и собранные поверх них сервисы одного теста."""

    def __init__(self, *, member=True, nodes=(), actions=(), extra_outcomes=()):
        self.project_id = uuid4()
        self.project = _project(self.project_id)
        self.stage = _stage(self.project_id)
        self.outcome = _outcome(
            self.stage.id,
            remarks=[
                {"external_id": "R-1", "severity": "major"},
                {"external_id": "R-2", "severity": "minor"},
            ],
        )
        self.nodes = list(nodes)
        self.node_repo = _RootCauseRepo(self.nodes)
        self.action_repo = _ActionRepo(actions)
        self.outcome_repo = _OutcomeRepo([self.outcome, *extra_outcomes])
        self.stage_repo = _StageRepo([self.stage])
        self.progress_repo = _ProgressRepo()
        self.goal_repo = _SaveRepo()
        self.task_repo = _SaveRepo()
        self.actor = _actor()
        self.member = member
        self.root_cause_service = RootCauseService(
            root_cause_repo=self.node_repo,
            presentation_outcome_repo=self.outcome_repo,
            release_stage_repo=self.stage_repo,
            stop_flag_repo=_ByIdRepo(),
            revision_repo=_ByIdRepo(),
            document_repo=_ByIdRepo(),
            task_repo=_ByIdRepo(),
        )
        self.action_service = CorrectiveActionService(
            action_repo=self.action_repo,
            root_cause_repo=self.node_repo,
            release_stage_repo=self.stage_repo,
            goal_repo=self.goal_repo,
            task_repo=self.task_repo,
        )
        self.review_service = CycleReviewService(
            stage_repo=self.stage_repo,
            progress_repo=self.progress_repo,
            outcome_repo=self.outcome_repo,
            action_repo=self.action_repo,
        )

    def app(self) -> FastAPI:
        project = self.project
        actor = self.actor
        membership = (
            ProjectMember(
                project_id=self.project_id,
                user_id=actor.id,
                role_in_project=ProjectMemberRole.GIP,
            )
            if self.member
            else None
        )
        app = FastAPI()
        app.include_router(root_causes_router)
        app.include_router(stages_router)
        app.dependency_overrides[get_current_user] = lambda: actor
        app.dependency_overrides[deps.get_db_session] = _empty_session
        app.dependency_overrides[deps.get_root_cause_service] = (
            lambda: self.root_cause_service
        )
        app.dependency_overrides[deps.get_corrective_action_service] = (
            lambda: self.action_service
        )
        app.dependency_overrides[deps.get_cycle_review_service] = (
            lambda: self.review_service
        )
        app.dependency_overrides[deps.get_root_cause_repo] = (
            lambda: self.node_repo
        )
        app.dependency_overrides[deps.get_corrective_action_repo] = (
            lambda: self.action_repo
        )
        app.dependency_overrides[deps.get_release_stage_repo] = (
            lambda: self.stage_repo
        )
        app.dependency_overrides[deps.get_project_repo] = lambda: _ByIdRepo(
            [project]
        )
        app.dependency_overrides[deps.get_project_member_repo] = (
            lambda: _MemberRepo(membership)
        )
        return app


class _MemberRepo:
    def __init__(self, membership):
        self.membership = membership

    async def get_by_project_and_user(self, project_id, user_id):
        return self.membership


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _node(ctx, *, text="причина", source_key="R-1", parent=None, is_root=False):
    return RootCauseNode(
        project_id=ctx.project_id,
        source_type=CauseSourceType.REMARK,
        source_id=ctx.outcome.id,
        source_key=source_key,
        text=text,
        parent_id=parent.id if parent is not None else None,
        depth=parent.depth + 1 if parent is not None else 0,
        is_root_cause=is_root,
    )


# ---------- дерево причин ----------


@pytest.mark.asyncio
async def test_list_root_causes_returns_tree():
    ctx = _Ctx()
    node = _node(ctx)
    ctx.node_repo.nodes[node.id] = node
    app = ctx.app()

    async with _client(app) as client:
        response = await client.get(
            f"/api/projects/{ctx.project_id}/root-causes",
            params={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
                "source_key": "R-1",
            },
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source_key"] == "R-1"
    assert [item["id"] for item in body["nodes"]] == [str(node.id)]
    assert body["nodes"][0]["depth"] == 0


@pytest.mark.asyncio
async def test_create_root_cause_201():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
                "source_key": "R-1",
                "text": "  не проверена ведомость  ",
                "category": "процесс",
            },
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["text"] == "не проверена ведомость"
    assert body["depth"] == 0
    assert body["is_root_cause"] is False
    assert body["created_by"] == str(ctx.actor.id)
    assert len(ctx.node_repo.saved) == 1


@pytest.mark.asyncio
async def test_create_root_cause_422_on_unknown_source():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "remark",
                "source_id": str(uuid4()),
                "source_key": "R-1",
                "text": "причина",
            },
        )

    assert response.status_code == 422, response.text
    assert "протокол" in response.json()["detail"]
    assert ctx.node_repo.saved == []


@pytest.mark.asyncio
async def test_create_root_cause_422_on_parent_from_other_source():
    ctx = _Ctx()
    parent = _node(ctx, text="родитель", source_key="R-1")
    ctx.node_repo.nodes[parent.id] = parent
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
                "source_key": "R-2",
                "parent_id": str(parent.id),
                "text": "чужое дерево",
            },
        )

    assert response.status_code == 422, response.text
    assert "факт" in response.json()["detail"]
    assert len(ctx.node_repo.saved) == 0


@pytest.mark.asyncio
async def test_create_root_cause_422_when_parent_is_root_cause():
    """У корневой причины не может быть дочерних причин → 422 (MF-1)."""
    ctx = _Ctx()
    parent = _node(ctx, text="корневая причина", is_root=True)
    ctx.node_repo.nodes[parent.id] = parent
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
                "source_key": "R-1",
                "parent_id": str(parent.id),
                "text": "продолжение «почему»",
            },
        )

    assert response.status_code == 422, response.text
    assert "дочерних причин" in response.json()["detail"]
    assert ctx.node_repo.saved == []
    assert parent.is_root_cause is True


@pytest.mark.asyncio
async def test_create_root_cause_422_when_source_key_given_for_stop_flag():
    """Ключ замечания допустим только для `remark` → 422 (m-2)."""
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "stop_flag",
                "source_id": str(uuid4()),
                "source_key": "K-1",
                "text": "причина",
            },
        )

    assert response.status_code == 422, response.text
    assert "только для замечания" in response.json()["detail"]
    assert ctx.node_repo.saved == []


@pytest.mark.asyncio
async def test_mark_root_cause_unmarks_previous():
    ctx = _Ctx()
    first = _node(ctx, text="первая")
    second = _node(ctx, text="вторая")
    ctx.node_repo.nodes[first.id] = first
    ctx.node_repo.nodes[second.id] = second
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(f"/api/root-causes/{first.id}/mark-root")
        assert response.status_code == 200, response.text
        assert response.json()["nodes"][0]["is_root_cause"] is True

        response = await client.post(f"/api/root-causes/{second.id}/mark-root")

    assert response.status_code == 200, response.text
    flags = {item["id"]: item["is_root_cause"] for item in response.json()["nodes"]}
    assert flags == {str(first.id): False, str(second.id): True}


@pytest.mark.asyncio
async def test_mark_root_cause_422_for_non_leaf():
    ctx = _Ctx()
    parent = _node(ctx, text="родитель")
    child = _node(ctx, text="ребёнок", parent=parent)
    ctx.node_repo.nodes[parent.id] = parent
    ctx.node_repo.nodes[child.id] = child
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(f"/api/root-causes/{parent.id}/mark-root")

    assert response.status_code == 422, response.text
    assert "лист" in response.json()["detail"]
    assert parent.is_root_cause is False


@pytest.mark.asyncio
async def test_mark_root_cause_404_for_unknown_node():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(f"/api/root-causes/{uuid4()}/mark-root")

    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL


# ---------- изоляция проекта (живой гвард) ----------


@pytest.mark.asyncio
async def test_foreign_project_is_404_for_tree_and_actions():
    ctx = _Ctx(member=False)
    app = ctx.app()
    node = _node(ctx)
    ctx.node_repo.nodes[node.id] = node

    async with _client(app) as client:
        get_tree = await client.get(
            f"/api/projects/{ctx.project_id}/root-causes",
            params={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
            },
        )
        post_node = await client.post(
            f"/api/projects/{ctx.project_id}/root-causes",
            json={
                "source_type": "remark",
                "source_id": str(ctx.outcome.id),
                "source_key": "R-1",
                "text": "чужая причина",
            },
        )
        get_actions = await client.get(
            f"/api/projects/{ctx.project_id}/corrective-actions"
        )

    for response in (get_tree, post_node, get_actions):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL
    assert ctx.node_repo.saved == []


# ---------- корректирующие действия ----------


@pytest.mark.asyncio
async def test_create_and_approve_action_creates_goal():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        created = await client.post(
            f"/api/projects/{ctx.project_id}/corrective-actions",
            json={
                "release_stage_id": str(ctx.stage.id),
                "formulation": "ввести входной контроль",
            },
        )
        assert created.status_code == 201, created.text
        action_id = created.json()["id"]

        approved = await client.post(
            f"/api/corrective-actions/{action_id}/approve",
            json={"target": "goal"},
        )

    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["state"] == CorrectiveActionState.APPROVED.value
    assert body["linked_goal_id"] == str(ctx.goal_repo.saved[0].id)
    assert body["linked_task_id"] is None
    goal = ctx.goal_repo.saved[0]
    assert goal.project_id == ctx.project_id
    assert goal.state == GoalState.PLAN
    assert goal.formulation == "ввести входной контроль"


@pytest.mark.asyncio
async def test_approve_action_as_task_creates_task_draft():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        created = await client.post(
            f"/api/projects/{ctx.project_id}/corrective-actions",
            json={
                "release_stage_id": str(ctx.stage.id),
                "formulation": "проверить ведомость",
            },
        )
        action_id = created.json()["id"]
        approved = await client.post(
            f"/api/corrective-actions/{action_id}/approve",
            json={"target": "task"},
        )

    assert approved.status_code == 200, approved.text
    assert approved.json()["linked_task_id"] == str(ctx.task_repo.saved[0].id)
    task = ctx.task_repo.saved[0]
    assert task.status == TaskStatus.NOT_STARTED
    assert task.source == "corrective_action"


@pytest.mark.asyncio
async def test_repeat_approve_is_422():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        created = await client.post(
            f"/api/projects/{ctx.project_id}/corrective-actions",
            json={
                "release_stage_id": str(ctx.stage.id),
                "formulation": "действие",
            },
        )
        action_id = created.json()["id"]
        first = await client.post(
            f"/api/corrective-actions/{action_id}/approve",
            json={"target": "goal"},
        )
        second = await client.post(
            f"/api/corrective-actions/{action_id}/approve",
            json={"target": "goal"},
        )

    assert first.status_code == 200, first.text
    assert second.status_code == 422, second.text
    assert "переход" in second.json()["detail"]
    assert len(ctx.goal_repo.saved) == 1


@pytest.mark.asyncio
async def test_approve_unknown_action_is_404():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/corrective-actions/{uuid4()}/approve",
            json={"target": "goal"},
        )

    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_action_of_foreign_project_is_404():
    ctx = _Ctx()
    foreign = CorrectiveAction(
        project_id=uuid4(),
        formulation="чужое действие",
        release_stage_id=uuid4(),
    )
    ctx.action_repo.actions[foreign.id] = foreign
    app = ctx.app()

    async with _client(app) as client:
        response = await client.post(
            f"/api/corrective-actions/{foreign.id}/reject"
        )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL
    assert ctx.action_repo.saved == []


@pytest.mark.asyncio
async def test_reject_and_complete_transitions():
    ctx = _Ctx()
    app = ctx.app()

    async with _client(app) as client:
        created = await client.post(
            f"/api/projects/{ctx.project_id}/corrective-actions",
            json={
                "release_stage_id": str(ctx.stage.id),
                "formulation": "действие",
            },
        )
        action_id = created.json()["id"]

        early = await client.post(
            f"/api/corrective-actions/{action_id}/complete"
        )
        assert early.status_code == 422, early.text

        approved = await client.post(
            f"/api/corrective-actions/{action_id}/approve",
            json={"target": "task"},
        )
        assert approved.status_code == 200, approved.text

        done = await client.post(f"/api/corrective-actions/{action_id}/complete")
        assert done.status_code == 200, done.text
        assert done.json()["state"] == CorrectiveActionState.DONE.value

        rejected = await client.post(
            f"/api/corrective-actions/{action_id}/reject"
        )

    assert rejected.status_code == 422, rejected.text


# ---------- разбор цикла ----------


@pytest.mark.asyncio
async def test_cycle_review_returns_facts_and_actions():
    ctx = _Ctx()
    ctx.progress_repo.rows = [
        StageProgress(
            release_stage_id=ctx.stage.id,
            contract=SpineContract.K4,
            external_id="STAGE-1",
            payload_version="k4.test",
            norm_hours_accepted=Decimal("12"),
            norm_hours_total=Decimal("48"),
            plan_deviation_norm_hours=Decimal("4"),
            plan_deviation_days=5,
            forecast_acceptance_date=date(2027, 1, 15),
            burnup=[{"section_code": "КР", "accepted": 12, "total": 48}],
            received_at=datetime(2026, 12, 17, tzinfo=UTC),
        ),
        StageProgress(
            release_stage_id=ctx.stage.id,
            contract=SpineContract.K3,
            external_id="STAGE-1",
            payload_version="k3.cov.test",
            coverage_applied=True,
            section_scope=["КР", "ОВ"],
            uncovered_sections=["ОВ"],
            out_of_scope_waves=1,
            received_at=datetime(2026, 12, 16, tzinfo=UTC),
        ),
    ]
    action = CorrectiveAction(
        project_id=ctx.project_id,
        formulation="ввести контроль",
        release_stage_id=ctx.stage.id,
    )
    ctx.action_repo.actions[action.id] = action
    app = ctx.app()

    async with _client(app) as client:
        response = await client.get(
            f"/api/release-stages/{ctx.stage.id}/cycle-review"
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["k4"]["norm_hours_accepted"] == "12"
    assert body["k4"]["norm_hours_total"] == "48"
    assert body["k4"]["plan_deviation_days"] == 5
    assert body["k4"]["forecast_acceptance_date"] == "2027-01-15"
    assert body["k4"]["burnup"][0]["section_code"] == "КР"
    assert body["coverage"]["coverage_applied"] is True
    assert body["coverage"]["section_scope"] == ["КР", "ОВ"]
    assert body["coverage"]["uncovered_sections"] == ["ОВ"]
    assert body["outcomes"]["total"] == 1
    assert body["outcomes"]["rejected"] == 1
    assert body["outcomes"]["remarks_by_severity"] == {
        "major": 1,
        "minor": 1,
    }
    assert [item["id"] for item in body["corrective_actions"]] == [str(action.id)]
    assert body["diagnostics"] == []


@pytest.mark.asyncio
async def test_cycle_review_without_data_is_blanks_and_diagnostics():
    ctx = _Ctx(extra_outcomes=[])
    ctx.outcome_repo.outcomes.clear()
    app = ctx.app()

    async with _client(app) as client:
        response = await client.get(
            f"/api/release-stages/{ctx.stage.id}/cycle-review"
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["k4"] is None
    assert body["coverage"] is None
    assert body["outcomes"]["total"] == 0
    assert body["corrective_actions"] == []
    assert len(body["diagnostics"]) == 3


@pytest.mark.asyncio
async def test_cycle_review_404_for_unknown_and_foreign_stage():
    ctx = _Ctx()
    foreign_stage = _stage(uuid4())
    ctx.stage_repo.stages[foreign_stage.id] = foreign_stage
    app = ctx.app()

    async with _client(app) as client:
        unknown = await client.get(f"/api/release-stages/{uuid4()}/cycle-review")
        foreign = await client.get(
            f"/api/release-stages/{foreign_stage.id}/cycle-review"
        )

    for response in (unknown, foreign):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL
