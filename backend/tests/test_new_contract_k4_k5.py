"""К4/К5: приём конверта СОД ред. 2.7 (новые схемы §4.1/§4.2).

Основание — записка `sod-project/_analysis/sod_spine_enable.md` §4 (Г-1…Г-5) и
контракт `docs/SPINE_CONTRACTS_K1_K5.md` ред. 2.7: числа скорости К4 лежат в
`summary`/`cycles[]`, полнота определяется **наличием** `not_implemented[]`,
а приближение (`summary.approximation: true`) — пометка базы расчёта, а не
признак неполноты.

Закреплено:

- полноценный конверт ред. 2.7 читается и **виден** после перезагрузки
  (`summary`/`cycles` в снимке pull и в DTO);
- частичный конверт даёт явное состояние `partial` с причиной из
  `not_implemented[]`, а не `not_implemented`/пустую панель;
- пустой конверт (этап без циклов) — «данных ещё нет» с причиной;
- старые и неизвестные поля приём не ломают (§4.6).
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.src.application.dto.spine_pull import StageProgressRead
from backend.src.domain.services.spine_pull_validation import (
    parse_k4,
    parse_k5_snapshot,
)
from backend.src.domain.services.spine_sync_service import PULL_PATHS
from backend.src.domain.value_objects.enums import SpineContract
from backend.src.domain.value_objects.spine_pull import (
    K4_STATE_COMPLETE,
    K4_STATE_EMPTY,
    K4_STATE_PARTIAL,
    K5_STATE_COMPLETE,
    K5_STATE_EMPTY,
    K5_STATE_PARTIAL,
    PULL_STATUS_OK,
    PULL_STATUS_PARTIAL,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k4_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)


def _summary(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "approximation": True,
        "basis": "cycles_with_acceptance",
        "cycles_total": 2,
        "cycles_accepted": 1,
        "increments_count": 5,
        "accepted_increments_count": 3,
        "unassigned_cycles": 1,
        "norm_hours_cycles_with_acceptance": "120.50",
        "norm_hours_per_accepted_cycle": "120.50",
    }
    base.update(overrides)
    return base


def _cycle(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "wave_id": 11,
        "wave_number": 1,
        "wave_status": "in_work",
        "increments_count": 3,
        "accepted_increments_count": 2,
        "tasks_count": 4,
        "norm_hours": "100.00",
        "is_accepted": True,
        "norm_hours_cycles_with_acceptance": "100.00",
    }
    base.update(overrides)
    return base


def rev27_k4_body(
    project_code: str,
    stage_external_id: str,
    *,
    cycles: list[dict[str, Any]] | None = None,
    declared: list[dict[str, Any]] | None = None,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Конверт К4 ровно по схеме §4.1: конверт + summary + cycles + перечень."""
    return {
        "schema_version": "k4-speed-v1",
        "release_stage_external_id": stage_external_id,
        "project_code": project_code,
        "generated_at": "2026-12-20T10:00:00Z",
        "payload_version": "k4-speed-v1.0123456789ab",
        "summary": summary if summary is not None else _summary(),
        "cycles": [_cycle()] if cycles is None else cycles,
        "not_implemented": [] if declared is None else declared,
    }


