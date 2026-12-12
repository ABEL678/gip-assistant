"""Г10 (ред. 2.5 §5.8/§5.8.1): отчёт о покрытии разделов в снимке К3.

Проверяется: разбор всех пяти полей конверта и шести полей строки
`section_coverage[]`, сохранение снимка, обязательное правило §5.8.1 п. 4
(`uncovered_sections` = коды с `has_gap=true`) как **отказ**, а не тихий
пропуск, поведение при `coverage_applied=false` и отсутствии блока покрытия.
"""

from __future__ import annotations

import hashlib
from typing import Any, get_args

import pytest
from sqlalchemy import text

from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    SpineCallStatus,
    SpineContract,
)
from backend.src.domain.value_objects.spine import canonical_json
from backend.src.domain.value_objects.spine_pull import (
    KNOWN_K3_SECTION_STATES,
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    K3SectionState,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k3_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)

STAGE_EXTERNAL_ID = "stage-ext-1"


def coverage_block(
    *,
    applied: bool = True,
    scope: list[str] | None = None,
    rows: list[dict[str, Any]] | None = None,
    uncovered: list[str] | None = None,
    out_of_scope_waves: int = 0,
) -> dict[str, Any]:
    """Конверт покрытия §5.8 (неуказанные поля — штатные значения)."""
    if rows is None:
        rows = [
            {
                "code": "АР",
                "section_state": "active",
                "waves_count": 1,
                "increments_count": 2,
                "accepted_count": 1,
                "has_gap": False,
            },
            {
                "code": "КР",
                "section_state": "archived",
                "waves_count": 2,
                "increments_count": 0,
                "accepted_count": 0,
                "has_gap": True,
            },
        ]
    if uncovered is None:
        uncovered = [row["code"] for row in rows if row["has_gap"]]
    if scope is None and applied:
        scope = ["АР", "КР"]
    return {
        "coverage_applied": applied,
        "section_scope": scope,
        "section_coverage": rows if applied else None,
        "uncovered_sections": uncovered,
        "out_of_scope_waves": out_of_scope_waves,
    }


def k3_with_coverage(
    project_code: str, coverage: dict[str, Any] | None = None
) -> dict[str, Any]:
    body = k3_body(project_code, STAGE_EXTERNAL_ID)
    body.update(coverage_block() if coverage is None else coverage)
    return body


async def _setup(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id=STAGE_EXTERNAL_ID
    )
    return project, stage


async def _coverage_rows(bundle, stage_id):
    rows = await bundle.progress_repo.list_by_stage(
        stage_id, contract=SpineContract.K3
    )
    return [row for row in rows if row.external_id == STAGE_EXTERNAL_ID]


async def _count_progress(bundle, stage_id) -> int:
    return (
        await bundle.session.execute(
            text(
                "SELECT count(*) FROM stage_progress WHERE release_stage_id = :id"
            ),
            {"id": stage_id},
        )
    ).scalar_one()


async def _from_sod(bundle):
    logs = await bundle.log_repo.list_recent(50, contract=SpineContract.K3)
    return [entry for entry in logs if entry.direction.value == "from_sod"]


@pytest.mark.asyncio(loop_scope="function")
async def test_coverage_all_fields_parsed_and_stored(spine_session):
    """Все поля конверта и строки §5.8.1 разобраны и сохранены снимком."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(project.code)

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage_stored is True
    assert result.coverage_version is not None
    assert result.coverage_version.startswith("k3-sets-v1.")
    coverage = result.coverage
    assert coverage is not None
    assert coverage.coverage_applied is True
    assert coverage.section_scope == ["АР", "КР"]
    assert coverage.uncovered_sections == ["КР"]
    assert coverage.out_of_scope_waves == 0
    row = coverage.section_coverage[0]
    assert (
        row.code,
        row.section_state,
        row.waves_count,
        row.increments_count,
        row.accepted_count,
        row.has_gap,
    ) == ("АР", "active", 1, 2, 1, False)

    stored = await _coverage_rows(bundle, stage.id)
    assert len(stored) == 1
    snapshot = stored[0]
    assert snapshot.coverage_applied is True
    assert snapshot.section_scope == ["АР", "КР"]
    assert snapshot.uncovered_sections == ["КР"]
    assert snapshot.out_of_scope_waves == 0
    assert snapshot.section_coverage is not None
    assert snapshot.section_coverage[0] == {
        "code": "АР",
        "section_state": "active",
        "waves_count": 1,
        "increments_count": 2,
        "accepted_count": 1,
        "has_gap": False,
    }
    assert snapshot.section_coverage[1]["has_gap"] is True


@pytest.mark.asyncio(loop_scope="function")
async def test_invariant_violation_rejected_with_body_saved(spine_session):
    """§5.8.1 п. 4: расхождение uncovered ↔ has_gap — отказ, ответ в журнале."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(uncovered=["АР"]),  # has_gap только у КР
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "uncovered_sections" in result.diagnostics[0]
    assert await _count_progress(bundle, stage.id) == 0
    logs = await _from_sod(bundle)
    assert logs[0].status is SpineCallStatus.FAILED
    assert "uncovered_sections" in (logs[0].error or "")
    # Ответ сохранён целиком для разбора человеком.
    assert logs[0].response_body is not None
    assert logs[0].response_body["uncovered_sections"] == ["АР"]
    assert logs[0].response_body["section_coverage"][0]["code"] == "АР"


