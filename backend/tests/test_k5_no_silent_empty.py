"""К5: пустой/частичный конверт не выглядит как успешный факт.

Тот же класс дефекта, что закрыт для К4 (`test_k4_no_silent_empty.py`,
аудит `2026-12-15-k4-speed.md`), но у К5 он был открыт целиком: `parse_k5`
возвращал пустой список предъявлений, `pull_k5` отвечал `duplicate`, маркеров
(`not_implemented`/`approximation`/`basis`) не читал никто, а состояния
полноты в снимке не было — панель «Исходы предъявлений» показывала
молчаливую пустоту.

Здесь закреплено: (а) пустой конверт даёт явное состояние с причиной,
(б) маркеры сохраняются и видны потребителю, (в) полный конверт работает как
раньше, (г) `501` обрабатывается штатно. Отдельно — терпимость разбора:
перечень полей К5 контрактом не enumerated, поэтому имя контейнера и форма
маркера не зашиты.
"""

from __future__ import annotations

import pytest

from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.services.spine_pull_validation import parse_k5_snapshot
from backend.src.domain.value_objects.enums import SpineContract
from backend.src.domain.value_objects.spine_pull import (
    K5_STATE_COMPLETE,
    K5_STATE_EMPTY,
    K5_STATE_NOT_IMPLEMENTED,
    K5_STATE_PARTIAL,
    PULL_STATUS_NOT_READY,
    PULL_STATUS_OK,
    PULL_STATUS_PARTIAL,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k5_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)

PRESENTATIONS_PATH = "/presentations/"


def _presentation(**overrides):
    base = {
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
    base.update(overrides)
    return base


async def _setup(bundle, *, external_id: str = "stage-ext-1"):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id=external_id
    )
    return project, stage


async def _k5_snapshots(bundle, stage):
    return await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K5
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_empty_envelope_is_not_ok(spine_session):
    """(а) Пустой конверт: явное «данных нет» с причиной, а не тихий успех."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[PRESENTATIONS_PATH] = k5_body(
        project.code, "stage-ext-1", presentations=[]
    )

    result = await bundle.sync.pull_k5(stage.id)

    # Ключевое: пустота больше не докладывается как успех (было `duplicate`).
    assert result.status != PULL_STATUS_OK
    assert result.status == PULL_STATUS_NOT_READY
    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_EMPTY
    assert result.completeness.is_complete is False
    assert result.completeness.not_implemented is False
    assert result.completeness.reason
    assert result.diagnostics and result.diagnostics[0] == result.completeness.reason
    # Фактов нет — и в журнале фактов их тоже быть не должно.
    assert await bundle.outcome_repo.list_by_stage(stage.id) == []

    rows = await _k5_snapshots(bundle, stage)
    assert len(rows) == 1
    snapshot = rows[0]
    # Причина доезжает до снимка pull — иначе UI снова покажет пустоту молча.
    assert snapshot.data_state == K5_STATE_EMPTY
    assert snapshot.completeness is not None
    assert snapshot.completeness["state"] == K5_STATE_EMPTY
    assert snapshot.completeness["reason"]
    assert snapshot.completeness["missing"] == ["presentations"]
    assert snapshot.external_id == "stage-ext-1"


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_empty_envelope_stays_not_ready_on_repeat(spine_session):
    """Повторный пустой pull остаётся «данных нет» и не плодит снимки."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[PRESENTATIONS_PATH] = k5_body(
        project.code, "stage-ext-1", presentations=[]
    )

    await bundle.sync.pull_k5(stage.id)
    second = await bundle.sync.pull_k5(stage.id)

    assert second.status == PULL_STATUS_NOT_READY
    assert second.completeness is not None
    assert second.completeness.state == K5_STATE_EMPTY
    # `add_if_absent` по версии факта: холостой повтор строку не добавляет.
    assert len(await _k5_snapshots(bundle, stage)) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_not_implemented_marker_is_stored_and_visible(spine_session):
    """(б) Маркеры СОД сохраняются в снимке и видны потребителю."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = k5_body(project.code, "stage-ext-1", presentations=[])
    body["not_implemented"] = "К5 на стороне СОД ещё не реализован"
    body["approximation"] = True
    body["basis"] = "журнал предъявлений СОД"
    sod.bodies[PRESENTATIONS_PATH] = body

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_NOT_READY
    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_NOT_IMPLEMENTED
    assert result.completeness.not_implemented is True
    assert result.completeness.approximation
    assert result.completeness.basis == "журнал предъявлений СОД"
    assert "ещё не реализован" in (result.completeness.reason or "")

    rows = await _k5_snapshots(bundle, stage)
    stored = rows[0].completeness
    assert stored is not None
    assert stored["state"] == K5_STATE_NOT_IMPLEMENTED
    assert stored["not_implemented"] is True
    assert stored["approximation"]
    assert stored["basis"] == "журнал предъявлений СОД"
    assert rows[0].data_state == K5_STATE_NOT_IMPLEMENTED


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_partial_envelope_with_data_is_partial(spine_session):
    """Есть предъявления, но СОД пометил их неполными — это `partial`, не `ok`."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = k5_body(
        project.code, "stage-ext-1", presentations=[_presentation()]
    )
    body["approximation"] = "в выгрузке только принятые протоколы"
    sod.bodies[PRESENTATIONS_PATH] = body

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_PARTIAL
    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_PARTIAL
    assert result.completeness.approximation
    assert result.accepted == 1
    # Факт при этом не теряется: неполнота — оговорка, а не обнуление.
    assert len(await bundle.outcome_repo.list_by_stage(stage.id)) == 1
    rows = await _k5_snapshots(bundle, stage)
    assert rows[0].data_state == K5_STATE_PARTIAL


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_full_envelope_still_ok(spine_session):
    """(в) Полноценный конверт работает как раньше."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies[PRESENTATIONS_PATH] = k5_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_OK
    assert result.accepted == 1
    assert result.duplicates == 0
    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_COMPLETE
    assert result.completeness.is_complete is True
    assert result.diagnostics == []
    assert len(result.presentations) == 1

    rows = await _k5_snapshots(bundle, stage)
    assert rows[0].data_state == K5_STATE_COMPLETE
    assert rows[0].completeness is not None
    assert rows[0].completeness["missing"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_http_501_is_unavailable_and_writes_nothing(spine_session):
    """(г) `501` по-прежнему штатная недоступность: без записи и без «ok»."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.status_codes[PRESENTATIONS_PATH] = 501

    with pytest.raises(SpineUnavailableError):
        await bundle.sync.pull_k5(stage.id)

    assert await _k5_snapshots(bundle, stage) == []
    assert await bundle.outcome_repo.list_by_stage(stage.id) == []