def rev27_k5_body(
    stage_external_id: str,
    *,
    presentations: list[dict[str, Any]] | None = None,
    declared: list[dict[str, Any]] | None = None,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Конверт К5 по схеме §4.2."""
    return {
        "schema_version": "k5-presentations-v1",
        "release_stage_external_id": stage_external_id,
        "project_code": "PRJ-1",
        "generated_at": "2026-12-20T10:00:00Z",
        "payload_version": "k5-presentations-v1.0123456789ab",
        "summary": (
            summary
            if summary is not None
            else {
                "presentations_total": 3,
                "presentations_with_outcome": 1,
                "presentations_without_outcome": 2,
                "increments_with_outcome": 2,
                "increments_accepted": 1,
                "increments_accepted_with_remarks": 1,
                "increments_rejected": 0,
            }
        ),
        "presentations": [] if presentations is None else presentations,
        "unassigned_presentations": 0,
        "not_implemented": [] if declared is None else declared,
    }


def _presentation(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "external_id": "pres:PRJ-1:1",
        "number": 1,
        "presented_at": "2026-12-01T00:00:00Z",
        "outcome": "accepted_with_remarks",
        "set_status": "B",
        "increment_external_id": None,
        "increments": [
            {
                "external_id": "inc-1",
                "name": "Комплект 1",
                "outcome": "accepted",
                "set_status": "A",
            },
            {
                "external_id": "inc-2",
                "name": "Комплект 2",
                "outcome": None,
                "set_status": None,
            },
        ],
        "remarks": [
            {
                "formulation": "Нет штампа согласования",
                "severity": "minor",
                "external_id": None,
                "section_code": "АР",
                "due_date": "2026-12-25",
                "is_open": False,
            }
        ],
    }
    base.update(overrides)
    return base


async def _setup(bundle, *, external_id: str = "stage-ext-1"):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id=external_id
    )
    return project, stage


# ---------------------------------------------------------------------------
# (1) Полноценный конверт ред. 2.7: данные пришли и видны
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_rev27_full_envelope_is_complete_and_visible(spine_session):
    """Полный конверт 2.7: `complete`, числа сохранены и читаются после pull."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[PULL_PATHS[SpineContract.K4].format(project_code=project.code)] = (
        rev27_k4_body(project.code, "stage-ext-1")
    )

    result = await bundle.sync.pull_k4(stage.id)

    # Данные есть — это не «источник не реализован» и не пустота.
    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_COMPLETE
    assert result.completeness.not_implemented_fields == ()
    assert result.status == PULL_STATUS_OK
    assert result.accepted == 1

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert len(rows) == 1
    snapshot = rows[0]
    assert snapshot.data_state == K4_STATE_COMPLETE
    # Г-5: сводка и строки циклов не теряются после перезагрузки.
    assert snapshot.summary is not None
    assert snapshot.summary["cycles_total"] == 2
    assert snapshot.summary["basis"] == "cycles_with_acceptance"
    assert snapshot.summary["approximation"] is True
    assert len(snapshot.cycles) == 1
    assert snapshot.cycles[0]["wave_number"] == 1
    assert snapshot.not_implemented_fields == []

    # …и видны потребителю (DTO панели): числа не подменены нулями.
    read = StageProgressRead.model_validate(snapshot)
    assert read.summary is not None
    assert read.summary["norm_hours_cycles_with_acceptance"] == "120.50"
    assert read.cycles[0]["norm_hours"] == "100.00"
    assert read.data_state == K4_STATE_COMPLETE


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_rev27_empty_not_implemented_is_not_a_marker(spine_session):
    """`not_implemented: []` — «всё отдаётся», а не «реализовано частично» (I-1).

    Сценарий отличается от полного конверта выше: проверяется не видимость
    данных, а отсутствие маркера-призрака у пустого перечня, при сохранённой
    оговорке о приближении (§4.3 п. 2 и п. 4 одновременно).
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[PULL_PATHS[SpineContract.K4].format(project_code=project.code)] = (
        rev27_k4_body(project.code, "stage-ext-1")
    )

    result = await bundle.sync.pull_k4(stage.id)

    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_COMPLETE
    assert result.status == PULL_STATUS_OK
    # Пустой перечень = контрактное «весь предмет отдаётся» (§4.3 п. 2).
    assert result.completeness.not_implemented is False
    assert result.completeness.as_dict()["not_implemented"] is False
    assert result.completeness.markers.get("approximation")
    # Оговорка при этом сохранена и видна человеку — молчания нет.
    assert result.completeness.approximation
    assert "циклов с приёмкой" in (result.completeness.approximation or "")
    assert result.completeness.basis == "cycles_with_acceptance"
    assert "приближение" in (result.completeness.reason or "")


# ---------------------------------------------------------------------------
# (2) Частичный конверт: явное состояние с причиной
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_rev27_partial_envelope_has_explicit_state(spine_session):
    """Частичный конверт 2.7: `partial` с причиной из `not_implemented[]`."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = rev27_k4_body(
        project.code,
        "stage-ext-1",
        declared=[
            {"field": "burn_up", "reason": "остаток Ф2.2"},
            {"field": "forecast", "reason": "прогноза приёмки нет"},
        ],
    )
    sod.bodies[PULL_PATHS[SpineContract.K4].format(project_code=project.code)] = (
        body
    )

    result = await bundle.sync.pull_k4(stage.id)

    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_PARTIAL
    assert result.status == PULL_STATUS_PARTIAL
    reason = result.completeness.reason or ""
    assert "burn_up" in reason and "остаток Ф2.2" in reason
    assert "forecast" in reason
    assert result.completeness.not_implemented_fields == ("burn_up", "forecast")
    # Объявленное не считается отсутствующим молча (§4.1).
    assert "burnup" not in result.completeness.missing
    assert result.diagnostics and result.diagnostics[0] == reason

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    stored = rows[0]
    assert stored.data_state == K4_STATE_PARTIAL
    assert stored.completeness is not None
    assert stored.completeness["not_implemented_fields"] == ["burn_up", "forecast"]
    # Числа при этом не обнуляются: неполнота — оговорка, а не стирание.
    assert stored.summary is not None
    assert len(stored.cycles) == 1


