"""Г7 (ред. 2.5 §4): обязательный query-параметр `release_stage_external_id`.

Проверяется **точный URL** запроса, который ГИП отправляет в СОД: путь — из
контракта (§4), параметр — фильтр по группировке циклов (этапу, §5.3).
Второй предмет тестов — идемпотентность: параметр не участвует в `call_key`,
поэтому повтор того же этапа даёт тот же ключ вызова и не размножает ключи.
"""

from __future__ import annotations

import pytest

from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.spine_pull import PULL_STATUS_DUPLICATE
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    SodMock,
    k3_body,
    k4_body,
    k5_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)

BASE_URL = "https://sod.test"


async def _setup(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    return project, stage


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_request_url_has_release_stage_external_id(spine_session):
    """Точный URL К3: путь договорный, параметр этапа на месте (§4)."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")

    await bundle.sync.pull_k3(stage.id)

    assert len(sod.requests) == 1
    request = sod.requests[0]
    assert request.method == "GET"
    assert str(request.url) == (
        f"{BASE_URL}/projects/{project.code}/increments/"
        "?release_stage_external_id=stage-ext-1"
    )
    assert request.url.params["release_stage_external_id"] == "stage-ext-1"
    # Путь остаётся нормативным: параметр не «вклеен» в path контракта.
    assert request.url.path == f"/projects/{project.code}/increments/"


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_and_k5_requests_carry_the_same_param(spine_session):
    """К4/К5 (ред. 2.7 §4.3): рабочий режим — частичный `200` с
    `not_implemented[]`; `501` — только когда источника данных нет.
    Форма запроса — по контракту §4."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/speed/"] = k4_body(project.code, "stage-ext-1")
    sod.bodies["/presentations/"] = k5_body(project.code, "stage-ext-1")

    await bundle.sync.pull_k4(stage.id)
    await bundle.sync.pull_k5(stage.id)

    urls = [str(request.url) for request in sod.requests]
    assert urls[0] == (
        f"{BASE_URL}/projects/{project.code}/speed/"
        "?release_stage_external_id=stage-ext-1"
    )
    assert urls[1] == (
        f"{BASE_URL}/projects/{project.code}/presentations/"
        "?release_stage_external_id=stage-ext-1"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_param_does_not_duplicate_call_key(spine_session):
    """Повтор того же этапа: тот же ключ вызова и тот же URL (§7.1)."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")

    first = await bundle.sync.pull_k3(stage.id)
    second = await bundle.sync.pull_k3(stage.id)

    assert first.status == "ok"
    assert second.status == PULL_STATUS_DUPLICATE
    assert len(sod.requests) == 2
    assert str(sod.requests[0].url) == str(sod.requests[1].url)


@pytest.mark.asyncio(loop_scope="function")
async def test_call_key_is_stage_and_schema_only(spine_session):
    """`call_key` = этап + схема: параметр его не меняет (ключ не плодится)."""
    port = FakeSpinePort()
    bundle = make_pull_bundle(spine_session, SodMock())
    bundle.sync._call_service = SpineCallService(
        port=port, log_repo=bundle.log_repo
    )
    project, stage = await _setup(bundle)

    await bundle.sync.pull_k3(stage.id)
    await bundle.sync.pull_k3(stage.id)

    keys = [request.call_key for request in port.calls]
    assert keys == [
        "call:pull-k3-stage-ext-1-k3-sets-v1",
        "call:pull-k3-stage-ext-1-k3-sets-v1",
    ]
    assert port.calls[0].query == {"release_stage_external_id": "stage-ext-1"}
    assert port.calls[0].path == f"/projects/{project.code}/increments/"


@pytest.mark.asyncio(loop_scope="function")
async def test_other_stage_gets_other_param_and_key(spine_session):
    """Разные этапы: параметр и ключ различны — снимки не смешиваются."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project = await seed_project(bundle.session)
    first_stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    second_stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-2"
    )
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")
    await bundle.sync.pull_k3(first_stage.id)

    stage_one_urls = [str(request.url) for request in sod.requests]
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-2")
    await bundle.sync.pull_k3(second_stage.id)
    stage_two_urls = [str(request.url) for request in sod.requests]

    assert stage_one_urls[0] != stage_two_urls[-1]
    assert stage_two_urls[-1].endswith(
        "?release_stage_external_id=stage-ext-2"
    )
