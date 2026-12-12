"""Тесты пакета Г9: отправка `section_scope` в К2 и разбор `409` (§5.2.1, §8).

Проверяются ровно правила §8 Г9:

- `[]` **не уходит** в груз ни при каких условиях («все разделы» — отсутствие
  поля, а не пустой массив);
- список кодов уходит как есть, дубли дедуплицируются;
- отказ СОД «кода нет в актуальном составе К0-a» (`409 state_conflict` с
  `details.unknown_section_codes`) показывается человеку как «обновите состав
  и повторите» со списком кодов, а **не** как сбой сети;
- второй смысл того же кода (`details.reason="external_id_object_mismatch"`,
  §7.1) даёт **другой** текст — совет про К0-a там был бы ложным диагнозом;
- `state_conflict` без распознанного `reason` — общий честный текст, а не
  «обновите состав» (аудит Г9, M1);
- остальные ответы (`409 idempotency_conflict`, `409` без конверта, `422`,
  `403`, `404`) сохраняют прежнее поведение — их разбор не подменяется
  диагнозом про К0-a;
- груз К2 несёт **все обязательные** поля схемы `k2-stage-v1` §5.2, включая
  `status` (аудит Г9, M3): без него приёмная сторона отвечает `422`.

Формат: реальная БД + savepoint (`spine_session`), мок-СОД через `FakeSpinePort`
— уровень доменного сервиса, роутер не поднимается. Роут-кейсы (форма `409`)
живут отдельно — `test_release_stage_scope_route.py`.
"""

from __future__ import annotations

import pytest

from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.domain.ports.spine_port import (
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    ReleaseStageStatus,
    SpineCallStatus,
)
from backend.src.domain.value_objects.release_stage_scope import (
    EXTERNAL_ID_MISMATCH_MESSAGE,
    UNKNOWN_SECTIONS_MESSAGE,
    UNRECOGNIZED_CONFLICT_MESSAGE,
    SectionScopeOutcome,
    classify_section_scope_refusal,
    normalize_section_scope,
    section_scope_payload,
    unknown_sections_message,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_project,
    seed_stage,
)

#: Обязательные поля схемы `k2-stage-v1` — дословно §5.2 контракта
#: (`Обяз.` = «да»). Держится тестом `test_k2_payload_has_all_required_fields`:
#: пропуск любого из них — `422 payload_rejected` у приёмной стороны
#: (`sod-project`, `external_api/serializers.py`, `ReleaseStageSyncSerializer`).
K2_REQUIRED_FIELDS = (
    "payload_version",
    "project_code",
    "external_id",
    "name",
    "stage",
    "status",
    "milestones",
    "notified_by_owner",
)


class _OutboxStub:
    """Очередь повтора в этих тестах не задействуется (К2 без недоставки)."""

    async def supersede_pending(self, *args, **kwargs) -> None:
        return None


class _K2Bundle:
    """Минимальный контекст К2: репозитории + фейковый транспорт СОД."""

    def __init__(self, session) -> None:
        from backend.src.domain.services.spine_sync_service import (
            SpineSyncService,
        )

        self.session = session
        self.port = FakeSpinePort()
        self.stage = SqlAlchemyReleaseStageRepository(session)
        self.call = SpineCallService(
            port=self.port,
            log_repo=SqlAlchemySpineCallLogRepository(session),
        )
        # К1-часть (backlog/link/resolver) и очередь для К2 не нужны: ошибки
        # конверта разбираются до постановки в очередь, а успех гасит pending
        # через заглушку.
        self.sync = SpineSyncService(
            stage_repo=self.stage,
            milestone_repo=SqlAlchemyReleaseStageMilestoneRepository(session),
            project_repo=SqlAlchemyProjectRepository(session),
            backlog_repo=None,  # type: ignore[arg-type]
            link_repo=None,  # type: ignore[arg-type]
            log_repo=SqlAlchemySpineCallLogRepository(session),
            user_repo=None,
            call_service=self.call,
            outbox_service=_OutboxStub(),  # type: ignore[arg-type]
            resolver=None,  # type: ignore[arg-type]
        )


@pytest.fixture
def k2_bundle(spine_session):
    return _K2Bundle(spine_session)


async def _seed_stage(k2_bundle, section_codes: list[str]):
    project = await seed_project(k2_bundle.session)
    stage = await seed_stage(k2_bundle.session, project.id)
    # Область правится после создания: сид задаёт `["АР"]`.
    stage.section_codes = section_codes
    await k2_bundle.stage.save(stage)
    return stage


# ----------------------------------------------------------------------
# 1. Что уходит в груз
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_empty_section_scope_is_never_sent(k2_bundle):
    """`[]` — этап по всем разделам: поля в грузе **нет** (§8 Г9)."""
    stage = await _seed_stage(k2_bundle, [])

    result = await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert result.status == SpineCallStatus.OK
    payload = k2_bundle.port.calls[0].payload
    assert "section_scope" not in payload