@pytest.mark.asyncio(loop_scope="function")
async def test_has_gap_inconsistent_with_increments_rejected(spine_session):
    """§5.8.1: `has_gap` ⇔ `increments_count = 0` — нарушение есть отказ."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [
        {
            "code": "АР",
            "section_state": "active",
            "waves_count": 1,
            "increments_count": 0,
            "accepted_count": 0,
            "has_gap": False,
        }
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР"], rows=rows, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "has_gap" in result.diagnostics[0]
    assert await _count_progress(bundle, stage.id) == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_coverage_not_applied_stored_explicitly(spine_session):
    """`coverage_applied=false`: строк нет, `out_of_scope_waves` сохранён."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(applied=False, scope=None, uncovered=[], out_of_scope_waves=3),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is not None
    assert result.coverage.coverage_applied is False
    assert result.coverage.section_scope is None
    assert result.coverage.section_coverage is None
    stored = await _coverage_rows(bundle, stage.id)
    assert len(stored) == 1
    assert stored[0].coverage_applied is False
    assert stored[0].section_scope is None
    assert stored[0].section_coverage is None
    assert stored[0].uncovered_sections == []
    assert stored[0].out_of_scope_waves == 3


@pytest.mark.asyncio(loop_scope="function")
async def test_empty_uncovered_sections_accepted(spine_session):
    """Пустой `uncovered_sections` — расхождения нет, отказ не выдаётся."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [
        {
            "code": "АР",
            "section_state": "active",
            "waves_count": 1,
            "increments_count": 1,
            "accepted_count": 0,
            "has_gap": False,
        }
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР"], rows=rows, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is not None
    assert result.coverage.uncovered_sections == []
    assert result.coverage.gapped_codes == []


@pytest.mark.asyncio(loop_scope="function")
async def test_out_of_scope_waves_stored_when_positive(spine_session):
    """Циклы вне области (§5.3.1) сохраняются числом, а не отбрасываются."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code, coverage_block(out_of_scope_waves=2)
    )

    await bundle.sync.pull_k3(stage.id)

    stored = await _coverage_rows(bundle, stage.id)
    assert stored[0].out_of_scope_waves == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_coverage_absent_applies_facts_with_diagnostic(spine_session):
    """Блок покрытия отсутствует: факты применяются, вопрос — в диагностике."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, STAGE_EXTERNAL_ID)

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is None
    assert result.coverage_stored is False
    assert any("отчёт о покрытии" in item for item in result.diagnostics)
    assert await _coverage_rows(bundle, stage.id) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_repeat_coverage_does_not_duplicate_snapshot(spine_session):
    """Повтор того же ответа: снимок покрытия не дублируется (§7.1)."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(project.code)

    first = await bundle.sync.pull_k3(stage.id)
    second = await bundle.sync.pull_k3(stage.id)

    assert first.coverage_stored is True
    assert second.coverage_stored is False
    assert len(await _coverage_rows(bundle, stage.id)) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_new_generated_at_does_not_create_new_snapshot(spine_session):
    """D2: версия — на факт, не на пакет (§7.1).

    Живой прогон К3 дал два снимка покрытия по одному и тому же факту:
    повторный pull приходил с новым `generated_at`, и версия, посчитанная от
    всего тела, отличалась. Здесь факт тот же, отличается только момент
    формирования снимка в СОД.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)

    first_body = k3_with_coverage(project.code)
    first_body["generated_at"] = "2026-12-12T19:43:56.604398Z"
    sod.bodies["/increments/"] = first_body
    first = await bundle.sync.pull_k3(stage.id)

    second_body = k3_with_coverage(project.code)
    second_body["generated_at"] = "2026-12-12T19:44:12.130893Z"
    sod.bodies["/increments/"] = second_body
    second = await bundle.sync.pull_k3(stage.id)

    assert first.coverage_stored is True
    assert second.coverage_stored is False
    assert second.status == PULL_STATUS_DUPLICATE
    # Одна строка-снимок покрытия: 1 комплект (`INC-1`) + покрытие этапа.
    assert len(await _coverage_rows(bundle, stage.id)) == 1
    assert await _count_progress(bundle, stage.id) == 2
    # Версия — по формуле контракта `<schema>.<sha256(canonical_json факта)
    # [:12]>`; факт — тело без `generated_at`. Величина получена здесь
    # независимо от кода сервиса, поэтому совпадение с версией СОД
    # (`k3-sets-v1.3480ef78bdcf` в живом прогоне) — проверка, а не тавтология.
    fact = {
        key: value
        for key, value in second_body.items()
        if key != "generated_at"
    }
    expected = (
        "k3-sets-v1."
        + hashlib.sha256(
            canonical_json(fact).encode("utf-8")
        ).hexdigest()[:12]
    )
    assert first.payload_version == second.payload_version == expected
    assert first.coverage_version == second.coverage_version == expected


@pytest.mark.asyncio(loop_scope="function")
async def test_coverage_without_increments_logged_as_applied(spine_session):
    """N1/N2: покрытие без комплектов — применение, а не «skipped».

    Живая проба (а) прогона К3: `increments[]` пуст, блок покрытия записан, а
    `spine_call_log.from_sod` получил `skipped` — для наблюдателя это «ничего
    не применено». `accepted` считает только комплекты (§5.8.1), поэтому факт
    применения покрытия должен быть виден отдельным полем ответа.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    body = k3_with_coverage(
        project.code, coverage_block(applied=False, uncovered=[])
    )
    body["increments"] = []
    sod.bodies["/increments/"] = body

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_OK
    assert result.accepted == 0
    assert result.coverage_stored is True
    assert len(await _coverage_rows(bundle, stage.id)) == 1
    logs = await _from_sod(bundle)
    assert logs
    assert logs[0].status is SpineCallStatus.OK