def test_parse_k5_reads_unknown_container_and_marker_forms():
    """Форма конверта не зашита: чужое имя перечня и вложенный маркер читаются."""
    base = k5_body("PRJ-1", "stage-ext-1", presentations=[_presentation()])

    # Имя контейнера не из контракта — перечень всё равно прочитан, а имя
    # попадает в диагностику (перечень полей К5 ещё не зафиксирован).
    renamed = dict(base)
    renamed["protocols"] = renamed.pop("presentations")
    snapshot = parse_k5_snapshot(renamed)
    assert [item.external_id for item in snapshot.presentations] == ["PR-1"]
    assert any("protocols" in line for line in snapshot.diagnostics)
    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_COMPLETE

    # Совсем незнакомое имя ключа: перечень распознан по строке предъявления.
    odd = {key: value for key, value in base.items() if key != "presentations"}
    odd["выгрузка"] = [_presentation(external_id="PR-9")]
    odd_snapshot = parse_k5_snapshot(odd)
    assert [item.external_id for item in odd_snapshot.presentations] == ["PR-9"]

    # Перечня нет вовсе — это пусто с причиной, а не ошибка разбора.
    empty = {
        key: value for key, value in base.items() if key != "presentations"
    }
    empty_snapshot = parse_k5_snapshot(empty)
    assert empty_snapshot.presentations == []
    assert empty_snapshot.completeness is not None
    assert empty_snapshot.completeness.state == K5_STATE_EMPTY
    assert empty_snapshot.completeness.reason

    # Маркер во вложенном блоке и булевой форме читается так же, как плоский.
    nested = {
        **empty,
        "meta": {"not_implemented": {"reason": "нет журнала предъявлений"}},
    }
    nested_snapshot = parse_k5_snapshot(nested)
    assert nested_snapshot.completeness is not None
    assert nested_snapshot.completeness.not_implemented is True
    assert "нет журнала предъявлений" in (
        nested_snapshot.completeness.reason or ""
    )

    as_state = {**empty, "status": "not_implemented"}
    state_snapshot = parse_k5_snapshot(as_state)
    assert state_snapshot.completeness is not None
    assert state_snapshot.completeness.not_implemented is True


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_facts_saved_when_container_renamed(spine_session):
    """B1: запись факта берёт строки из того же терпимого источника, что и разбор.

    Перечень под именем `protocols` (ровно сценарий, ради которого разбор стал
    терпимым) обязан дать настоящий факт: замечания на месте, исходник сохранён,
    а изменённое содержимое под тем же `external_id` — не дубль.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = k5_body(project.code, "stage-ext-1", presentations=[_presentation()])
    body["protocols"] = body.pop("presentations")
    sod.bodies[PRESENTATIONS_PATH] = body

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_OK
    assert result.accepted == 1
    stored = await bundle.outcome_repo.list_by_stage(stage.id)
    assert len(stored) == 1
    # Замечания не пусты и исходник есть: факт не «испорченный» (raw={}).
    assert [remark["external_id"] for remark in stored[0].remarks] == ["RM-1"]
    assert stored[0].raw.get("outcome") == "accepted_with_remarks"
    assert stored[0].payload_hash

    # Содержимое изменилось — это новое состояние факта, а не дубль.
    updated = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(
                remarks=[
                    {
                        "external_id": "RM-2",
                        "formulation": "Уточнить узел Б",
                        "severity": "major",
                        "section_code": "АР",
                        "due_date": "2026-05-25",
                    }
                ]
            )
        ],
    )
    updated["protocols"] = updated.pop("presentations")
    sod.bodies[PRESENTATIONS_PATH] = updated

    second = await bundle.sync.pull_k5(stage.id)

    assert second.status == PULL_STATUS_OK
    assert second.accepted == 1
    assert second.duplicates == 0
    facts = await bundle.outcome_repo.list_by_stage(stage.id)
    assert len(facts) == 2
    latest = max(facts, key=lambda fact: fact.received_at)
    assert [remark["external_id"] for remark in latest.remarks] == ["RM-2"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_nested_envelope_is_read(spine_session):
    """I1: конверт-обёртка `{"data": {"presentations": [...]}}` читается, не отказ."""
    base = k5_body("PRJ-1", "stage-ext-1", presentations=[_presentation()])
    nested = {
        key: value for key, value in base.items() if key != "presentations"
    }
    nested["data"] = {"presentations": base["presentations"]}

    snapshot = parse_k5_snapshot(nested)

    assert [item.external_id for item in snapshot.presentations] == ["PR-1"]
    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_COMPLETE
    assert any("data.presentations" in line for line in snapshot.diagnostics)

    # Та же вложенность через pull: данные не теряются и не дают `rejected`.
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    pull_body = k5_body(
        project.code, "stage-ext-1", presentations=[_presentation()]
    )
    pull_nested = {
        key: value for key, value in pull_body.items() if key != "presentations"
    }
    pull_nested["data"] = {"presentations": pull_body["presentations"]}
    sod.bodies[PRESENTATIONS_PATH] = pull_nested

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_OK
    assert result.accepted == 1
    assert len(await bundle.outcome_repo.list_by_stage(stage.id)) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_generic_list_is_not_taken_for_facts(spine_session):
    """I2: общий список (`items`) без признаков строки — не перечень предъявлений."""
    # Элементы состава: ни `external_id`, ни `outcome` — это чужой перечень.
    composition = [{"code": "АР", "name": "Архитектурные решения"}]
    base = k5_body("PRJ-1", "stage-ext-1", presentations=[])
    body = {key: value for key, value in base.items() if key != "presentations"}
    body["items"] = composition
    body["results"] = composition

    snapshot = parse_k5_snapshot(body)

    assert snapshot.presentations == []
    assert snapshot.completeness is not None
    assert snapshot.completeness.state == K5_STATE_EMPTY
    # Причина названа: перечня предъявлений в конверте нет.
    assert snapshot.completeness.reason

    # На уровне pull это «данных нет» с причиной, а не отказ и не «ok».
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    pull_base = k5_body(project.code, "stage-ext-1", presentations=[])
    pull_body = {
        key: value for key, value in pull_base.items() if key != "presentations"
    }
    pull_body["items"] = composition
    sod.bodies[PRESENTATIONS_PATH] = pull_body

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == PULL_STATUS_NOT_READY
    assert result.completeness is not None
    assert result.completeness.state == K5_STATE_EMPTY
    assert await bundle.outcome_repo.list_by_stage(stage.id) == []
