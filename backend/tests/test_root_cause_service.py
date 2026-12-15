"""Тесты RootCauseService (пакет 2 методик, DOMAIN §6.1).

Порты подменены фейками в памяти: проверяются правила сервиса — проверка
факта-источника (замечание/отклонённое предъявление → протокол → этап →
проект; стоп-сигнал → ревизия → документ → проект; просроченная задача),
глубина дерева, лист и единственность корневой причины.
"""

from datetime import date, timedelta
from uuid import uuid4

import pytest

from backend.src.domain.entities.document import Document
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.revision import Revision
from backend.src.domain.entities.root_cause import (
    ROOT_CAUSE_MAX_DEPTH,
    RootCauseInvariantError,
    RootCauseNode,
)
from backend.src.domain.entities.stop_flag import StopFlag
from backend.src.domain.entities.task import Task
from backend.src.domain.services.root_cause_service import (
    RootCauseNotFoundError,
    RootCauseService,
)
from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    PresentationOutcomeStatus,
    StageType,
    TaskStatus,
)


class _RootCauseRepo:
    """Фейк порта узлов дерева (в памяти)."""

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


class _OutcomeRepo:
    def __init__(self, outcomes=()):
        self.outcomes = {item.id: item for item in outcomes}

    async def get_by_id(self, outcome_id):
        return self.outcomes.get(outcome_id)


class _StageRepo:
    def __init__(self, stages=()):
        self.stages = {item.id: item for item in stages}

    async def get(self, stage_id):
        return self.stages.get(stage_id)


class _ByIdRepo:
    """Фейк репозитория с единственным чтением по id."""

    def __init__(self, items=()):
        self.items = {item.id: item for item in items}

    async def get_by_id(self, item_id):
        return self.items.get(item_id)


def _stage(project_id):
    return ReleaseStage(project_id=project_id, name="Этап", stage=StageType.PD)


def _outcome(stage_id, *, outcome, remarks=()):
    return PresentationOutcome(
        release_stage_id=stage_id,
        external_id="PR-1",
        outcome=outcome,
        payload_version="k5.test",
        remarks=list(remarks),
    )


def _task(project_id, *, deadline=None, status=TaskStatus.NOT_STARTED):
    return Task(
        project_id=project_id, title="Задача", deadline=deadline, status=status
    )


def _service(
    *,
    nodes=(),
    outcomes=(),
    stages=(),
    stop_flags=(),
    revisions=(),
    documents=(),
    tasks=(),
):
    repo = _RootCauseRepo(nodes)
    service = RootCauseService(
        root_cause_repo=repo,
        presentation_outcome_repo=_OutcomeRepo(outcomes),
        release_stage_repo=_StageRepo(stages),
        stop_flag_repo=_ByIdRepo(stop_flags),
        revision_repo=_ByIdRepo(revisions),
        document_repo=_ByIdRepo(documents),
        task_repo=_ByIdRepo(tasks),
    )
    return service, repo


def _remark_source(project_id, *, outcome=PresentationOutcomeStatus.REJECTED):
    stage = _stage(project_id)
    protocol = _outcome(
        stage.id,
        outcome=outcome,
        remarks=[
            {"external_id": "R-1", "severity": "major"},
            {"external_id": "R-2", "severity": "minor"},
        ],
    )
    return stage, protocol


# ---------- добавление узлов ----------


@pytest.mark.asyncio
async def test_add_root_node_creates_depth_zero():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    service, repo = _service(outcomes=[protocol], stages=[stage])

    node = await service.add_node(
        project_id,
        CauseSourceType.REMARK,
        protocol.id,
        "  причина сбоя  ",
        source_key="R-1",
        category="  люди ",
    )

    assert node.depth == 0
    assert node.parent_id is None
    assert node.text == "причина сбоя"
    assert node.category == "люди"
    assert node.source_key == "R-1"
    assert node.is_root_cause is False
    assert repo.saved == [node]


@pytest.mark.asyncio
async def test_add_child_in_same_tree_gets_depth_one():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    parent = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="родитель",
    )
    service, _repo = _service(
        nodes=[parent], outcomes=[protocol], stages=[stage]
    )

    child = await service.add_node(
        project_id,
        CauseSourceType.REMARK,
        protocol.id,
        "ребёнок",
        source_key="R-1",
        parent_id=parent.id,
    )

    assert child.depth == 1
    assert child.parent_id == parent.id


