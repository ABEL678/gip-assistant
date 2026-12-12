"""Тесты зеркала К0 (состав разделов К0-a и пресет-образец К0-b, ред. 2.1).

Проверяется то, что контракт называет обязательным для ГИП (правка П1):

- `project_sections` — **зеркало**, а не собственная правда: применение снимка
  перезаписывает `name`/`order`, локальная правка раздела не выживает (§3.4);
- раздел, исчезнувший из снимка, **не удаляется**, а помечается `archived`;
  если на код ссылаются факты ГИП — `orphan_referenced` плюс диагностика;
- отклонённый конверт не меняет зеркало ни на строку (атомарность §3.4);
- повторный тот же снимок не применяется второй раз (`duplicate`);
- `object_type` проекта — зеркало значения СОД (Г4).

Мок-СОД — существующий `SodMock` (httpx.MockTransport), сети нет.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.backlog_item import BacklogItemModel
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.ports.spine_port import SpinePort, SpineRequest
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_sync_service import SpineSyncService
from backend.src.domain.value_objects.enums import (
    ObjectType,
    SectionMirrorState,
    SpineCallStatus,
    SpineContract,
    StageType,
)
from backend.src.domain.value_objects.spine_mirror import MIRROR_STATUS_SKIPPED
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_NOT_FOUND,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    PULL_STATUS_UNAVAILABLE,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k0_preset_body,
    k0_sections_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)


async def _mirror(bundle, project_id) -> dict[str, ProjectSection]:
    rows = await bundle.section_repo.list_by_project(project_id)
    return {row.code: row for row in rows}


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_creates_mirror_and_object_type(spine_session):
    """К0-a: состав создаётся, тип объекта проекта — зеркало СОД (Г4)."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    mirror = await _mirror(bundle, project.id)
    assert sorted(mirror) == ["АР", "ПЗ"]
    assert mirror["АР"].name == "Архитектурные решения"
    assert all(
        row.mirror_state is SectionMirrorState.ACTIVE
        for row in mirror.values()
    )
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is ObjectType.RESIDENTIAL
    assert result.payload_version == "k0-sections-v1.abc123abc123"
    assert result.contract is SpineContract.K0


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_overwrites_local_edit(spine_session):
    """§3.4: локальная правка раздела не выживает — СОД побеждает."""
    project = await seed_project(spine_session)
    await SqlAlchemyProjectSectionRepository(spine_session).save(
        ProjectSection(
            project_id=project.id,
            code="АР",
            name="Наше местное название",
            order=99,
        )
    )
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.created == 1
    assert result.updated == 1
    mirror = await _mirror(bundle, project.id)
    assert mirror["АР"].name == "Архитектурные решения"
    assert mirror["АР"].order == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_same_snapshot_is_duplicate(spine_session):
    """§3.4: снимок, равный зеркалу, второй раз не применяется."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    await bundle.sync.pull_sections(project.code)
    second = await bundle.sync.pull_sections(project.code)

    assert second.status == PULL_STATUS_DUPLICATE
    assert not second.changed
    assert second.created == second.updated == 0
    assert "повторное применение пропущено" in second.diagnostics[0]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_missing_code_archived_not_deleted(spine_session):
    """§3.4: код исчез из снимка — строка остаётся, состояние `archived`."""
    project = await seed_project(spine_session)
    await SqlAlchemyProjectSectionRepository(spine_session).save(
        ProjectSection(project_id=project.id, code="СХ", name="Схема", order=3)
    )
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.archived == 1
    mirror = await _mirror(bundle, project.id)
    assert "СХ" in mirror, "строку зеркала физически не удаляем"
    assert mirror["СХ"].mirror_state is SectionMirrorState.ARCHIVED


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_referenced_missing_code_is_orphan(spine_session):
    """§3.4: код без пары, но используемый фактами ГИП — блокирующая диагностика."""
    project = await seed_project(spine_session)
    stage = await seed_stage(spine_session, project.id)
    spine_session.add(
        BacklogItemModel(
            id=uuid4(),
            project_id=project.id,
            release_stage_id=stage.id,
            formulation="Работы по схеме планировки",
            estimate_norm_hours=Decimal("8.00"),
            priority=2,
            section_code="СХ",
            order_index=1,
        )
    )
    await spine_session.flush()
    await SqlAlchemyProjectSectionRepository(spine_session).save(
        ProjectSection(project_id=project.id, code="СХ", name="Схема", order=3)
    )
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.orphan_referenced == 1
    assert result.archived == 0
    mirror = await _mirror(bundle, project.id)
    assert mirror["СХ"].mirror_state is SectionMirrorState.ORPHAN_REFERENCED
    assert any("СХ" in line and "миграция" in line for line in result.diagnostics)


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_unknown_schema_rejected_without_writes(
    spine_session,
):
    """Неизвестная схема — отказ целиком: ни строки в зеркале."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, schema="k0-sections-v2"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert "неизвестная версия схемы" in result.diagnostics[0]
    assert await _mirror(bundle, project.id) == {}
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is None


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_duplicate_codes_rejected(spine_session):
    """Два раздела с одним кодом — ошибка данных СОД, снимок не принимается."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code,
        sections=[
            {"code": "АР", "name": "Один", "order": 1, "state": "active"},
            {"code": "АР", "name": "Другой", "order": 2, "state": "active"},
        ],
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert "повторяющиеся коды" in result.diagnostics[0]
    assert await _mirror(bundle, project.id) == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_other_project_rejected(spine_session):
    """Снимок чужого проекта не применяется к нашему зеркалу."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body("OTHER-CODE")
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert "другому проекту" in result.diagnostics[0]
    assert await _mirror(bundle, project.id) == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_missing_project_rejected(spine_session):
    """Проекта с таким кодом нет — pull не начинается."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections("NO-SUCH-PROJECT")

    assert result.status == PULL_STATUS_REJECTED
    assert "проект не найден" in result.diagnostics[0]
    assert sod.requests == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_journal_has_inbound_record(spine_session):
    """Применение снимка оставляет ровно одну строку `from_sod` по К0."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code)
    bundle = make_pull_bundle(spine_session, sod)

    await bundle.sync.pull_sections(project.code)

    log_repo = SqlAlchemySpineCallLogRepository(spine_session)
    entries = await log_repo.list_recent(
        20, contract=SpineContract.K0, external_id=project.code
    )
    inbound = [entry for entry in entries if entry.direction.value == "from_sod"]
    assert len(inbound) == 1
    assert inbound[0].payload_version == "k0-sections-v1.abc123abc123"


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_without_section_repo_is_skipped(spine_session):
    """Зеркало не сконфигурировано — `skipped`, а не падение и не сеть."""
    project = await seed_project(spine_session)
    log_repo = SqlAlchemySpineCallLogRepository(spine_session)
    service = SpineSyncService(
        stage_repo=None,  # type: ignore[arg-type]
        milestone_repo=None,  # type: ignore[arg-type]
        project_repo=None,  # type: ignore[arg-type]
        backlog_repo=None,  # type: ignore[arg-type]
        link_repo=None,  # type: ignore[arg-type]
        log_repo=log_repo,
        user_repo=None,
        call_service=SpineCallService(
            port=_UnusedPort(), log_repo=log_repo
        ),
        outbox_service=None,  # type: ignore[arg-type]
        resolver=None,
    )

    result = await service.pull_sections(project.code)

    assert result.status == MIRROR_STATUS_SKIPPED
    assert "нет репозитория разделов" in result.diagnostics[0]


