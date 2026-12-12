"""Закрытие двух дефектов зеркала К0: стадия из снимка и признаки задания.

Контракт спайна ред. 2.5, §3.1 (снимок и `object_type_source`), §3.2 (`origin`,
`assigned_by_label`, `assigned_at`), §3.4 (СОД побеждает), §8 Г4/Г5 (стадия и
признаки приходят из СОД; ГИП источником не становится).

Что проверяется:

- **стадия проекта применяется** из `project_stage` снимка К0-a (`PP`/`PD`/
  `RD`), legacy-код `P` нормализуется в `PD`; неизвестная стадия (в т.ч.
  исключённая `ЭП`/`EP`) отклоняет снимок целиком — без `500`, без записи и
  без подмены на `PD`;
- **признаки задания** сохраняются: `object_type_source` (`sod`/`gip`) у
  проекта, `origin` (`preset`/`manual`/`assigned`) и спутники `assigned_*` у
  разделов;
- **СОД побеждает** (§3.4): локальная правка стадии, признака типа объекта и
  признаков раздела перекрывается следующим pull; снятие признака задания на
  стороне СОД доходит до ГИП (`assigned_*` → `null`);
- наружу (диагностика, ответ) **не уходят UUID**, только человекочитаемые
  значения.

Мок-СОД — `SodMock` (httpx.MockTransport), реальная БД с savepoint-изоляцией.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.value_objects.enums import (
    ObjectType,
    ObjectTypeSource,
    SectionMirrorState,
    SectionOrigin,
    SpineCallStatus,
    SpineContract,
    StageType,
)
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k0_sections_body,
    make_pull_bundle,
    seed_project,
)

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)

#: Момент задания ГИП — в конверте снимка (§3.2) и после разбора.
_ASSIGNED_AT = "2026-12-15T09:30:00+00:00"
_ASSIGNED_AT_PARSED = datetime(2026, 12, 15, 9, 30, tzinfo=UTC)


def _assigned_section(code: str = "АР", order: int = 2) -> dict:
    """Строка снимка, заведённая заданием ГИП (§3.2, §3.7)."""
    return {
        "code": code,
        "name": "Архитектурные решения",
        "order": order,
        "state": "active",
        "origin": "assigned",
        "assigned_by_label": "Иванов И.И.",
        "assigned_at": _ASSIGNED_AT,
        "canonical_mark": "АР",
        "payload_version": "k0-sections-v1.bbb222bbb222",
        "updated_at": "2026-12-15T09:30:00+00:00",
    }


def _preset_section(code: str = "ПЗ", order: int = 1) -> dict:
    return {
        "code": code,
        "name": "Пояснительная записка",
        "order": order,
        "state": "active",
        "origin": "preset",
        "canonical_mark": None,
        "payload_version": "k0-sections-v1.aaa111aaa111",
        "updated_at": "2026-05-01T09:00:00+00:00",
    }


async def _mirror(bundle, project_id) -> dict[str, ProjectSection]:
    rows = await bundle.section_repo.list_by_project(project_id)
    return {row.code: row for row in rows}


async def _inbound_rows(bundle, external_id: str):
    """Строки журнала применения (`from_sod`) по одному идентификатору."""
    log_repo = SqlAlchemySpineCallLogRepository(bundle.session)
    entries = await log_repo.list_recent(
        30, contract=SpineContract.K0, external_id=external_id
    )
    return [entry for entry in entries if entry.direction.value == "from_sod"]


# ----------------------------------------------------------------------
# Стадия проекта: применяется из снимка (§3.1, §3.4, §8 Г4/Г5)
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_stage_from_snapshot_is_applied(spine_session):
    """`project_stage` снимка пишется в проект, исход виден в результате."""
    project = await seed_project(spine_session)  # стадия PD
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, project_stage="RD"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.stage == StageType.RD.value
    assert result.stage_changed is True
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.stage == StageType.RD, "стадия проекта — значение снимка СОД"
    assert any(
        "стадия проекта применена" in line for line in result.diagnostics
    ), "применение стадии обязано быть видно в диагностике"


@pytest.mark.asyncio(loop_scope="function")
async def test_stage_legacy_code_p_is_applied_as_pd(spine_session):
    """Legacy `P` (§1.3 п. 4) применяется как `PD`, а не отвергается и не `P`."""
    project = await seed_project(spine_session)
    project.stage = StageType.RD.value
    await spine_session.flush()
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, project_stage="P"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.stage == StageType.PD.value
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.stage == StageType.PD
    assert fresh.stage_raw is None, "`P` в зеркало не пишется"


@pytest.mark.asyncio(loop_scope="function")
async def test_same_stage_is_not_reported_as_changed(spine_session):
    """Стадия совпала со снимком (`P` → `PD`) — записи нет, `duplicate`."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, project_stage="P"
    )
    bundle = make_pull_bundle(spine_session, sod)

    first = await bundle.sync.pull_sections(project.code)
    second = await bundle.sync.pull_sections(project.code)

    assert first.stage_changed is False
    assert second.status == PULL_STATUS_DUPLICATE
    assert second.stage_changed is False
    assert not any(
        "стадия проекта применена" in line for line in second.diagnostics
    )