# ---------------------------------------------------------------------------
# (3) Пустой конверт: «данных ещё нет», а не пустая панель
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_rev27_empty_stage_says_no_data_yet(spine_session):
    """Этап без циклов: честная пустота с причиной, а не нулевая скорость."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = rev27_k4_body(
        project.code,
        "stage-ext-1",
        cycles=[],
        summary=_summary(
            cycles_total=0,
            cycles_accepted=0,
            increments_count=0,
            accepted_increments_count=0,
            unassigned_cycles=0,
            norm_hours_cycles_with_acceptance="0.00",
            norm_hours_per_accepted_cycle=None,
        ),
        declared=[{"field": "burn_up", "reason": "остаток Ф2.2"}],
    )
    sod.bodies[PULL_PATHS[SpineContract.K4].format(project_code=project.code)] = (
        body
    )

    result = await bundle.sync.pull_k4(stage.id)

    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_EMPTY
    assert result.status != PULL_STATUS_OK
    reason = result.completeness.reason or ""
    assert "данных ещё нет" in reason
    # Производная не подменена нулём «работали мгновенно» (§4.5).
    assert (
        parse_k4(body).summary.norm_hours_per_accepted_cycle is None
    )

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert rows[0].data_state == K4_STATE_EMPTY
    assert rows[0].completeness is not None
    assert "данных ещё нет" in (rows[0].completeness["reason"] or "")


# ---------------------------------------------------------------------------
# (4) Старые и неизвестные поля приём не ломают
# ---------------------------------------------------------------------------


def test_k4_rev27_unknown_and_legacy_fields_do_not_break():
    """Неизвестные поля игнорируются, старый набор читается по-прежнему (§4.6)."""
    body = rev27_k4_body("PRJ-1", "stage-ext-1")
    body["burn_up"] = None
    body["forecast"] = {"acceptance_date": None}
    body["surprise_field"] = {"any": ["thing"]}
    body["summary"]["new_metric"] = "123.45"

    snapshot = parse_k4(body)

    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K4_STATE_COMPLETE
    assert snapshot.summary is not None
    assert snapshot.summary.cycles_total == 2

    # Прежняя форма конверта тоже разбирается: состояние по-прежнему `complete`.
    legacy = parse_k4(k4_body("PRJ-1", "stage-ext-1"))
    assert legacy.completeness is not None
    assert legacy.completeness.state == K4_STATE_COMPLETE
    assert legacy.summary is None and legacy.cycles == []


# ---------------------------------------------------------------------------
# К5: объявленные поля схемы §4.2 (Г-6, Г-7) и явные состояния
# ---------------------------------------------------------------------------


def test_k5_rev27_reads_declared_statuses_increments_and_is_open():
    """`set_status`, `number`, `increments[]`, `remarks[].is_open` читаются."""
    body = rev27_k5_body(
        "stage-ext-1",
        presentations=[_presentation()],
        declared=[{"field": "remark_severity_grading", "reason": "нет градации"}],
    )

    snapshot = parse_k5_snapshot(body)

    assert len(snapshot.presentations) == 1
    protocol = snapshot.presentations[0]
    assert protocol.number == 1
    # Объявленный статус комплекта сильнее эвристики по именам полей.
    assert protocol.set_status == "B"
    assert [item.external_id for item in protocol.increments] == ["inc-1", "inc-2"]
    assert protocol.increments[0].set_status == "A"
    # «Исход не записан» — `None`, а не пустая строка (схема §4.2).
    assert protocol.increments[1].outcome is None
    assert protocol.remarks[0].is_open is False

    # Счётчики этапа сохранены: «на согласовании» видно числом.
    assert snapshot.summary is not None
    assert snapshot.summary["presentations_without_outcome"] == 2
    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_PARTIAL
    assert snapshot.completeness.not_implemented_fields == (
        "remark_severity_grading",
    )
    assert "remark_severity_grading" in (snapshot.completeness.reason or "")


def test_k5_rev27_full_envelope_is_complete():
    """Полный конверт К5 без объявленных пробелов — `complete`, не «пусто»."""
    body = rev27_k5_body("stage-ext-1", presentations=[_presentation()])

    snapshot = parse_k5_snapshot(body)

    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_COMPLETE
    assert snapshot.completeness.is_complete is True
    # Пустой `not_implemented: []` не делает полный конверт «частичным» (I-1).
    assert snapshot.completeness.not_implemented is False
    assert snapshot.completeness.as_dict()["not_implemented"] is False
    assert snapshot.not_implemented == []
    assert snapshot.completeness.reason is None


def test_k5_rev27_no_outcomes_is_no_data_yet():
    """Протоколы без исходов: «данных ещё нет» с числами, а не `501`-пустота."""
    body = rev27_k5_body("stage-ext-1", presentations=[])

    snapshot = parse_k5_snapshot(body)

    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_EMPTY
    reason = snapshot.completeness.reason or ""
    assert "сводку К5 ред. 2.7" in reason
    assert "presentations_total" not in reason  # человеческий текст, не ключи
    assert "на согласовании" in reason


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_rev27_stage_snapshot_keeps_summary(spine_session):
    """Снимок этапа К5 хранит `summary`: счётчик «на согласовании» не теряется."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    # Путь К5 берём из карты маршрутов, чтобы не зашивать строку шаблона.
    body = rev27_k5_body("stage-ext-1", presentations=[])
    # `project_code` в конверте обязан совпасть с проектом токена (§2.3).
    body["project_code"] = project.code
    sod.bodies[PULL_PATHS[SpineContract.K5].format(project_code=project.code)] = (
        body
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_EMPTY

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K5
    )
    assert len(rows) == 1
    assert rows[0].data_state == K5_STATE_EMPTY
    assert rows[0].summary is not None
    assert rows[0].summary["presentations_without_outcome"] == 2