def test_section_scope_none_and_absent_both_omitted():
    """`null` и отсутствие — одно и то же «все разделы», `null` не отправляем.

    Модель отдаёт `[]` (`nullable=False`, `default=list`), поэтому `None`
    проверяется на нормализации: груз в обоих случаях поля не получает.
    """
    assert section_scope_payload(None) == {}
    assert section_scope_payload([]) == {}
    assert normalize_section_scope(None) == []
    # Контроль: непустой список действительно попадает в груз.
    assert section_scope_payload(["АР"]) == {"section_scope": ["АР"]}


@pytest.mark.asyncio(loop_scope="function")
async def test_k2_payload_has_all_required_fields(k2_bundle):
    """Груз К2 несёт все обязательные поля §5.2, включая `status` (аудит M3).

    Без `status` приёмная сторона отвечает `422 payload_rejected` на **любой**
    К2 — то есть ни рамка, ни область до записи не доходили.
    """
    stage = await _seed_stage(k2_bundle, ["АР"])

    await k2_bundle.sync.push_release_stage_calendar(stage.id)

    payload = k2_bundle.port.calls[0].payload
    missing = [field for field in K2_REQUIRED_FIELDS if field not in payload]
    assert missing == [], f"груз К2 неполон: {missing}"
    # Типы/значения обязательных полей — по таблице §5.2.
    assert payload["payload_version"] == "k2-stage-v1"
    assert payload["status"] == stage.status.value
    assert payload["status"] in {
        ReleaseStageStatus.PLAN.value,
        ReleaseStageStatus.IN_PROGRESS.value,
        ReleaseStageStatus.ACCEPTED.value,
        ReleaseStageStatus.CLOSED.value,
        ReleaseStageStatus.CANCELLED.value,
    }
    assert isinstance(payload["milestones"], list)
    assert payload["notified_by_owner"] is False
    assert payload["stage"] in {"PP", "PD", "RD"}


@pytest.mark.asyncio(loop_scope="function")
async def test_k2_payload_status_follows_stage(k2_bundle):
    """`status` — факт ГИП, а не константа: меняется вместе с этапом."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    stage.status = ReleaseStageStatus.IN_PROGRESS
    await k2_bundle.stage.save(stage)

    await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert k2_bundle.port.calls[0].payload["status"] == "in_progress"


@pytest.mark.asyncio(loop_scope="function")
async def test_section_scope_sent_as_codes_with_dedupe(k2_bundle):
    """Список уходит как есть — кодами без наименований, дубли убраны."""
    stage = await _seed_stage(k2_bundle, ["АР", "КР", "АР", " КР ", "ИОС"])

    await k2_bundle.sync.push_release_stage_calendar(stage.id)

    payload = k2_bundle.port.calls[0].payload
    assert payload["section_scope"] == ["АР", "КР", "ИОС"]
    # Наименований, порядка и прочих атрибутов разделов в грузе нет (§5.7).
    assert payload["payload_version"] == "k2-stage-v1"
    assert "name" in payload  # название этапа, не раздела


@pytest.mark.asyncio(loop_scope="function")
async def test_blank_section_codes_refused_before_network(k2_bundle):
    """Все коды пусты — дефект данных: молча расширять область нельзя."""
    stage = await _seed_stage(k2_bundle, ["", "   "])

    with pytest.raises(ValueError, match="не содержит ни одного кода"):
        await k2_bundle.sync.push_release_stage_calendar(stage.id)
    assert k2_bundle.port.calls == [], "запрос ушёл, хотя груз собран не был"


# ----------------------------------------------------------------------
# 2. Разбор 409: «обновите состав (К0-a) и повторите»
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_409_unknown_sections_returns_human_outcome(k2_bundle):
    """`409 state_conflict` + список кодов — исход, а не исключение."""
    stage = await _seed_stage(k2_bundle, ["АР", "ЭОМ", "ПОД"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError(
        "unknown sections",
        code="state_conflict",
        details={"unknown_section_codes": ["ЭОМ", "ПОД"]},
    )

    result = await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert result.status == SpineCallStatus.FAILED
    assert result.outcome == SectionScopeOutcome.UNKNOWN_SECTIONS.value
    assert result.unknown_section_codes == ["ЭОМ", "ПОД"]
    assert result.message is not None
    assert "обновите состав (к0-a) и повторите отправку" in result.message.lower()
    assert "ЭОМ, ПОД" in result.message
    # Это ответ СОД, а не сбой связи: в очередь повтора не ставится.
    assert result.outbox_id is None


@pytest.mark.asyncio(loop_scope="function")
async def test_409_external_id_mismatch_has_its_own_message(k2_bundle):
    """Второй смысл того же `409`: идентификатор занят, К0-a тут не поможет."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError(
        "external id already bound",
        code="state_conflict",
        details={"reason": "external_id_object_mismatch"},
    )

    result = await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert result.outcome == SectionScopeOutcome.EXTERNAL_ID_MISMATCH.value
    assert result.message == EXTERNAL_ID_MISMATCH_MESSAGE
    # Главное: человеку НЕ советуют обновлять состав — это не лечит причину.
    assert "обновите состав" not in (result.message or "").lower()
    assert "К0-a" in (result.message or "")
    assert result.unknown_section_codes == []
    assert result.outbox_id is None


