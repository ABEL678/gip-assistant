"""Доменные инварианты дерева причин и корректирующего действия (пакет 2).

Без БД и без HTTP: проверяются чистые правила `domain/entities/root_cause.py`
и `domain/entities/corrective_action.py` — глубина, размещение под родителем,
лист/уникальность корневой причины, якорь и переходы состояния действия.
"""

from uuid import uuid4

import pytest

from backend.src.domain.entities.corrective_action import (
    CorrectiveActionInvariantError,
    ensure_transition,
    normalize_corrective_action_formulation,
    validate_action_anchor,
)
from backend.src.domain.entities.root_cause import (
    ROOT_CAUSE_MAX_DEPTH,
    ROOT_CAUSE_TEXT_MAX_LENGTH,
    RootCauseInvariantError,
    RootCauseNode,
    ensure_source_key_allowed,
    normalize_root_cause_category,
    normalize_root_cause_text,
    normalize_source_key,
    validate_parent_link,
    validate_root_cause_promotion,
)
from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    CorrectiveActionState,
)


def _node(**kwargs) -> RootCauseNode:
    base = {
        "project_id": uuid4(),
        "source_type": CauseSourceType.REMARK,
        "source_id": uuid4(),
        "text": "причина",
        "source_key": "R-1",
    }
    base.update(kwargs)
    return RootCauseNode(**base)


def _child(parent: RootCauseNode, **kwargs) -> RootCauseNode:
    """Ребёнок того же дерева: проект и факт-источник как у родителя."""
    base = {
        "project_id": parent.project_id,
        "source_type": parent.source_type,
        "source_id": parent.source_id,
        "source_key": parent.source_key,
        "parent_id": parent.id,
        "text": "ребёнок",
    }
    base.update(kwargs)
    return RootCauseNode(**base)


# ---------- текст, категория, ключ ----------


def test_text_is_normalized_and_must_be_non_empty():
    assert normalize_root_cause_text("  причина  ") == "причина"
    with pytest.raises(RootCauseInvariantError, match="пустой"):
        normalize_root_cause_text("   ")
    with pytest.raises(RootCauseInvariantError, match="длиннее"):
        normalize_root_cause_text("x" * (ROOT_CAUSE_TEXT_MAX_LENGTH + 1))


def test_category_and_source_key_limits():
    assert normalize_root_cause_category(None) is None
    assert normalize_root_cause_category("  ") is None
    assert normalize_root_cause_category(" люди ") == "люди"
    with pytest.raises(RootCauseInvariantError):
        normalize_root_cause_category("к" * 51)
    assert normalize_source_key(None) is None
    assert normalize_source_key(" ") is None
    assert normalize_source_key("R-1") == "R-1"
    with pytest.raises(RootCauseInvariantError):
        normalize_source_key("k" * 101)


# ---------- размещение и глубина ----------


def test_root_node_gets_depth_zero():
    node = _node()
    assert validate_parent_link(node, None) == 0


def test_missing_parent_id_without_parent_is_rejected():
    node = _node(parent_id=uuid4())
    with pytest.raises(RootCauseInvariantError, match="не найден"):
        validate_parent_link(node, None)


def test_child_depth_is_parent_plus_one():
    parent = _node(depth=2)
    child = _child(parent)
    assert validate_parent_link(child, parent) == 3


def test_parent_from_other_project_or_source_is_rejected():
    parent = _node(depth=0)
    other_project = _node(parent_id=parent.id)
    with pytest.raises(RootCauseInvariantError, match="проект"):
        validate_parent_link(other_project, parent)

    other_source = _node(
        project_id=parent.project_id,
        source_id=uuid4(),
        source_key=parent.source_key,
        parent_id=parent.id,
    )
    with pytest.raises(RootCauseInvariantError, match="факт"):
        validate_parent_link(other_source, parent)

    other_key = _node(
        project_id=parent.project_id,
        source_id=parent.source_id,
        source_key="R-2",
        parent_id=parent.id,
    )
    with pytest.raises(RootCauseInvariantError, match="факт"):
        validate_parent_link(other_key, parent)