@pytest.mark.parametrize("unknown_stage", ["ЭП", "EP", "P2", "проект"])
@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_rejected_without_writes(
    spine_session, unknown_stage
):
    """Неизвестная стадия — внятный отказ: 422-исход, не `500`, не подмена."""
    project = await seed_project(spine_session)  # PD
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, project_stage=unknown_stage
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert result.stage is None, "отклонённый снимок стадию не применяет"
    assert result.stage_changed is False
    assert any("стадия" in line for line in result.diagnostics)
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.stage == StageType.PD, "подмены стадии нет — она осталась PD"
    assert await _mirror(bundle, project.id) == {}, "ноль записи (§3.4)"
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.FAILED
    assert "стади" in (rows[0].error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_local_stage_edit_overwritten_by_next_pull(spine_session):
    """§3.4: ручная смена стадии в ГИП перекрывается снимком СОД."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, project_stage="RD"
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    local = await bundle.project_repo.get_by_id(project.id)
    local.stage = StageType.PP
    await bundle.project_repo.save(local)
    again = await bundle.sync.pull_sections(project.code)

    assert again.stage_changed is True
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.stage == StageType.RD, "СОД побеждает локальную правку"


# ----------------------------------------------------------------------
# `object_type_source` — кем задан тип объекта (§3.1, §3.4, Г5)
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_object_type_source_saved(spine_session):
    """`object_type_source="gip"` сохраняется: признак задания из СОД."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type="linear", object_type_source="gip"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is ObjectType.LINEAR
    assert fresh.object_type_source is ObjectTypeSource.GIP
    assert result.object_type_source is ObjectTypeSource.GIP


@pytest.mark.asyncio(loop_scope="function")
async def test_object_type_source_absent_keeps_known_source(spine_session):
    """«Не сообщили» (`null`/нет поля) известный признак не стирает."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type_source="sod"
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    body = k0_sections_body(project.code)
    del body["object_type_source"]
    sod.bodies["sections"] = body
    second = await bundle.sync.pull_sections(project.code)

    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type_source is ObjectTypeSource.SOD
    assert second.status == PULL_STATUS_DUPLICATE


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_object_type_source_rejected(spine_session):
    """Непустое неизвестное значение — отказ снимка, а не «не задано»."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type_source="person"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert any("object_type_source" in line for line in result.diagnostics)
    assert await _mirror(bundle, project.id) == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_local_object_type_source_edit_overwritten(spine_session):
    """§3.4: ручная правка признака в ГИП перекрывается значением СОД."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type_source="sod"
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    local = await bundle.project_repo.get_by_id(project.id)
    local.object_type_source = ObjectTypeSource.GIP
    await bundle.project_repo.save(local)
    again = await bundle.sync.pull_sections(project.code)

    assert again.status == PULL_STATUS_OK
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type_source is ObjectTypeSource.SOD


# ----------------------------------------------------------------------
# `origin` и `assigned_*` у разделов (§3.2, §3.4)
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_section_origin_and_assigned_traits_saved(spine_session):
    """`origin="assigned"` + `assigned_by_label`/`assigned_at` сохраняются."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[_preset_section(), _assigned_section()]
    )
    bundle = make_pull_bundle(spine_session, sod)

    first = await bundle.sync.pull_sections(project.code)

    assert first.created == 2
    mirror = await _mirror(bundle, project.id)
    assert mirror["ПЗ"].origin is SectionOrigin.PRESET
    assert mirror["ПЗ"].assigned_by_label is None
    assert mirror["ПЗ"].assigned_at is None
    assert mirror["АР"].origin is SectionOrigin.ASSIGNED
    assert mirror["АР"].assigned_by_label == "Иванов И.И."
    assert mirror["АР"].assigned_at == _ASSIGNED_AT_PARSED
    assert mirror["АР"].mirror_state is SectionMirrorState.ACTIVE

    # Повтор того же снимка — не «ok с нулём»: признаки сравниваются
    # значением (в т.ч. момент задания), а не перезаписываются вслепую.
    second = await bundle.sync.pull_sections(project.code)
    assert second.status == PULL_STATUS_DUPLICATE
    assert second.updated == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_local_section_traits_overwritten_by_next_pull(spine_session):
    """§3.4: локальная правка признаков раздела не выживает."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[_assigned_section()]
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    repo = SqlAlchemyProjectSectionRepository(spine_session)
    local = (await _mirror(bundle, project.id))["АР"]
    local.origin = SectionOrigin.MANUAL
    local.assigned_by_label = "Своё имя"
    local.assigned_at = None
    await repo.save(local)
    again = await bundle.sync.pull_sections(project.code)

    assert again.updated == 1
    fresh = (await _mirror(bundle, project.id))["АР"]
    assert fresh.origin is SectionOrigin.ASSIGNED
    assert fresh.assigned_by_label == "Иванов И.И."
    assert fresh.assigned_at == _ASSIGNED_AT_PARSED


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_traits_removed_when_origin_becomes_manual(
    spine_session,
):
    """Ручная правка в СОД снимает признак задания (§3.7): спутники → `null`."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[_assigned_section()]
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    manual = _assigned_section()
    manual["origin"] = "manual"
    manual.pop("assigned_by_label")
    manual.pop("assigned_at")
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[manual]
    )
    again = await bundle.sync.pull_sections(project.code)

    assert again.status == PULL_STATUS_OK
    assert again.updated == 1
    fresh = (await _mirror(bundle, project.id))["АР"]
    assert fresh.origin is SectionOrigin.MANUAL
    assert fresh.assigned_by_label is None, "у manual признака задания нет"
    assert fresh.assigned_at is None