@pytest.mark.asyncio(loop_scope="function")
async def test_scope_change_creates_new_coverage_version(spine_session):
    """Смена области меняет версию снимка покрытия (§5.8 правило 3)."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(project.code)
    first = await bundle.sync.pull_k3(stage.id)

    rows = [
        {
            "code": "АР",
            "section_state": "active",
            "waves_count": 1,
            "increments_count": 2,
            "accepted_count": 1,
            "has_gap": False,
        }
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code, coverage_block(scope=["АР"], rows=rows, uncovered=[])
    )
    second = await bundle.sync.pull_k3(stage.id)

    assert second.coverage_stored is True
    assert second.coverage_version != first.coverage_version
    stored = await _coverage_rows(bundle, stage.id)
    assert len(stored) == 2
    assert stored[-1].section_scope == ["АР"]


@pytest.mark.asyncio(loop_scope="function")
async def test_increments_change_creates_new_fact_version(spine_session):
    """Сторож состава факта: изменение `increments[]` ОБЯЗАНО дать новую версию.

    Обратная сторона D2 (`test_new_generated_at_does_not_create_new_snapshot`):
    там требуется «волатильное на версию не влияет», здесь — «факт влияет».
    Сторож ставится на `VOLATILE_PAYLOAD_KEYS` (`value_objects/spine.py:67`):
    если её расширят ключом, производным от комплектов (`increments` или иным
    ключом верхнего уровня из состава факта), комплекты выпадут из хешируемого
    факта, обновления перестанут замечаться — pull по изменённому составу
    вернёт прежнюю версию, а прежние тесты останутся зелёными.

    Мутационная проверка (выполнена): `VOLATILE_PAYLOAD_KEYS =
    {"generated_at", "payload_version", "increments"}` роняет именно этот тест
    на первом же `assert second.payload_version != first.payload_version`.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(project.code)
    first = await bundle.sync.pull_k3(stage.id)
    assert first.status == PULL_STATUS_OK
    assert first.coverage_stored is True

    # Тот же этап, тот же блок покрытия — отличается только комплект:
    # статус `INC-1` стал `rejected`, момент смены статуса другой.
    body = k3_with_coverage(project.code)
    body["increments"][0]["status"] = "rejected"
    body["increments"][0]["status_changed_at"] = "2026-06-02T09:00:00+00:00"
    sod.bodies["/increments/"] = body
    second = await bundle.sync.pull_k3(stage.id)

    # 1. Версия факта и следующая из неё версия снимка покрытия изменились:
    #    комплекты входят в канонический JSON факта (§7.1 контракта).
    assert second.payload_version != first.payload_version
    assert second.coverage_version != first.coverage_version
    # 2. Изменение не потеряно и не превратилось в «ничего не применено».
    assert second.status == PULL_STATUS_OK
    assert second.accepted == 1
    assert second.duplicates == 0
    # 3. История строк append-only: у комплекта две версии, последняя —
    #    своя (не версия всего факта: у комплекта собственный хеш, §5.8.1).
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K3
    )
    inc_rows = [row for row in rows if row.external_id == "INC-1"]
    assert len(inc_rows) == 2
    assert inc_rows[-1].payload_version != inc_rows[0].payload_version
    assert inc_rows[-1].increment_status is IncrementStatus.REJECTED
    # 4. Снимок покрытия по новой версии тоже добавлен: 2 + 2 строки.
    assert await _count_progress(bundle, stage.id) == 4