def test_depth_limit_is_enforced():
    parent = _node(depth=ROOT_CAUSE_MAX_DEPTH)
    child = _child(parent)
    with pytest.raises(RootCauseInvariantError, match="глубин"):
        validate_parent_link(child, parent)

    deepest_parent = _node(depth=ROOT_CAUSE_MAX_DEPTH - 1)
    allowed = _child(deepest_parent)
    assert validate_parent_link(allowed, deepest_parent) == ROOT_CAUSE_MAX_DEPTH


def test_child_of_root_cause_is_rejected():
    """У корневой причины не может быть дочерних причин (она — лист)."""
    parent = _node(is_root_cause=True)
    child = _child(parent)
    with pytest.raises(RootCauseInvariantError, match="дочерних причин"):
        validate_parent_link(child, parent)


def test_child_of_non_root_cause_is_allowed():
    parent = _node(is_root_cause=False)
    assert validate_parent_link(_child(parent), parent) == parent.depth + 1


# ---------- корневая причина: лист и единственность ----------


def test_root_cause_is_only_a_leaf():
    parent = _node(is_root_cause=True)
    child = _child(parent)
    with pytest.raises(RootCauseInvariantError, match="лист"):
        validate_root_cause_promotion([parent, child], parent)


def test_previous_root_cause_is_unmarked():
    first = _node(is_root_cause=True)
    second = _node(is_root_cause=False)
    third = _node(is_root_cause=True)
    previous = validate_root_cause_promotion([first, second, third], second)
    assert [node.id for node in previous] == [first.id, third.id]


def test_promotion_returns_no_duplicates_for_current_root():
    node = _node(is_root_cause=True)
    assert validate_root_cause_promotion([node], node) == []


# ---------- ключ дерева: только у замечания протокола ----------


def test_source_key_is_allowed_only_for_remark():
    ensure_source_key_allowed(CauseSourceType.REMARK, "R-1")
    for source_type in (
        CauseSourceType.STOP_FLAG,
        CauseSourceType.OVERDUE_TASK,
        CauseSourceType.PRESENTATION_REJECTED,
    ):
        ensure_source_key_allowed(source_type, None)
        with pytest.raises(
            RootCauseInvariantError, match="только для замечания"
        ):
            ensure_source_key_allowed(source_type, "R-1")


# ---------- корректирующее действие ----------


def test_action_anchor_requires_exactly_one():
    node_id = uuid4()
    validate_action_anchor(node_id, None)
    validate_action_anchor(None, uuid4())
    with pytest.raises(CorrectiveActionInvariantError, match="якорь"):
        validate_action_anchor(None, None)
    with pytest.raises(CorrectiveActionInvariantError, match="якорь"):
        validate_action_anchor(node_id, uuid4())


def test_action_state_transitions():
    ensure_transition(
        CorrectiveActionState.PROPOSED, CorrectiveActionState.APPROVED
    )
    ensure_transition(
        CorrectiveActionState.PROPOSED, CorrectiveActionState.REJECTED
    )
    ensure_transition(
        CorrectiveActionState.APPROVED, CorrectiveActionState.DONE
    )
    for current, target in [
        (CorrectiveActionState.APPROVED, CorrectiveActionState.APPROVED),
        (CorrectiveActionState.APPROVED, CorrectiveActionState.REJECTED),
        (CorrectiveActionState.REJECTED, CorrectiveActionState.APPROVED),
        (CorrectiveActionState.DONE, CorrectiveActionState.DONE),
        (CorrectiveActionState.PROPOSED, CorrectiveActionState.DONE),
    ]:
        with pytest.raises(CorrectiveActionInvariantError, match="переход"):
            ensure_transition(current, target)


def test_action_formulation_is_normalized():
    assert normalize_corrective_action_formulation(
        "  ввести контроль  "
    ) == "ввести контроль"
    with pytest.raises(CorrectiveActionInvariantError, match="пустой"):
        normalize_corrective_action_formulation("  ")
    with pytest.raises(CorrectiveActionInvariantError, match="длиннее"):
        normalize_corrective_action_formulation("x" * 1001)
