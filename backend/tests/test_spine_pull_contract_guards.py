"""Сторожа T2 (SPINE_CONTRACTS_K1_K5 ред. 2.7): версия факта и 404/400 СОД.

Два предмета, оба — приёмная сторона pull К3/К4/К5:

1. **`payload_version` (дополнение к ред. 2.7, §4.1/§4.2).** Вход хеша —
   **весь конверт**, кроме `generated_at` и самого `payload_version`.
   `fact_payload_version` обязан отбрасывать ровно эти два ключа: любое
   другое поле (включая незнакомое конверту) меняет версию, иначе
   обновление факта прошло бы мимо идемпотентности. Канонизация — тот же
   канонический JSON (`sort_keys`, без пробелов, `ensure_ascii=False`).
2. **404/400 СОД на pull (§2.3).** `404 not_found` (этап, которого СОД не
   получал) и `400 validation_error` (негодный `release_stage_external_id`)
   — ошибки ответа, а не «данных нет»: факт не пишется, ошибка поднимается
   вызывающему. Это не `501` и не частичный `200`: «пусто» за факт не
   выдаётся.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from backend.src.domain.ports.spine_port import (
    SpineNotFoundError,
    SpinePayloadRejectedError,
)
from backend.src.domain.services.spine_sync_service import (
    PULL_QUERY_PARAM,
    pull_query_params,
)
from backend.src.domain.value_objects.enums import SpineContract
from backend.src.domain.value_objects.spine import (
    VOLATILE_PAYLOAD_KEYS,
    fact_payload,
    fact_payload_version,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k4_body,
    k5_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)

#: Пути pull-контрактов (SPINE_CONTRACTS ред. 2.7, §4).
_PULL_CASES = [
    ("k3", "/increments/"),
    ("k4", "/speed/"),
    ("k5", "/presentations/"),
]

#: К4/К5 через путь `_start_pull` → сохранение в БД (MINOR-3):
#: (контракт, схема, фабрика конверта, путь СОД).
_ENVELOPE_VERSION_CASES = [
    ("k4", "k4-speed-v1", k4_body, "/speed/"),
    ("k5", "k5-presentations-v1", k5_body, "/presentations/"),
]


def _envelope_version(schema: str, envelope: dict) -> str:
    """Независимый эталон: `<schema>.<sha256[:12]>` всего конверта без
    `generated_at` и `payload_version` (канонический JSON, sort_keys)."""
    fact = {
        key: value
        for key, value in envelope.items()
        if key not in ("generated_at", "payload_version")
    }
    canonical = json.dumps(
        fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"{schema}.{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:12]}"


async def _seed(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    return project, stage


async def _stage_progress_rows(bundle, stage_id, contract: str):
    rows = await bundle.progress_repo.list_by_stage(
        stage_id, contract=SpineContract[contract.upper()]
    )
    return [row for row in rows if row.external_id == "stage-ext-1"]


def _k4_envelope() -> dict:
    """Конверт К4 по схеме §4.1: конверт + summary + cycles + перечень."""
    return {
        "schema_version": "k4-speed-v1",
        "project_code": "PRJ-1",
        "release_stage_external_id": "stage-ext-1",
        "generated_at": "2026-12-20T10:00:00Z",
        "payload_version": "k4-speed-v1.0123456789ab",
        "summary": {"cycles_total": 2, "norm_hours_per_accepted_cycle": "60.25"},
        "cycles": [{"wave_id": 11, "tasks_count": 4, "norm_hours": "100.00"}],
        "not_implemented": [
            {"field": "burn_up", "reason": "остаток Ф2.2"},
        ],
    }


def test_volatile_keys_are_exactly_generated_at_and_payload_version():
    """Сторож: `VOLATILE_PAYLOAD_KEYS` — ровно два ключа дополнения 2.7.

    Расширение множества (например, `summary` или `increments`) выкинуло бы
    факт из хеша и убило бы идемпотентность; сужение — сделало бы
    `generated_at`/`payload_version` частью версии и плодило бы снимки на
    холостом повторе.
    """
    assert VOLATILE_PAYLOAD_KEYS == frozenset(
        {"generated_at", "payload_version"}
    )


@pytest.mark.parametrize("schema", ["k4-speed-v1", "k5-presentations-v1"])
def test_fact_payload_version_is_canonical_hash_of_whole_envelope(schema):
    """Версия = `<schema>.<sha256[:12]>` канонического JSON всего конверта
    без `generated_at` и `payload_version` — считаем независимо здесь."""
    envelope = _k4_envelope()
    fact = {
        key: value
        for key, value in envelope.items()
        if key not in ("generated_at", "payload_version")
    }
    canonical = json.dumps(
        fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = f"{schema}.{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:12]}"

    assert fact_payload(envelope) == fact
    assert fact_payload_version(schema, envelope) == expected


def test_fact_payload_version_ignores_only_two_volatile_fields():
    """`generated_at` и `payload_version` версию не меняют; всё прочее — меняет."""
    schema = "k4-speed-v1"
    base = _k4_envelope()
    version = fact_payload_version(schema, base)

    for key in ("generated_at", "payload_version"):
        changed = {**base, key: "другое значение"}
        assert fact_payload_version(schema, changed) == version, key

    # Каждый фактовый ключ конверта (и незнакомый конверту тоже) входит в хеш.
    mutations: list[tuple[str, object]] = [
        ("schema_version", "k4-speed-v2"),
        ("project_code", "PRJ-2"),
        ("release_stage_external_id", "stage-ext-2"),
        ("summary", {"cycles_total": 3}),
        ("cycles", []),
        ("not_implemented", []),
        ("unknown_envelope_field", "новое поле неизвестно конверту"),
    ]
    for key, value in mutations:
        changed = {**base, key: value}
        assert fact_payload_version(schema, changed) != version, key


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(("contract", "path"), _PULL_CASES)
@pytest.mark.parametrize(
    ("status", "error"),
    [(404, SpineNotFoundError), (400, SpinePayloadRejectedError)],
    ids=["404-unknown-stage", "400-bad-param"],
)
async def test_sod_404_400_on_pull_raises_and_writes_no_fact(
    spine_session, contract, path, status, error
):
    """404/400 СОД: ошибка поднимается, факты этапа не пишутся."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    # Мок отвечает по подстроке пути — тела фикстур не нужны.
    sod.status_codes[path] = status

    with pytest.raises(error):
        await getattr(bundle.sync, f"pull_{contract}")(stage.id)

    # Запрос ушёл один раз с обязательным параметром этапа (§4).
    assert len(sod.requests) == 1
    request = sod.requests[0]
    assert request.method == "GET"
    assert request.url.params[PULL_QUERY_PARAM] == "stage-ext-1"
    assert pull_query_params("stage-ext-1") == {
        PULL_QUERY_PARAM: "stage-ext-1"
    }

    # Фактов нет: ни строки stage_progress, ни исходов К5.
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract[contract.upper()]
    )
    assert rows == []
    assert await bundle.outcome_repo.list_by_stage(stage.id) == []
    # И записи применения из СОД (`from_sod`) нет — отказ не «применён».
    logs = await bundle.log_repo.list_recent(
        50, contract=SpineContract[contract.upper()]
    )
    assert all(log.direction.value == "to_sod" for log in logs)
    assert [log.http_status for log in logs] == [status]


