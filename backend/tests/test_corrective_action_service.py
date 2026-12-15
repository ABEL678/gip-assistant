"""Тесты CorrectiveActionService (пакет 2 методик, DOMAIN §6.2).

Проверяется PDCA «Act»: создание действия с одним якорем (корневая причина
или релиз-этап), утверждение создаёт **черновик** `Goal` (состояние `PLAN`)
или `Task` (статус `NOT_STARTED`) в том же проекте и связывает его, повторное
утверждение запрещено, недопустимые переходы состояний отвергаются.
"""

from uuid import uuid4

import pytest

from backend.src.domain.entities.corrective_action import (
    CorrectiveAction,
    CorrectiveActionInvariantError,
)
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.root_cause import RootCauseNode
from backend.src.domain.services.corrective_action_service import (
    CorrectiveActionNotFoundError,
    CorrectiveActionService,
)
from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    CorrectiveActionState,
    GoalState,
    StageType,
    TaskStatus,
)
from backend.tests.test_root_cause_service import _RootCauseRepo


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


class _GoalRepo:
    def __init__(self):
        self.saved = []

    async def save(self, goal):
        self.saved.append(goal)
        return goal


class _TaskRepo:
    def __init__(self):
        self.saved = []

    async def save(self, task):
        self.saved.append(task)
        return task


class _StageRepo:
    def __init__(self, stages=()):
        self.stages = {item.id: item for item in stages}

    async def get(self, stage_id):
        return self.stages.get(stage_id)


def _stage(project_id):
    return ReleaseStage(project_id=project_id, name="Этап", stage=StageType.PD)


def _root_node(project_id, *, is_root_cause=True):
    return RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=uuid4(),
        source_key="R-1",
        text="корневая причина",
        is_root_cause=is_root_cause,
    )


def _service(*, actions=(), nodes=(), stages=()):
    action_repo = _ActionRepo(actions)
    goal_repo = _GoalRepo()
    task_repo = _TaskRepo()
    service = CorrectiveActionService(
        action_repo=action_repo,
        root_cause_repo=_RootCauseRepo(nodes),
        release_stage_repo=_StageRepo(stages),
        goal_repo=goal_repo,
        task_repo=task_repo,
    )
    return service, action_repo, goal_repo, task_repo


# ---------- создание ----------


@pytest.mark.asyncio
async def test_create_action_for_root_cause():
    project_id = uuid4()
    node = _root_node(project_id)
    service, repo, _goals, _tasks = _service(nodes=[node])

    action = await service.create(
        project_id, "  ввести контроль  ", root_cause_node_id=node.id
    )

    assert action.state == CorrectiveActionState.PROPOSED
    assert action.formulation == "ввести контроль"
    assert action.root_cause_node_id == node.id
    assert action.release_stage_id is None
    assert repo.saved == [action]


@pytest.mark.asyncio
async def test_create_action_for_release_stage():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, _goals, _tasks = _service(stages=[stage])

    action = await service.create(
        project_id, "пересобрать цикл", release_stage_id=stage.id
    )
    assert action.release_stage_id == stage.id
    assert action.root_cause_node_id is None


@pytest.mark.asyncio
async def test_create_action_rejects_bad_anchor():
    project_id = uuid4()
    node = _root_node(project_id)
    foreign_node = _root_node(uuid4())
    not_root = _root_node(project_id, is_root_cause=False)
    stage = _stage(project_id)
    foreign_stage = _stage(uuid4())
    service, repo, _goals, _tasks = _service(
        nodes=[node, foreign_node, not_root], stages=[stage, foreign_stage]
    )

    with pytest.raises(CorrectiveActionInvariantError, match="якорь"):
        await service.create(project_id, "без якоря")
    with pytest.raises(CorrectiveActionInvariantError, match="якорь"):
        await service.create(
            project_id,
            "два якоря",
            root_cause_node_id=node.id,
            release_stage_id=stage.id,
        )
    with pytest.raises(CorrectiveActionInvariantError, match="не найден"):
        await service.create(
            project_id, "чужой узел", root_cause_node_id=uuid4()
        )
    with pytest.raises(CorrectiveActionInvariantError, match="проект"):
        await service.create(
            project_id, "узел чужого проекта", root_cause_node_id=foreign_node.id
        )
    with pytest.raises(CorrectiveActionInvariantError, match="проект"):
        await service.create(
            project_id, "этап чужого проекта", release_stage_id=foreign_stage.id
        )
    with pytest.raises(CorrectiveActionInvariantError, match="корневой"):
        await service.create(
            project_id, "узел не корень", root_cause_node_id=not_root.id
        )
    assert repo.saved == []


@pytest.mark.asyncio
async def test_create_action_rejects_empty_formulation():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, _goals, _tasks = _service(stages=[stage])
    with pytest.raises(CorrectiveActionInvariantError, match="пустой"):
        await service.create(project_id, "  ", release_stage_id=stage.id)


