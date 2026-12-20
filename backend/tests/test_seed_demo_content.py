"""Демо-содержимое проекта ЖК «Солнечный»: структура и защита БД (pure-тесты).

Проверяется чистая часть сида — `build_content(today)`:
* состав и количество записей по разделам;
* естественные ключи уникальны (иначе повторный запуск создал бы дубль);
* все ссылки (цели → вводные, решения → вводные/цели, действия → задачи,
  RFI → причина-решение XOR причина-цель, связи → существующие объекты)
  разрешаются внутри демо-комплекта;
* коды разделов задач/документов/RFI входят в состав проекта DEMO-2026;
* сроки относительны `today`: есть просроченные и близкие к сроку задачи;
* `check_database_name` не пускает сид в чужую БД.

Живая БД тесту не нужна (идемпотентность на реальной демо-БД проверяется
повторным запуском скрипта — см. отчёт R1_DEMO_DATA_REPORT.md).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.scripts.demo_content_data import build_content
from backend.scripts.demo_content_specs import (
    PROJECT_SECTION_CODES,
    DemoContent,
)
from backend.scripts.seed_demo_content import (
    DEFAULT_EXPECTED_DB,
    check_database_name,
)
from backend.src.domain.value_objects.enums import (
    ActionState,
    DecisionState,
    GoalState,
    RfiState,
    TaskStatus,
)

TODAY = date(2026, 12, 21)


@pytest.fixture(scope="module")
def content() -> DemoContent:
    return build_content(TODAY)


def test_section_sizes(content: DemoContent) -> None:
    assert len(content.premises) == 12
    assert len(content.goals) == 6
    assert len(content.tasks) == 18
    assert len(content.actions) == 8
    assert len(content.norms) == 5
    assert len(content.results) == 5
    assert len(content.decisions) == 6
    assert len(content.rfis) == 6
    assert len(content.documents) == 4
    assert len(content.decision_links) == 2
    assert len(content.decision_norms) == 3
    assert len(content.document_links) == 2
    assert len(content.entity_types) == 2
    assert sum(len(t.records) for t in content.entity_types) == 5
    assert len(content.standards) == 3


def test_natural_keys_are_unique(content: DemoContent) -> None:
    def unique(values: list[str]) -> bool:
        return len(values) == len(set(values))

    assert unique([p.name for p in content.premises])
    assert unique([g.formulation for g in content.goals])
    assert unique([t.title for t in content.tasks])
    assert unique([a.formulation for a in content.actions])
    assert unique([n.code for n in content.norms])
    assert unique([r.formulation for r in content.results])
    assert unique([d.formulation for d in content.decisions])
    assert unique([r.title for r in content.rfis])
    assert unique([d.cipher for d in content.documents])
    assert unique([t.name for t in content.entity_types])
    for entity_type in content.entity_types:
        assert unique([r.title for r in entity_type.records])
        for record in entity_type.records:
            assert record.data.get("title") == record.title
    assert unique([(s.premise_name, s.standard_type.value) for s in content.standards])
    # Заголовки RFI не пересекаются с обычными задачами (RFI — те же Task).
    assert not ({r.title for r in content.rfis} & {t.title for t in content.tasks})


def test_references_resolve_inside_demo(content: DemoContent) -> None:
    premise_names = {p.name for p in content.premises}
    goal_names = {g.formulation for g in content.goals}
    task_titles = {t.title for t in content.tasks}
    decision_names = {d.formulation for d in content.decisions}
    norm_codes = {n.code for n in content.norms}
    doc_ciphers = {d.cipher for d in content.documents}

    for goal in content.goals:
        assert set(goal.premise_names) <= premise_names, goal.formulation
    for action in content.actions:
        assert action.task_title in task_titles, action.formulation
    for decision in content.decisions:
        assert set(decision.premise_names) <= premise_names, decision.formulation
        assert set(decision.goal_formulations) <= goal_names, decision.formulation
    for rfi in content.rfis:
        assert (rfi.cause_decision is not None) ^ (rfi.cause_goal is not None), rfi.title
        assert rfi.cause_decision is None or rfi.cause_decision in decision_names
        assert rfi.cause_goal is None or rfi.cause_goal in goal_names
    for link in content.decision_links:
        assert link.from_formulation in decision_names
        assert link.to_formulation in decision_names
        assert link.from_formulation != link.to_formulation
    for link in content.decision_norms:
        assert link.decision_formulation in decision_names
        assert link.norm_code in norm_codes
    for link in content.document_links:
        assert link.source_cipher in doc_ciphers
        assert link.target_cipher in doc_ciphers
        assert link.source_cipher != link.target_cipher
    for standard in content.standards:
        assert standard.premise_name in premise_names


def test_section_codes_belong_to_project(content: DemoContent) -> None:
    valid = set(PROJECT_SECTION_CODES)
    for task in content.tasks:
        assert task.section_code in valid, task.title
        assert task.to_section_code is None or task.to_section_code in valid
    for rfi in content.rfis:
        assert rfi.section_code in valid, rfi.title
    for document in content.documents:
        assert document.section_code in valid, document.cipher


def test_rfi_open_causes_are_unique(content: DemoContent) -> None:
    """Открытый RFI по одной причине — один (частичные уникальные индексы БД)."""
    open_states = {
        RfiState.OPEN, RfiState.SENT, RfiState.ANSWERED, RfiState.ESCALATED
    }
    causes = [
        ("decision", r.cause_decision) if r.cause_decision else ("goal", r.cause_goal)
        for r in content.rfis
        if r.rfi_state in open_states
    ]
    assert len(causes) == len(set(causes))
    assert {r.rfi_state for r in content.rfis} >= {
        RfiState.OPEN, RfiState.SENT, RfiState.ESCALATED, RfiState.ANSWERED
    }


def test_relative_dates_give_overdue_and_soon(content: DemoContent) -> None:
    closed = {TaskStatus.DONE, TaskStatus.CANCELLED}
    overdue = [
        t for t in content.tasks if t.status not in closed and t.deadline < TODAY
    ]
    soon = [
        t
        for t in content.tasks
        if t.status not in closed and TODAY <= t.deadline <= TODAY + timedelta(days=3)
    ]
    assert len(overdue) >= 2
    assert len(soon) >= 2
    overdue_rfi = [
        r for r in content.rfis if r.rfi_due_date < TODAY and r.rfi_state not in (RfiState.CLOSED, RfiState.REGISTERED)
    ]
    assert len(overdue_rfi) >= 2


def test_states_are_varied(content: DemoContent) -> None:
    assert {t.status for t in content.tasks} >= {
        TaskStatus.NOT_STARTED, TaskStatus.IN_PROGRESS, TaskStatus.REVIEW,
        TaskStatus.REWORK, TaskStatus.DONE, TaskStatus.CANCELLED,
    }
    assert {a.state for a in content.actions} >= {
        ActionState.PLAN, ActionState.IN_PROGRESS, ActionState.DONE, ActionState.OVERDUE,
    }
    assert {g.state for g in content.goals} >= {
        GoalState.PLAN, GoalState.IN_PROGRESS, GoalState.ACHIEVED,
    }
    assert {d.state for d in content.decisions} >= {
        DecisionState.PLAN, DecisionState.IN_PROGRESS, DecisionState.ACCEPTED,
        DecisionState.CANCELLED, DecisionState.REPLACED,
    }


def test_premise_data_has_owner_and_source(content: DemoContent) -> None:
    categories = {p.category for p in content.premises}
    assert len(categories) >= 6
    for premise in content.premises:
        assert premise.data, premise.name
        for key, field_ in premise.data.items():
            assert field_.get("value"), (premise.name, key)
            assert field_.get("owner"), (premise.name, key)
            assert field_.get("source"), (premise.name, key)


def test_database_guard_blocks_foreign_db() -> None:
    check_database_name(DEFAULT_EXPECTED_DB, DEFAULT_EXPECTED_DB)
    with pytest.raises(RuntimeError, match="не совпадает"):
        check_database_name("gip_assistant", DEFAULT_EXPECTED_DB)