@pytest.mark.asyncio(loop_scope="function")
async def test_absent_origin_keeps_known_traits(spine_session):
    """Поля `origin` нет — известное происхождение не стирается."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[_assigned_section()]
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    bare = _assigned_section()
    bare.pop("origin")
    bare.pop("assigned_by_label")
    bare.pop("assigned_at")
    sod.bodies["sections"] = k0_sections_body(
        project.code, sections=[bare]
    )
    second = await bundle.sync.pull_sections(project.code)

    assert second.status == PULL_STATUS_DUPLICATE
    fresh = (await _mirror(bundle, project.id))["АР"]
    assert fresh.origin is SectionOrigin.ASSIGNED
    assert fresh.assigned_by_label == "Иванов И.И."


@pytest.mark.asyncio(loop_scope="function")
async def test_stage_and_traits_response_has_no_uuid(spine_session):
    """Наружу — только человекочитаемые значения, без UUID (§0.3 п. 2)."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code,
        project_stage="RD",
        object_type="residential",
        object_type_source="gip",
        sections=[_assigned_section()],
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    text = " ".join(result.diagnostics)
    assert _UUID_RE.findall(text) == []
    assert result.stage == StageType.RD.value
    assert result.object_type_source is ObjectTypeSource.GIP
    row = (await _mirror(bundle, project.id))["АР"]
    assert _UUID_RE.findall(row.assigned_by_label or "") == []