class _UnusedPort(SpinePort):
    """Порт, который не должен вызываться (иначе тест «skipped» бессмыслен)."""

    async def send(self, request: SpineRequest):  # pragma: no cover - guard
        raise AssertionError(f"сеть не ожидалась: {request.path}")


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_returns_sample_with_note(spine_session):
    """К0-b: пресет адресуется парой «стадия + тип объекта», `note` доходит."""
    sod = SodMock()
    sod.bodies["section-presets"] = k0_preset_body()
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_presets("P", ObjectType.LINEAR)

    assert result.status == PULL_STATUS_OK
    assert result.preset is not None
    assert result.preset.preset_key == "P:linear"
    assert result.preset.template == "PD_87"
    assert [row.code for row in result.preset.sections] == ["ПЗ", "ТХ"]
    assert result.preset.sections[1].note.startswith("разрабатывается")
    request = sod.requests[0]
    assert request.url.path == "/section-presets/P/linear/"


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_does_not_touch_project_sections(spine_session):
    """§3.3: К0-b — образец, не правда проекта; зеркало состава не меняется."""
    project = await seed_project(spine_session)
    await SqlAlchemyProjectSectionRepository(spine_session).save(
        ProjectSection(project_id=project.id, code="ПЗ", name="Своё", order=7)
    )
    sod = SodMock()
    sod.bodies["section-presets"] = k0_preset_body()
    bundle = make_pull_bundle(spine_session, sod)

    await bundle.sync.pull_presets("P", "linear")

    mirror = await _mirror(bundle, project.id)
    assert mirror["ПЗ"].name == "Своё"
    assert mirror["ПЗ"].order == 7


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_other_pair_rejected(spine_session):
    """Пресет другой пары не принимается: пара — часть контракта."""
    sod = SodMock()
    sod.bodies["section-presets"] = k0_preset_body(stage="RD", object_type="linear")
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_presets("P", ObjectType.LINEAR)

    assert result.status == PULL_STATUS_REJECTED
    assert "другой паре" in result.diagnostics[0]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_unknown_object_type_raises(spine_session):
    """Тип объекта вне контракта — ошибка вызова, а не ответа СОД."""
    bundle = make_pull_bundle(spine_session, SodMock())

    with pytest.raises(ValueError):
        await bundle.sync.pull_presets("P", "bridge")


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_restores_archived_code(spine_session):
    """Код вернулся в снимок — строка возвращается из `archived` в `active`."""
    project = await seed_project(spine_session)
    await SqlAlchemyProjectSectionRepository(spine_session).save(
        ProjectSection(project_id=project.id, code="АР", name="АР", order=2)
    )
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code,
        sections=[
            # `origin` задан как в реальном снимке (§3.2): без него второй
            # pull законно перезаписал бы ещё и признак происхождения, и
            # счётчик `updated` перестал бы проверять именно возврат из архива.
            {"code": "ПЗ", "name": "Пояснительная записка", "order": 1,
             "state": "active", "origin": "preset"},
        ],
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)
    assert (await _mirror(bundle, project.id))["АР"].mirror_state is (
        SectionMirrorState.ARCHIVED
    )

    sod.bodies["sections"] = k0_sections_body(project.code)
    again = await bundle.sync.pull_sections(project.code)

    assert again.updated == 1
    mirror = await _mirror(bundle, project.id)
    assert mirror["АР"].mirror_state is SectionMirrorState.ACTIVE
    assert mirror["АР"].name == "Архитектурные решения"