# ---------------------------------------------------------------------------
# (5) Сторожа аудита 2026-12-15: I-1 (пустой перечень), I-2 (неполный `complete`),
#     I-3 (единый признак новой формы у К4 и К5)
# ---------------------------------------------------------------------------


def test_k5_rev27_presentations_without_summary_is_not_partial():
    """К5 с `presentations[]` без `summary`: не «частично» (I-1) и новая форма (I-3).

    Раньше признак новой формы у К5 был только `summary`, поэтому такой конверт
    уходил в логику прежней формы и объявлялся частичным из-за пустого
    `not_implemented: []`.
    """
    body = rev27_k5_body("stage-ext-1", presentations=[_presentation()])
    body.pop("summary")

    snapshot = parse_k5_snapshot(body)

    assert snapshot.summary is None
    assert snapshot.is_revision_27 is True
    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_COMPLETE
    assert snapshot.completeness.not_implemented is False
    assert "частично" not in (snapshot.completeness.reason or "")


def test_k4_rev27_missing_core_group_is_not_complete():
    """`summary` без `cycles[]` и без объявления — не `complete` (I-2)."""
    body = rev27_k4_body("PRJ-1", "stage-ext-1", cycles=[], declared=[])

    snapshot = parse_k4(body)

    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K4_STATE_PARTIAL
    assert snapshot.completeness.is_complete is False
    assert "cycles" in snapshot.completeness.missing
    reason = snapshot.completeness.reason or ""
    assert "cycles" in reason
    assert "not_implemented" in reason


def test_k4_rev27_undeclared_secondary_group_is_named():
    """Не-ядерная группа без объявления перечислена в причине, а не скрыта (I-2)."""
    body = rev27_k4_body("PRJ-1", "stage-ext-1", declared=[])

    snapshot = parse_k4(body)

    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K4_STATE_COMPLETE
    assert "burnup" in snapshot.completeness.missing
    reason = snapshot.completeness.reason or ""
    assert "burnup" in reason
    assert "нет групп данных" in reason


def test_revision_27_form_marker_is_same_for_k4_and_k5():
    """Признак формы — один предикат: `summary` **или** строки факта (I-3)."""
    k4_with_rows = parse_k4({"cycles": [_cycle()], "not_implemented": []})
    k5_with_rows = parse_k5_snapshot(
        {"presentations": [_presentation()], "not_implemented": []}
    )

    assert k4_with_rows.is_revision_27 is True
    assert k5_with_rows.is_revision_27 is True
    # Ни сводки, ни строк — прежняя форма (§4.3 п. 6).
    assert parse_k4({"not_implemented": []}).is_revision_27 is False
    assert parse_k5_snapshot({"not_implemented": []}).is_revision_27 is False