@pytest.mark.asyncio
async def test_add_node_rejects_parent_from_other_source():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    parent = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="родитель",
    )
    service, _repo = _service(
        nodes=[parent], outcomes=[protocol], stages=[stage]
    )

    with pytest.raises(RootCauseInvariantError, match="факт"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "чужое дерево",
            source_key="R-2",
            parent_id=parent.id,
        )


@pytest.mark.asyncio
async def test_add_node_rejects_parent_from_other_project():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    foreign = RootCauseNode(
        project_id=uuid4(),
        source_type=CauseSourceType.REMARK,
        source_id=uuid4(),
        text="чужой узел",
    )
    service, _repo = _service(
        nodes=[foreign], outcomes=[protocol], stages=[stage]
    )

    with pytest.raises(RootCauseInvariantError, match="проект"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "причина",
            source_key="R-1",
            parent_id=foreign.id,
        )


@pytest.mark.asyncio
async def test_add_node_rejects_depth_over_limit():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    parent = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="глубокий родитель",
        depth=ROOT_CAUSE_MAX_DEPTH,
    )
    service, _repo = _service(
        nodes=[parent], outcomes=[protocol], stages=[stage]
    )

    with pytest.raises(RootCauseInvariantError, match="глубин"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "слишком глубоко",
            source_key="R-1",
            parent_id=parent.id,
        )


@pytest.mark.asyncio
async def test_add_node_rejects_empty_text():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    service, _repo = _service(outcomes=[protocol], stages=[stage])

    with pytest.raises(RootCauseInvariantError, match="пустой"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "   ",
            source_key="R-1",
        )


# ---------- проверка факта-источника ----------


@pytest.mark.asyncio
async def test_remark_source_requires_protocol_and_stage_of_project():
    project_id = uuid4()
    service, _repo = _service()

    with pytest.raises(RootCauseInvariantError, match="протокол"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            uuid4(),
            "причина",
            source_key="R-1",
        )

    stage, protocol = _remark_source(project_id)
    foreign_service, _repo2 = _service(outcomes=[protocol], stages=[])
    with pytest.raises(RootCauseInvariantError, match="проект"):
        await foreign_service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "причина",
            source_key="R-1",
        )


@pytest.mark.asyncio
async def test_remark_requires_source_key_present_in_protocol():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    service, _repo = _service(outcomes=[protocol], stages=[stage])

    with pytest.raises(RootCauseInvariantError, match="source_key"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "причина",
        )
    with pytest.raises(RootCauseInvariantError, match="замечание"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "причина",
            source_key="R-404",
        )


@pytest.mark.asyncio
async def test_presentation_rejected_requires_rejected_outcome():
    project_id = uuid4()
    stage, accepted = _remark_source(
        project_id, outcome=PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS
    )
    service, _repo = _service(outcomes=[accepted], stages=[stage])

    with pytest.raises(RootCauseInvariantError, match="rejected"):
        await service.add_node(
            project_id,
            CauseSourceType.PRESENTATION_REJECTED,
            accepted.id,
            "причина",
        )

    stage2, rejected = _remark_source(
        project_id, outcome=PresentationOutcomeStatus.REJECTED
    )
    ok_service, _repo2 = _service(outcomes=[rejected], stages=[stage2])
    node = await ok_service.add_node(
        project_id,
        CauseSourceType.PRESENTATION_REJECTED,
        rejected.id,
        "причина",
    )
    assert node.source_type == CauseSourceType.PRESENTATION_REJECTED


@pytest.mark.asyncio
async def test_stop_flag_source_resolves_project_through_revision_document():
    project_id = uuid4()
    document = Document(project_id=project_id, document_type_id=uuid4())
    revision = Revision(document_id=document.id, version=1)
    flag = StopFlag(revision_id=revision.id, reason="стоп")
    service, _repo = _service(
        stop_flags=[flag], revisions=[revision], documents=[document]
    )

    node = await service.add_node(
        project_id, CauseSourceType.STOP_FLAG, flag.id, "причина"
    )
    assert node.source_type == CauseSourceType.STOP_FLAG

    foreign_service, _repo2 = _service(
        stop_flags=[flag], revisions=[revision], documents=[]
    )
    with pytest.raises(RootCauseInvariantError, match="проект"):
        await foreign_service.add_node(
            project_id, CauseSourceType.STOP_FLAG, flag.id, "причина"
        )