@pytest.mark.asyncio(loop_scope="function")
async def test_project_object_type_and_stage_both_applied(spine_session):
    """Тип объекта и стадия — зеркало СОД (Г4/Г5): оба значения применяются.

    До закрытия дефекта §5 п. 4 передачи `project_stage` только разбирался, а
    стадия проекта не менялась. Теперь стадия из снимка применяется (§3.1,
    §3.4): она такая же правда СОД, как состав разделов, и ГИП источником не
    становится. Подробные случаи (неизвестная стадия, перекрытие локальной
    правки) — `test_spine_k0_stage_and_traits.py`.
    """
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type="industrial", project_stage="RD"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is ObjectType.INDUSTRIAL
    assert fresh.stage == StageType.RD, "стадия приходит из снимка СОД"
    assert result.stage == "RD"
    assert result.stage_changed is True


# ----------------------------------------------------------------------
# Живой прогон 12.12.2026: незаполненный `object_type` не роняет пакет (§3.1)
# ----------------------------------------------------------------------


async def _inbound_rows(bundle, external_id: str):
    """Строки журнала применения (`from_sod`) по одному идентификатору."""
    log_repo = SqlAlchemySpineCallLogRepository(bundle.session)
    entries = await log_repo.list_recent(
        30, contract=SpineContract.K0, external_id=external_id
    )
    return [entry for entry in entries if entry.direction.value == "from_sod"]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_absent_object_type_applies_sections(spine_session):
    """Поля `object_type` нет: состав применяется, тип проекта остаётся пустым."""
    project = await seed_project(spine_session)
    body = k0_sections_body(project.code)
    del body["object_type"]
    sod = SodMock()
    sod.bodies["sections"] = body
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2, "разделы применяются и без типа объекта"
    assert result.object_type is None
    assert "АР" in await _mirror(bundle, project.id)
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is None, "тип не подставляется локальной правдой"
    assert any("object_type не задан" in line for line in result.diagnostics)


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_null_object_type_applies_sections(spine_session):
    """`object_type: null` — тот же исход, что и отсутствие поля."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code, object_type=None)
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    assert result.object_type is None
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is None


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_empty_object_type_warns_but_applies(spine_session):
    """Пустая строка (дефект СОД): пакет не рушится, но замечание в журнале."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code, object_type="")
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    assert result.object_type is None
    assert any("пустая строка" in line for line in result.diagnostics)
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.OK
    assert "пустая строка" in (rows[0].error or ""), (
        "предупреждение обязано попасть в журнал применения"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_unknown_object_type_still_rejected(spine_session):
    """Непустое неизвестное значение — чужая правда, а не «не задано»."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code, object_type="bridge")
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    assert "object_type" in result.diagnostics[0]
    assert await _mirror(bundle, project.id) == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_absent_object_type_keeps_known_type(spine_session):
    """Известный тип объекта не стирается приходом «не задано»."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type="industrial"
    )
    bundle = make_pull_bundle(spine_session, sod)
    await bundle.sync.pull_sections(project.code)

    body = k0_sections_body(project.code)
    del body["object_type"]
    sod.bodies["sections"] = body
    second = await bundle.sync.pull_sections(project.code)

    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is ObjectType.INDUSTRIAL
    assert second.status == PULL_STATUS_DUPLICATE