# ---------------------------------------------------------------------------
# MINOR-3: `payload_version` считается от всего конверта на пути `_start_pull`
# (К4 и К5, реальная БД) — не только хелпером `fact_payload_version`.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    ("contract", "schema", "body_factory", "path"), _ENVELOPE_VERSION_CASES
)
async def test_pull_k4_k5_stores_envelope_version_from_whole_envelope(
    spine_session, contract, schema, body_factory, path
):
    """Сохранённая и возвращённая версия К4/К5 = хешу всего конверта.

    `generated_at` и объявленный источником `payload_version` в хеш не входят;
    всё остальное (включая незнакомое конверту поле) — входит. Эталон
    считается здесь независимо от кода сервиса.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _seed(bundle)
    body = body_factory(project.code, "stage-ext-1")
    body["generated_at"] = "2026-12-20T10:00:00Z"
    # Значение источника намеренно неверное: ГИП считает версию сам.
    body["payload_version"] = f"{schema}.000000000000"
    body["unknown_envelope_field"] = {"note": "поле будущей версии"}
    sod.bodies[path] = body
    expected = _envelope_version(schema, body)

    result = await getattr(bundle.sync, f"pull_{contract}")(stage.id)

    assert result.payload_version == expected
    assert result.payload_version != body["payload_version"]
    rows = await _stage_progress_rows(bundle, stage.id, contract)
    assert len(rows) == 1
    assert rows[0].payload_version == expected

    # Те же два волатильных поля с другими значениями версию не меняют.
    same = body_factory(project.code, "stage-ext-1")
    same["generated_at"] = "2030-01-01T00:00:00Z"
    same["payload_version"] = f"{schema}.ffffffffffff"
    same["unknown_envelope_field"] = {"note": "поле будущей версии"}
    assert _envelope_version(schema, same) == expected


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    ("contract", "schema", "body_factory", "path"), _ENVELOPE_VERSION_CASES
)
async def test_pull_k4_k5_any_other_envelope_key_changes_stored_version(
    spine_session, contract, schema, body_factory, path
):
    """Изменение любого иного ключа (даже незнакомого) меняет сохранённую версию.

    Иначе обновление факта прошло бы мимо идемпотентности: строка с новой
    версией должна появиться в `stage_progress` К4/К5.
    """
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _seed(bundle)
    pull = getattr(bundle.sync, f"pull_{contract}")

    first_body = body_factory(project.code, "stage-ext-1")
    first_body["generated_at"] = "2026-12-20T10:00:00Z"
    first_body["payload_version"] = f"{schema}.111111111111"
    sod.bodies[path] = first_body
    first = await pull(stage.id)

    second_body = body_factory(project.code, "stage-ext-1")
    second_body["generated_at"] = "2026-12-20T10:00:00Z"
    second_body["payload_version"] = f"{schema}.222222222222"
    second_body["unknown_envelope_field"] = "новое поле"
    sod.bodies[path] = second_body
    second = await pull(stage.id)

    expected_first = _envelope_version(schema, first_body)
    expected_second = _envelope_version(schema, second_body)
    assert first.payload_version == expected_first
    assert second.payload_version == expected_second
    assert expected_second != expected_first

    rows = await _stage_progress_rows(bundle, stage.id, contract)
    assert {row.payload_version for row in rows} == {
        expected_first,
        expected_second,
    }