@pytest.mark.asyncio(loop_scope="function")
async def test_missing_coverage_row_rejected_with_codes_and_body(spine_session):
    """П5: на каждый код эха обязана быть строка покрытия — пропуск есть отказ.

    Без этой проверки пропавший раздел не всплывает нигде: он не попадает
    ни в одну строку, `has_gap`/`uncovered_sections` о нём молчат, и система
    отчитывается «все разделы покрыты» — ложный успех.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    only_ar = [
        {
            "code": "АР",
            "section_state": "active",
            "waves_count": 1,
            "increments_count": 2,
            "accepted_count": 1,
            "has_gap": False,
        }
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        # В эхе два раздела, строка — только по АР; КР пропущен.
        coverage_block(scope=["АР", "КР"], rows=only_ar, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    # Отказ называет именно недостающий код.
    assert "['КР']" in result.diagnostics[0]
    assert "неполон" in result.diagnostics[0]
    assert await _count_progress(bundle, stage.id) == 0
    logs = await _from_sod(bundle)
    assert logs[0].status is SpineCallStatus.FAILED
    assert "КР" in (logs[0].error or "")
    # Тело ответа сохранено целиком — по нему видно, чего не хватало.
    assert logs[0].response_body is not None
    assert logs[0].response_body["section_scope"] == ["АР", "КР"]
    assert [row["code"] for row in logs[0].response_body["section_coverage"]] == [
        "АР"
    ]


@pytest.mark.asyncio(loop_scope="function")
async def test_full_coverage_rows_accepted(spine_session):
    """Happy path П5: строка на каждый код эха — разбор проходит."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР", "КР"]),  # строки по умолчанию — обе
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage_stored is True
    stored = await _coverage_rows(bundle, stage.id)
    assert stored[-1].section_scope == ["АР", "КР"]
    assert stored[-1].section_coverage is not None
    assert [row["code"] for row in stored[-1].section_coverage] == ["АР", "КР"]