@pytest.mark.asyncio(loop_scope="function")
async def test_409_unrecognized_reason_is_not_blamed_on_scope(k2_bundle):
    """`state_conflict` без известного `reason` — честный общий текст."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError(
        "state conflict", code="state_conflict", details={}
    )

    result = await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert result.outcome == SectionScopeOutcome.UNRECOGNIZED_CONFLICT.value
    assert result.message == UNRECOGNIZED_CONFLICT_MESSAGE
    assert "обновите состав" not in (result.message or "").lower()
    assert result.unknown_section_codes == []


def test_three_409_reasons_have_different_messages():
    """Три причины одного HTTP-кода различаются и говорят разное (аудит M1)."""
    unknown = classify_section_scope_refusal(
        code="state_conflict", details={"unknown_section_codes": ["ТХ"]}
    )
    mismatch = classify_section_scope_refusal(
        code="state_conflict", details={"reason": "external_id_object_mismatch"}
    )
    unrecognized = classify_section_scope_refusal(code="state_conflict", details={})

    assert unknown is not None and mismatch is not None and unrecognized is not None
    outcomes = {unknown.outcome, mismatch.outcome, unrecognized.outcome}
    messages = {unknown.message, mismatch.message, unrecognized.message}
    assert len(outcomes) == 3, outcomes
    assert len(messages) == 3, messages
    # Только отказ по области вправе советовать «обновите состав (К0-a)».
    assert "К0-a" in unknown.message
    assert "обновите состав" in unknown.message.lower()
    assert "обновите состав" not in mismatch.message.lower()
    assert "обновите состав" not in unrecognized.message.lower()
    assert unknown.unknown_section_codes == ("ТХ",)


@pytest.mark.asyncio(loop_scope="function")
async def test_409_unknown_sections_by_reason_only(k2_bundle):
    """Запасной признак `details.reason` тоже распознаётся (без `code`)."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError(
        "conflict",
        code=None,
        details={"reason": "unknown_section_codes", "unknown_section_codes": ["ТХ"]},
    )

    result = await k2_bundle.sync.push_release_stage_calendar(stage.id)

    assert result.outcome == SectionScopeOutcome.UNKNOWN_SECTIONS.value
    assert result.unknown_section_codes == ["ТХ"]


@pytest.mark.asyncio(loop_scope="function")
async def test_409_idempotency_conflict_keeps_previous_behaviour(k2_bundle):
    """Второй смысл 409 (§5.5) не перехватывается: прежний маппинг ошибок."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError(
        "idempotency conflict", code="idempotency_conflict", details={}
    )

    with pytest.raises(SpinePayloadConflictError):
        await k2_bundle.sync.push_release_stage_calendar(stage.id)


@pytest.mark.asyncio(loop_scope="function")
async def test_409_without_envelope_keeps_previous_behaviour(k2_bundle):
    """409 без конверта §2.2: причины не различить — диагноз не выдумываем."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadConflictError("conflict")

    with pytest.raises(SpinePayloadConflictError):
        await k2_bundle.sync.push_release_stage_calendar(stage.id)


@pytest.mark.asyncio(loop_scope="function")
async def test_422_keeps_previous_behaviour(k2_bundle):
    """Отказ схемы (в т.ч. `empty_section_scope`) — прежний путь, не наш."""
    stage = await _seed_stage(k2_bundle, ["АР"])
    k2_bundle.port.raise_for["K2"] = SpinePayloadRejectedError(
        "rejected", code="payload_rejected", details={"reason": "empty_section_scope"}
    )

    with pytest.raises(SpinePayloadRejectedError):
        await k2_bundle.sync.push_release_stage_calendar(stage.id)


def test_classifier_ignores_other_conflicts():
    """Юнит-уровень классификатора: решения не зависят от порядка проверок."""
    unknown = classify_section_scope_refusal(
        code="state_conflict", details={"unknown_section_codes": ["АР"]}
    )
    assert unknown is not None
    assert unknown.outcome == SectionScopeOutcome.UNKNOWN_SECTIONS.value
    assert unknown.unknown_section_codes == ("АР",)
    assert (
        classify_section_scope_refusal(code="idempotency_conflict", details={})
        is None
    )
    assert classify_section_scope_refusal(code=None, details={}) is None
    assert (
        classify_section_scope_refusal(code="value_already_set", details={}) is None
    )


def test_message_help_keeps_documented_wording():
    """Текст «обновите состав» остаётся дословным (§8 Г9)."""
    assert unknown_sections_message([]) == UNKNOWN_SECTIONS_MESSAGE
