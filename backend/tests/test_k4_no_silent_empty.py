"""К4: пустой/частичный конверт не выглядит как успешный факт.

Дефект «молча пустая панель» (аудит `2026-12-15-k4-speed.md`, раздел про
снятие 501): `parse_k4` принимал конверт с пустым `burnup` и `None` в
`norm_hours_*` и трактовал его как `status=ok`, а маркер `not_implemented`
не читал никто. Здесь закреплено обратное: у отсутствия данных есть явное
состояние и причина, маркеры СОД сохраняются в снимке pull, полный конверт
и `501` работают как раньше.
"""

from __future__ import annotations

import pytest

from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.services.spine_pull_validation import parse_k4
from backend.src.domain.value_objects.enums import SpineContract
from backend.src.domain.value_objects.spine_pull import (
    K4_STATE_COMPLETE,
    K4_STATE_EMPTY,
    K4_STATE_NOT_IMPLEMENTED,
    K4_STATE_PARTIAL,
    PULL_STATUS_NOT_READY,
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

SPEED_PATH = "/speed/"


def _empty_k4_body(project_code: str, stage_external_id: str) -> dict:
    """Конверт, который СОД отдаст, когда считать ещё нечего."""
    return {
        "schema_version": "k4-speed-v1",
        "project_code": project_code,
        "release_stage_external_id": stage_external_id,
        "notified_by_owner": False,
        "forecast": None,
        "burnup": [],
        "increments": [],
        "norm_hours_accepted": None,
        "norm_hours_total": None,
        "plan_deviation_norm_hours": None,
        "plan_deviation_days": None,
    }


async def _setup(bundle, *, external_id: str = "stage-ext-1"):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id=external_id
    )
    return project, stage


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_empty_envelope_is_not_ok(spine_session):
    """(а) Пустой конверт: явное «данных нет» с причиной, а не тихий `ok`."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[SPEED_PATH] = _empty_k4_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k4(stage.id)

    # Ключевое: пустота больше не докладывается как успех.
    assert result.status != PULL_STATUS_OK
    assert result.status == PULL_STATUS_NOT_READY
    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_EMPTY
    assert result.completeness.is_complete is False
    assert result.completeness.not_implemented is False
    assert result.completeness.reason
    assert result.diagnostics and result.diagnostics[0] == result.completeness.reason

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert len(rows) == 1
    snapshot = rows[0]
    # Причина доезжает до снимка pull — иначе UI снова покажет пустоту молча.
    assert snapshot.data_state == K4_STATE_EMPTY
    assert snapshot.completeness is not None
    assert snapshot.completeness["reason"]
    assert snapshot.completeness["state"] == K4_STATE_EMPTY
    assert snapshot.norm_hours_accepted is None
    assert snapshot.norm_hours_total is None


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_empty_envelope_stays_not_ready_on_repeat(spine_session):
    """Повторный пустой pull остаётся «данных нет», а не превращается в ok."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[SPEED_PATH] = _empty_k4_body(project.code, "stage-ext-1")

    await bundle.sync.pull_k4(stage.id)
    second = await bundle.sync.pull_k4(stage.id)

    assert second.status == PULL_STATUS_NOT_READY
    assert second.completeness is not None
    assert second.completeness.state == K4_STATE_EMPTY


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_not_implemented_marker_is_stored_and_visible(spine_session):
    """(б) Маркер `not_implemented` сохраняется в снимке и виден потребителю."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = _empty_k4_body(project.code, "stage-ext-1")
    body["not_implemented"] = "К4 считается, прогноз приёмки ещё нет"
    body["approximation"] = True
    body["basis"] = "оценка по закрытым комплектам"
    sod.bodies[SPEED_PATH] = body

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == PULL_STATUS_NOT_READY
    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_NOT_IMPLEMENTED
    assert result.completeness.not_implemented is True
    assert result.completeness.approximation
    assert result.completeness.basis == "оценка по закрытым комплектам"
    assert "прогноз приёмки ещё нет" in (result.completeness.reason or "")

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    stored = rows[0].completeness
    assert stored is not None
    assert stored["not_implemented"] is True
    assert stored["state"] == K4_STATE_NOT_IMPLEMENTED
    assert stored["basis"] == "оценка по закрытым комплектам"
    # Маркер пришёл булевым (`approximation: true`) — оговорка не теряется.
    assert stored["approximation"]
    assert rows[0].data_state == K4_STATE_NOT_IMPLEMENTED


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_partial_envelope_with_data_is_partial(spine_session):
    """Часть факта есть, но СОД пометил его неполным — это `partial`, не `ok`."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = k4_body(project.code, "stage-ext-1")
    body["burnup"] = []
    body["increments"] = []
    body["approximation"] = "нормо-часы по 3 из 5 разделов"
    sod.bodies[SPEED_PATH] = body

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == PULL_STATUS_PARTIAL
    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_PARTIAL
    assert "burnup" in result.completeness.missing
    assert result.completeness.approximation

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert rows[0].data_state == K4_STATE_PARTIAL
    # Числа при этом не теряются: неполнота — оговорка, не обнуление.
    assert rows[0].norm_hours_accepted is not None


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_full_envelope_still_ok(spine_session):
    """(в) Полноценный конверт работает как раньше."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[SPEED_PATH] = k4_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == PULL_STATUS_OK
    assert result.accepted == 1
    assert result.completeness is not None
    assert result.completeness.state == K4_STATE_COMPLETE
    assert result.completeness.is_complete is True
    assert result.completeness.not_implemented is False
    assert result.diagnostics == []

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert rows[0].data_state == K4_STATE_COMPLETE
    assert rows[0].completeness["missing"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_http_501_is_unavailable_and_writes_nothing(spine_session):
    """(г) `501` по-прежнему штатная недоступность: без записи и без «ok»."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.status_codes[SPEED_PATH] = 501

    with pytest.raises(SpineUnavailableError):
        await bundle.sync.pull_k4(stage.id)

    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    assert rows == []


def test_parse_k4_reads_not_implemented_in_nested_and_boolean_forms():
    """Форма маркера не зашита: булево, строка, `meta`-блок читаются одинаково."""
    base = _empty_k4_body("PRJ-1", "stage-ext-1")

    flat_bool = parse_k4({**base, "not_implemented": True})
    assert flat_bool.completeness is not None
    assert flat_bool.completeness.state == K4_STATE_NOT_IMPLEMENTED
    assert flat_bool.completeness.not_implemented is True

    nested = parse_k4({**base, "meta": {"not_implemented": {"reason": "нет расчёта"}}})
    assert nested.completeness is not None
    assert nested.completeness.not_implemented is True
    assert "нет расчёта" in (nested.completeness.reason or "")

    as_state = parse_k4({**base, "status": "not_implemented"})
    assert as_state.completeness is not None
    assert as_state.completeness.not_implemented is True

    plain_empty = parse_k4(base)
    assert plain_empty.completeness is not None
    assert plain_empty.completeness.state == K4_STATE_EMPTY
    assert plain_empty.completeness.reason