# ----------------------------------------------------------------------
# Живой прогон 12.12.2026: незаполненный `preset_key` не роняет пакет (§3.1)
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_null_preset_key_applies_sections(spine_session):
    """`preset_key: null` (и тип не задан): состав применяется, замечание в журнале."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, object_type=None, preset_key=None
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2, "ключ пресета не влияет на применение состава"
    assert "АР" in await _mirror(bundle, project.id)
    fresh = await bundle.project_repo.get_by_id(project.id)
    assert fresh.object_type is None
    assert any("preset_key не задан" in line for line in result.diagnostics)
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.OK
    assert "preset_key не задан" in (rows[0].error or ""), (
        "замечание обязано попасть в журнал применения"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_absent_preset_key_applies_sections(spine_session):
    """Поля `preset_key` нет — тот же исход, что и `null`."""
    project = await seed_project(spine_session)
    body = k0_sections_body(project.code)
    del body["preset_key"]
    sod = SodMock()
    sod.bodies["sections"] = body
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    assert "АР" in await _mirror(bundle, project.id)
    assert any("preset_key не задан" in line for line in result.diagnostics)


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_empty_preset_key_warns_but_applies(spine_session):
    """Пустая строка (дефект СОД): пакет не рушится, но замечание в журнале."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(project.code, preset_key="")
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    assert any(
        "preset_key" in line and "пустая строка" in line
        for line in result.diagnostics
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_freetext_preset_key_accepted_without_warning(
    spine_session,
):
    """Непустой `preset_key` не сверяется с реестром: свободная строка, не отказ.

    В отличие от `object_type` (закрытый enum контракта) `preset_key` — просто
    строка `<стадия>:<тип>`; реестра пресетов в ГИП нет (запись пресетов —
    шаг Г1), поле информационное, поэтому «неизвестного» значения здесь не
    бывает: принимаем как есть и замечание не пишем.
    """
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, preset_key="P:residential:legacy"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_OK
    assert result.created == 2
    assert not any("preset_key" in line for line in result.diagnostics)
    assert await _mirror(bundle, project.id) != {}


# ----------------------------------------------------------------------
# Живой прогон 12.12.2026: любой исход оставляет строку применения (§2.3)
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_schema_refusal_writes_journal_row(spine_session):
    """Отказ по схеме пишет `from_sod` с причиной, зеркало не меняется."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.bodies["sections"] = k0_sections_body(
        project.code, schema="k0-sections-v2"
    )
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_REJECTED
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1, "на отказ — ровно одна строка применения"
    assert rows[0].status == SpineCallStatus.FAILED
    assert "неизвестная версия схемы" in (rows[0].error or "")
    assert await _mirror(bundle, project.id) == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_404_is_not_found_and_journaled(spine_session):
    """404 от СОД — отдельный исход `not_found`, а не «СОД недоступен»."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.status_codes["sections"] = 404
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_NOT_FOUND
    assert "404" in result.diagnostics[0]
    assert await _mirror(bundle, project.id) == {}
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.FAILED
    assert rows[0].http_status == 404
    assert "404" in (rows[0].error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sections_sod_down_is_unavailable_and_journaled(spine_session):
    """Недоступность СОД: исход `unavailable` и причина в журнале."""
    project = await seed_project(spine_session)
    sod = SodMock()
    sod.status_codes["sections"] = 503
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_sections(project.code)

    assert result.status == PULL_STATUS_UNAVAILABLE
    assert "503" in result.diagnostics[0]
    rows = await _inbound_rows(bundle, project.code)
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.FAILED
    assert "503" in (rows[0].error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_404_is_not_found(spine_session):
    """К0-b: 404 по паре «стадия + тип объекта» — `not_found`, не падение."""
    sod = SodMock()
    sod.status_codes["section-presets"] = 404
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_presets("P", ObjectType.LINEAR)

    assert result.status == PULL_STATUS_NOT_FOUND
    rows = await _inbound_rows(bundle, "P:linear")
    assert len(rows) == 1
    assert rows[0].status == SpineCallStatus.FAILED


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_presets_refusal_writes_journal_row(spine_session):
    """К0-b: отказ по другой паре тоже оставляет строку применения."""
    sod = SodMock()
    sod.bodies["section-presets"] = k0_preset_body(stage="RD", object_type="linear")
    bundle = make_pull_bundle(spine_session, sod)

    await bundle.sync.pull_presets("P", ObjectType.LINEAR)

    rows = await _inbound_rows(bundle, "P:linear")
    assert len(rows) == 1
    assert "другой паре" in (rows[0].error or "")