@pytest.mark.asyncio(loop_scope="function")
async def test_applied_with_empty_scope_rejected_with_body(spine_session):
    """ГИП-4: `coverage_applied=true` + `section_scope=[]` — отказ, тело в журнале.

    Конверт «область применена и она пуста» самопротиворечив: до правки
    разбор ловил только `null`, пустой список проходил, проверка полноты
    (`missing=[]`) пропусков не находила, и снимок принимался с пустой
    областью — тот же ложный успех, ради устранения которого вводилась П5.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows: list[dict[str, Any]] = []
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(applied=True, scope=[], rows=rows, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    # Сообщение называет поле и фактическое значение.
    assert "section_scope" in result.diagnostics[0]
    assert "[]" in result.diagnostics[0]
    # Привязка к **этой** ветке отказа: «пусто» есть только в сообщении
    # пустого эха ГИП-4 (ни текст про `null`, ни П5 его не содержат), иначе
    # подмена причины отказа на соседнюю оставила бы тест зелёным.
    assert "(пусто)" in result.diagnostics[0]
    assert await _count_progress(bundle, stage.id) == 0
    logs = await _from_sod(bundle)
    assert logs[0].status is SpineCallStatus.FAILED
    assert "section_scope" in (logs[0].error or "")
    # Тело ответа сохранено целиком — тем же механизмом, что для §5.8.1 п. 4.
    assert logs[0].response_body is not None
    assert logs[0].response_body["coverage_applied"] is True
    assert logs[0].response_body["section_scope"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_applied_with_non_empty_scope_accepted(spine_session):
    """ГИП-4 (б): `applied=true` + непустой `section_scope` — проходит."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code, coverage_block(scope=["АР", "КР"])
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is not None
    assert result.coverage.coverage_applied is True
    assert result.coverage.section_scope == ["АР", "КР"]
    stored = await _coverage_rows(bundle, stage.id)
    assert len(stored) == 1
    assert stored[0].coverage_applied is True