@pytest.mark.asyncio
async def test_overdue_task_source_requires_overdue_open_task():
    project_id = uuid4()
    overdue = _task(
        project_id, deadline=date.today() - timedelta(days=1)
    )
    service, _repo = _service(tasks=[overdue])
    node = await service.add_node(
        project_id, CauseSourceType.OVERDUE_TASK, overdue.id, "причина"
    )
    assert node.depth == 0

    future_task = _task(project_id, deadline=date.today() + timedelta(days=1))
    no_deadline = _task(project_id)
    done_task = _task(
        project_id,
        deadline=date.today() - timedelta(days=1),
        status=TaskStatus.DONE,
    )
    foreign_task = _task(
        uuid4(), deadline=date.today() - timedelta(days=1)
    )
    failing, _repo2 = _service(
        tasks=[future_task, no_deadline, done_task, foreign_task]
    )
    for bad in (future_task, no_deadline, done_task, foreign_task):
        with pytest.raises(RootCauseInvariantError):
            await failing.add_node(
                project_id, CauseSourceType.OVERDUE_TASK, bad.id, "причина"
            )

    with pytest.raises(RootCauseInvariantError, match="не найдена"):
        await failing.add_node(
            project_id, CauseSourceType.OVERDUE_TASK, uuid4(), "причина"
        )


# ---------- корневая причина ----------


@pytest.mark.asyncio
async def test_mark_root_cause_unmarks_previous():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    first = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="первая",
    )
    second = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="вторая",
    )
    service, repo = _service(
        nodes=[first, second], outcomes=[protocol], stages=[stage]
    )

    tree = await service.mark_root_cause(first.id)
    assert [n.id for n in tree.nodes if n.is_root_cause] == [first.id]

    tree = await service.mark_root_cause(second.id)
    flags = {n.id: n.is_root_cause for n in tree.nodes}
    assert flags == {first.id: False, second.id: True}


@pytest.mark.asyncio
async def test_mark_root_cause_rejects_non_leaf():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    parent = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="родитель",
    )
    child = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="ребёнок",
        parent_id=parent.id,
        depth=1,
    )
    service, _repo = _service(
        nodes=[parent, child], outcomes=[protocol], stages=[stage]
    )

    with pytest.raises(RootCauseInvariantError, match="лист"):
        await service.mark_root_cause(parent.id)


@pytest.mark.asyncio
async def test_mark_root_cause_unknown_node_raises_not_found():
    service, _repo = _service()
    with pytest.raises(RootCauseNotFoundError):
        await service.mark_root_cause(uuid4())


@pytest.mark.asyncio
async def test_child_cannot_be_added_to_root_cause():
    """Сценарий ревью: A → mark-root → ребёнок у A отвергается (MF-1)."""
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    service, repo = _service(outcomes=[protocol], stages=[stage])

    node = await service.add_node(
        project_id,
        CauseSourceType.REMARK,
        protocol.id,
        "корневая причина",
        source_key="R-1",
    )
    await service.mark_root_cause(node.id)
    assert node.is_root_cause is True

    with pytest.raises(RootCauseInvariantError, match="дочерних причин"):
        await service.add_node(
            project_id,
            CauseSourceType.REMARK,
            protocol.id,
            "ребёнок",
            source_key="R-1",
            parent_id=node.id,
        )

    assert node.is_root_cause is True
    assert len(repo.nodes) == 1


@pytest.mark.asyncio
async def test_source_key_is_rejected_for_non_remark_source():
    """Ключ замечания у стоп-сигнала отвергается до проверки факта (m-2)."""
    stop_flag_id = uuid4()
    service, repo = _service()

    with pytest.raises(RootCauseInvariantError, match="только для замечания"):
        await service.add_node(
            uuid4(),
            CauseSourceType.STOP_FLAG,
            stop_flag_id,
            "причина",
            source_key="K-1",
        )

    assert repo.saved == []


@pytest.mark.asyncio
async def test_list_tree_returns_only_nodes_of_source():
    project_id = uuid4()
    stage, protocol = _remark_source(project_id)
    node = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-1",
        text="причина",
    )
    other = RootCauseNode(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=protocol.id,
        source_key="R-2",
        text="другое замечание",
    )
    service, _repo = _service(
        nodes=[node, other], outcomes=[protocol], stages=[stage]
    )

    tree = await service.list_tree(
        project_id, CauseSourceType.REMARK, protocol.id, "R-1"
    )
    assert [n.id for n in tree.nodes] == [node.id]
    assert tree.source_key == "R-1"