# ---------- approve ----------


@pytest.mark.asyncio
async def test_approve_creates_goal_draft_and_links_it():
    project_id = uuid4()
    stage = _stage(project_id)
    service, repo, goals, tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "ввести входной контроль", release_stage_id=stage.id
    )

    approved = await service.approve(action.id, "goal")

    assert approved.state == CorrectiveActionState.APPROVED
    assert approved.linked_goal_id == goals.saved[0].id
    assert approved.linked_task_id is None
    assert len(goals.saved) == 1
    goal = goals.saved[0]
    assert goal.project_id == project_id
    assert goal.formulation == "ввести входной контроль"
    assert goal.state == GoalState.PLAN
    assert tasks.saved == []


@pytest.mark.asyncio
async def test_approve_creates_task_draft_and_links_it():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, goals, tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "проверить ведомость", release_stage_id=stage.id
    )

    approved = await service.approve(action.id, "task")

    assert approved.state == CorrectiveActionState.APPROVED
    assert approved.linked_task_id == tasks.saved[0].id
    assert approved.linked_goal_id is None
    assert len(tasks.saved) == 1
    task = tasks.saved[0]
    assert task.project_id == project_id
    assert task.title == "проверить ведомость"
    assert task.status == TaskStatus.NOT_STARTED
    assert task.source == "corrective_action"
    assert goals.saved == []


@pytest.mark.asyncio
async def test_repeat_approve_is_forbidden():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, goals, _tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "действие", release_stage_id=stage.id
    )

    await service.approve(action.id, "goal")
    with pytest.raises(CorrectiveActionInvariantError, match="переход"):
        await service.approve(action.id, "goal")
    with pytest.raises(CorrectiveActionInvariantError, match="переход"):
        await service.approve(action.id, "task")
    assert len(goals.saved) == 1


@pytest.mark.asyncio
async def test_approve_rejects_invalid_target():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, _goals, _tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "действие", release_stage_id=stage.id
    )

    with pytest.raises(CorrectiveActionInvariantError, match="'goal' или 'task'"):
        await service.approve(action.id, "decision")


@pytest.mark.asyncio
async def test_approve_rejected_or_done_action_is_forbidden():
    project_id = uuid4()
    stage = _stage(project_id)
    rejected = CorrectiveAction(
        project_id=project_id,
        formulation="отклонённое",
        release_stage_id=stage.id,
        state=CorrectiveActionState.REJECTED,
    )
    done = CorrectiveAction(
        project_id=project_id,
        formulation="выполненное",
        release_stage_id=stage.id,
        state=CorrectiveActionState.DONE,
    )
    service, _repo, goals, _tasks = _service(
        actions=[rejected, done], stages=[stage]
    )

    for action in (rejected, done):
        with pytest.raises(CorrectiveActionInvariantError, match="переход"):
            await service.approve(action.id, "goal")
    assert goals.saved == []


@pytest.mark.asyncio
async def test_approve_unknown_action_raises_not_found():
    service, _repo, _goals, _tasks = _service()
    with pytest.raises(CorrectiveActionNotFoundError):
        await service.approve(uuid4(), "goal")


# ---------- reject / complete ----------


@pytest.mark.asyncio
async def test_reject_proposed_action():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, _goals, _tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "действие", release_stage_id=stage.id
    )

    rejected = await service.reject(action.id)
    assert rejected.state == CorrectiveActionState.REJECTED

    with pytest.raises(CorrectiveActionInvariantError, match="переход"):
        await service.reject(action.id)


@pytest.mark.asyncio
async def test_complete_requires_approved_state():
    project_id = uuid4()
    stage = _stage(project_id)
    service, _repo, _goals, _tasks = _service(stages=[stage])
    action = await service.create(
        project_id, "действие", release_stage_id=stage.id
    )

    with pytest.raises(CorrectiveActionInvariantError, match="переход"):
        await service.complete(action.id)

    await service.approve(action.id, "task")
    done = await service.complete(action.id)
    assert done.state == CorrectiveActionState.DONE

    with pytest.raises(CorrectiveActionInvariantError, match="переход"):
        await service.complete(action.id)


@pytest.mark.asyncio
async def test_list_actions_filters_by_project():
    project_id = uuid4()
    stage = _stage(project_id)
    owned = CorrectiveAction(
        project_id=project_id,
        formulation="своё",
        release_stage_id=stage.id,
    )
    alien = CorrectiveAction(
        project_id=uuid4(),
        formulation="чужое",
        release_stage_id=uuid4(),
    )
    service, _repo, _goals, _tasks = _service(actions=[owned, alien])

    actions = await service.list_actions(project_id)
    assert [item.id for item in actions] == [owned.id]