@pytest.mark.asyncio(loop_scope="function")
async def test_not_applied_with_null_scope_accepted(spine_session):
    """ГИП-4 (в): `applied=false` + `section_scope=null` — штатный конверт."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(applied=False, scope=None, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is not None
    assert result.coverage.section_scope is None
    stored = await _coverage_rows(bundle, stage.id)
    assert len(stored) == 1
    assert stored[0].coverage_applied is False


@pytest.mark.asyncio(loop_scope="function")
async def test_not_applied_with_empty_scope_rejected(spine_session):
    """Обратная несогласованность: `applied=false` + `section_scope=[]` — отказ.

    Пустое эхо при неприменённой области — то же противоречие с другой
    стороны; штатный способ сказать «этап по всем разделам» — `null`.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(applied=False, scope=[], uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "section_scope" in result.diagnostics[0]
    assert await _count_progress(bundle, stage.id) == 0
    logs = await _from_sod(bundle)
    assert logs[0].status is SpineCallStatus.FAILED
    assert logs[0].response_body is not None
    assert logs[0].response_body["section_scope"] == []


# --- К3-4 вариант (б): третье состояние `section_state="missing"` -----------


def row(
    code: str,
    state: str,
    *,
    waves: int = 1,
    increments: int = 0,
    accepted: int = 0,
) -> dict[str, Any]:
    """Строка `section_coverage[]` с согласованным `has_gap` (§5.8.1)."""
    return {
        "code": code,
        "section_state": state,
        "waves_count": waves,
        "increments_count": increments,
        "accepted_count": accepted,
        "has_gap": increments == 0,
    }


@pytest.mark.asyncio(loop_scope="function")
async def test_missing_section_state_accepted_and_stored_as_is(spine_session):
    """(а) `missing` — известное состояние: принимается и хранится как `missing`.

    До К3-4 (б) приёмник знал два значения и складывал `missing` в
    «неизвестные»: факт сохранялся, но диагностика не отличала новое
    контрактное состояние от мусора. Теперь `missing` первоклассно.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [row("КР", "missing", waves=0)]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["КР"], rows=rows, uncovered=["КР"]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage is not None
    parsed = result.coverage.section_coverage[0]
    assert parsed.section_state == "missing"
    # Неизвестным не считается — иначе шум в диагностике на каждом снимке.
    assert parsed.section_state_known is True
    assert not any(
        "неизвестный section_state" in item for item in result.diagnostics
    )

    stored = await _coverage_rows(bundle, stage.id)
    assert stored[0].section_coverage[0]["section_state"] == "missing"


@pytest.mark.asyncio(loop_scope="function")
async def test_missing_section_state_distinct_from_archived(spine_session):
    """(б) `missing` не сливается с `archived`: различие видно на факте."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [row("АР", "archived"), row("КР", "missing")]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР", "КР"], rows=rows, uncovered=["АР", "КР"]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    archived, missing = result.coverage.section_coverage
    assert archived.section_is_archived is True
    assert archived.section_is_missing is False
    assert missing.section_is_missing is True
    assert missing.section_is_archived is False
    assert archived.section_state != missing.section_state

    stored = (await _coverage_rows(bundle, stage.id))[0].section_coverage
    assert [item["section_state"] for item in stored] == ["archived", "missing"]


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_fourth_section_state_still_tolerated(spine_session):
    """(в) Четвёртое значение (не из §5.8.1) приём не ломает — терпимость цела.

    ГИП-3 = «б»: неизвестное состояние остаётся диагностикой, а не отказом;
    иначе введение `missing` сделало бы расширение перечисления ломающим.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [row("КР", "dissolved", increments=1)]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["КР"], rows=rows, uncovered=[]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.coverage_stored is True
    parsed = result.coverage.section_coverage[0]
    assert parsed.section_state == "dissolved"
    assert parsed.section_state_known is False
    assert parsed.section_is_missing is False
    assert any(
        "неизвестный section_state 'dissolved'" in item
        for item in result.diagnostics
    )

    stored = (await _coverage_rows(bundle, stage.id))[0].section_coverage
    assert stored[0]["section_state"] == "dissolved"


@pytest.mark.asyncio(loop_scope="function")
async def test_missing_section_state_keeps_coverage_arithmetic(spine_session):
    """(г) Арифметика СОД не пересчитывается, инвариант `uncovered == has_gap` цел.

    `missing` меняет только метку состояния: `has_gap`/`increments_count`/
    `waves_count` приходят от СОД как есть, и правило §5.8.1 п. 4 продолжает
    отклонять расхождение — приёмник ничего не достраивает.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    rows = [
        row("АР", "missing", waves=3, increments=2, accepted=1),
        row("КР", "missing", waves=0),
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР", "КР"], rows=rows, uncovered=["КР"]),
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    coverage = result.coverage
    assert coverage.uncovered_sections == ["КР"]
    assert coverage.gapped_codes == ["КР"]
    by_code = {item.code: item for item in coverage.section_coverage}
    # Счётчики — ровно то, что прислал СОД.
    assert (
        by_code["АР"].waves_count,
        by_code["АР"].increments_count,
        by_code["АР"].accepted_count,
        by_code["АР"].has_gap,
    ) == (3, 2, 1, False)
    assert by_code["КР"].has_gap is True
    # Состояние `missing` не делает раздел «непокрытым» само по себе.
    assert by_code["АР"].section_is_missing is True
    assert by_code["АР"].has_gap is False

    # Нарушение инварианта по-прежнему отказ, в том числе у `missing`.
    broken = [
        row("АР", "missing", waves=3, increments=2),
        row("КР", "missing", waves=0),
    ]
    broken[0]["has_gap"] = True
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР", "КР"], rows=broken, uncovered=["АР", "КР"]),
    )
    rejected = await bundle.sync.pull_k3(stage.id)

    assert rejected.status == PULL_STATUS_REJECTED
    assert "has_gap" in rejected.diagnostics[0]

    # Сверка `uncovered_sections` ↔ `has_gap`-множество (§5.8.1 п. 4) на
    # строках со `section_state="missing"` — отдельно от правила «`has_gap` ⇔
    # `increments_count = 0`»: здесь счётчики и `has_gap` согласованы по
    # строкам (обе строки без `has_gap`), а расходится только эхо непокрытых
    # разделов. Отказ обязан прийти из сверки, а не из правила счёта.
    mismatched = [
        row("АР", "missing", waves=3, increments=2, accepted=1),
        row("КР", "missing", waves=1, increments=1, accepted=1),
    ]
    sod.bodies["/increments/"] = k3_with_coverage(
        project.code,
        coverage_block(scope=["АР", "КР"], rows=mismatched, uncovered=["АР"]),
    )
    unmatched = await bundle.sync.pull_k3(stage.id)

    assert unmatched.status == PULL_STATUS_REJECTED
    assert "uncovered_sections" in unmatched.diagnostics[0]
    # Причина — именно сверка множеств, а не правило счёта `has_gap`.
    assert "не совпадает с разделами" in unmatched.diagnostics[0]
    assert "пропущены []" in unmatched.diagnostics[0]


def test_k3_section_state_literal_matches_known_set():
    """Страж: `K3SectionState` и `KNOWN_K3_SECTION_STATES` — один перечень.

    `Literal` обслуживает аннотации и читаемость, `frozenset` — рантайм-приём
    (значение вне набора сохраняется с диагностикой, а не теряется). Два
    параллельных перечня расходятся молча, поэтому новое состояние контракта
    (§5.8.1) обязано попасть в оба — иначе падает этот тест, а не отчёт.
    """
    assert set(get_args(K3SectionState)) == set(KNOWN_K3_SECTION_STATES)
