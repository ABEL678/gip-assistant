"""Статусы предъявления А/В/С и промежуточные состояния комплекта/тома.

Решение владельца: статусы присваивают отдельным документам по результату их
рассмотрения (А — согласовано без замечаний, В — согласовано с неблокирующими
замечаниями, С — не согласовано/на доработку, есть блокирующие). Комплект или
том получает статус по наихудшему документу — этот расчёт делает **СОД**, а
приёмник обязан принять готовое значение, а не пересчитать. Промежуточные
состояния комплекта/тома — «на согласовании», «аннулирован».

Здесь закреплено: (а) три финальных статуса документа распознаются, в том числе
кириллицей и словесными формами; (б) два промежуточных состояния комплекта
распознаются; (в) неопознанное значение — диагностика, а не падение и не
подмена; (г) отсутствие статусов не превращается в «А»; (д) `outcome` и `title`
статусом не становятся, одиночный документ читается как один, а готовый статус
комплекта из СОД не теряется из-за порядка полей; (е) статус комплекта из СОД
не пересчитывается по документам.
"""

from __future__ import annotations

import pytest

from backend.src.adapters.api.routes.release_stages import _presentation_statuses
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.services.presentation_statuses import (
    DOC_STATUS_APPROVED,
    DOC_STATUS_APPROVED_WITH_REMARKS,
    DOC_STATUS_NOT_APPROVED,
    SET_STATE_ANNULLED,
    SET_STATE_UNDER_REVIEW,
    parse_presentation_statuses,
)
from backend.src.domain.services.spine_pull_validation import parse_k5_snapshot
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    PresentationOutcomeStatus,
)


def _row(**overrides):
    """Строка протокола К5 с обязательными полями и доп. статусами."""
    base = {
        "external_id": "PR-1",
        "outcome": "accepted_with_remarks",
        "increment_external_id": "INC-1",
        "presented_at": "2026-12-20T10:00:00+00:00",
        "remarks": [],
        "backlog_item_external_ids": [],
    }
    base.update(overrides)
    return base


# ----------------------------------------------------------------------
# (а) три финальных статуса документа
# ----------------------------------------------------------------------


def test_three_document_statuses_recognized_cyrillic():
    """А/В/С кириллицей в перечне документов распознаются канонически."""
    row = _row(
        documents=[
            {"external_id": "DOC-1", "status": "А"},
            {"external_id": "DOC-2", "status": "В"},
            {"external_id": "DOC-3", "status": "С"},
        ]
    )
    statuses = parse_presentation_statuses(row)
    assert [doc.status for doc in statuses.documents] == [
        DOC_STATUS_APPROVED,
        DOC_STATUS_APPROVED_WITH_REMARKS,
        DOC_STATUS_NOT_APPROVED,
    ]
    assert [doc.external_id for doc in statuses.documents] == [
        "DOC-1",
        "DOC-2",
        "DOC-3",
    ]
    assert all(doc.recognized for doc in statuses.documents)
    assert statuses.diagnostics == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("A", DOC_STATUS_APPROVED),
        ("согласовано без замечаний", DOC_STATUS_APPROVED),
        ("b", DOC_STATUS_APPROVED_WITH_REMARKS),
        ("согласовано с замечаниями", DOC_STATUS_APPROVED_WITH_REMARKS),
        ("accepted_with_remarks", DOC_STATUS_APPROVED_WITH_REMARKS),
        ("C", DOC_STATUS_NOT_APPROVED),
        ("не согласовано", DOC_STATUS_NOT_APPROVED),
        ("на доработку", DOC_STATUS_NOT_APPROVED),
    ],
)
def test_document_status_normalization_forms(raw, expected):
    """Формы записи статуса читаются по смыслу, а не по точной строке."""
    row = _row(documents=[{"external_id": "DOC-1", "status": raw}])
    statuses = parse_presentation_statuses(row)
    assert statuses.documents[0].status == expected
    assert statuses.documents[0].raw_status == raw


def test_document_statuses_under_unknown_container_name():
    """Имя контейнера не зашито: чужой ключ читается, форма «id → статус» тоже."""
    row = _row(документы={"Д-01": "А", "Д-02": "С"})
    statuses = parse_presentation_statuses(row)
    assert {(doc.external_id, doc.status) for doc in statuses.documents} == {
        ("Д-01", DOC_STATUS_APPROVED),
        ("Д-02", DOC_STATUS_NOT_APPROVED),
    }
    assert statuses.diagnostics == []


# ----------------------------------------------------------------------
# (б) два промежуточных состояния комплекта/тома
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("на согласовании", SET_STATE_UNDER_REVIEW),
        ("under_review", SET_STATE_UNDER_REVIEW),
        ("аннулирован", SET_STATE_ANNULLED),
        ("annulled", SET_STATE_ANNULLED),
    ],
)
def test_interim_set_states_recognized(raw, expected):
    """Промежуточные состояния комплекта/тома распознаются."""
    row = _row(increment_status=raw)
    statuses = parse_presentation_statuses(row)
    assert statuses.set_status is not None
    assert statuses.set_status.state == expected
    assert statuses.set_status.recognized is True
    assert statuses.set_status.scope == "комплект"
    assert statuses.diagnostics == []


def test_set_status_final_comes_from_sod_not_recalculated():
    """Наихудший статус комплекта пришёл из СОД и не пересчитывается.

    Документы все «А», а комплект СОД объявил «C» (например, учтены документы
    вне присланного перечня): приёмник обязан принять «C», а не усреднить.
    """
    row = _row(
        documents=[
            {"external_id": "DOC-1", "status": "А"},
            {"external_id": "DOC-2", "status": "А"},
        ],
        increment_status="C",
    )
    statuses = parse_presentation_statuses(row)
    assert statuses.set_status is not None
    assert statuses.set_status.state == DOC_STATUS_NOT_APPROVED
    assert statuses.set_status.field == "increment_status"


# ----------------------------------------------------------------------
# (в) неопознанное — диагностика, не падение
# ----------------------------------------------------------------------


def test_unknown_status_is_diagnostic_not_failure():
    """Неопознанный статус: значение сохраняется как есть, падения нет."""
    row = _row(
        documents=[
            {"external_id": "DOC-1", "status": "рассмотрение приостановлено"},
            {"external_id": "DOC-2", "status": "А"},
        ]
    )
    statuses = parse_presentation_statuses(row)
    first = statuses.documents[0]
    assert first.status is None
    assert first.recognized is False
    assert first.raw_status == "рассмотрение приостановлено"
    assert "не распознан" in first.label
    assert statuses.documents[1].status == DOC_STATUS_APPROVED
    assert any("не распознан" in note for note in statuses.diagnostics)


def test_unknown_set_state_is_diagnostic_not_failure():
    """Неопознанное состояние комплекта — диагностика, а не отказ."""
    row = _row(том_статус="приостановлено")
    statuses = parse_presentation_statuses(row)
    assert statuses.set_status is not None
    assert statuses.set_status.state is None
    assert statuses.set_status.recognized is False
    assert statuses.set_status.raw_state == "приостановлено"
    assert statuses.set_status.scope == "том"
    assert any("не распознано" in note for note in statuses.diagnostics)


# ----------------------------------------------------------------------
# (г) отсутствие статусов — не «согласовано»
# ----------------------------------------------------------------------


def test_absent_statuses_are_not_approved():
    """Статусов нет — значит нет: пусто, без выдуманного «А» и без шума."""
    statuses = parse_presentation_statuses(_row())
    assert statuses.documents == []
    assert statuses.set_status is None
    assert statuses.has_any is False
    assert statuses.diagnostics == []


def test_outcome_field_is_not_taken_as_set_status():
    """`outcome` — отдельное измерение К5: `accepted` не становится статусом А."""
    statuses = parse_presentation_statuses(_row(outcome="accepted"))
    assert statuses.set_status is None


# ----------------------------------------------------------------------
# (д) чужие поля статусом не становятся (правка по аудиту: C-1, B-1, B-2)
# ----------------------------------------------------------------------


def test_outcome_in_document_entry_is_not_a_status():
    """`outcome` записи документа — другое измерение: «А» из него не выводится."""
    row = _row(
        outcome="accepted",
        documents=[{"external_id": "DOC-1", "outcome": "accepted"}],
    )
    statuses = parse_presentation_statuses(row)
    assert statuses.documents == []
    assert statuses.has_any is False
    assert any("без распознаваемых статусов" in note for note in statuses.diagnostics)


def test_title_in_document_entry_is_not_a_status():
    """Наименование документа («Согласование АР») статусом не становится."""
    row = _row(documents=[{"external_id": "DOC-1", "title": "Согласование АР"}])
    statuses = parse_presentation_statuses(row)
    assert statuses.documents == []
    assert any("без распознаваемых статусов" in note for note in statuses.diagnostics)


def test_document_status_field_wins_over_title_text():
    """При наличии явного поля статуса берётся оно, а не текст наименования."""
    row = _row(documents=[{"external_id": "DOC-1", "status": "С", "title": "Согласование АР"}])
    statuses = parse_presentation_statuses(row)
    assert len(statuses.documents) == 1
    doc = statuses.documents[0]
    assert doc.status == DOC_STATUS_NOT_APPROVED
    assert doc.field == "status"
    assert doc.title == "Согласование АР"
    assert statuses.diagnostics == []


def test_single_document_object_under_document_key_is_one_document():
    """Одиночный объект под ключом `document` — один документ, не «шифр→статус»."""
    row = _row(document={"external_id": "DOC-1", "status": "A", "title": "АР"})
    statuses = parse_presentation_statuses(row)
    assert len(statuses.documents) == 1
    doc = statuses.documents[0]
    assert doc.external_id == "DOC-1"
    assert doc.status == DOC_STATUS_APPROVED
    assert doc.title == "АР"
    assert statuses.diagnostics == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"increment_status": "в работе", "комплект_статус": "C"},
        {"комплект_статус": "C", "increment_status": "в работе"},
    ],
)
def test_ready_set_status_wins_regardless_of_field_order(overrides):
    """Готовый статус комплекта из СОД не теряется из-за порядка полей."""
    statuses = parse_presentation_statuses(_row(**overrides))
    assert statuses.set_status is not None
    assert statuses.set_status.state == DOC_STATUS_NOT_APPROVED
    assert statuses.set_status.field == "комплект_статус"
    assert statuses.set_status.recognized is True


def test_generic_status_field_does_not_beat_ready_set_status():
    """Общее имя `status` не перебивает готовое состояние комплекта."""
    statuses = parse_presentation_statuses(_row(status="accepted", комплект_статус="C"))
    assert statuses.set_status is not None
    assert statuses.set_status.state == DOC_STATUS_NOT_APPROVED
    assert statuses.set_status.field == "комплект_статус"


# ----------------------------------------------------------------------
# (е) связка с разбором конверта К5 и выдачей в интерфейс
# ----------------------------------------------------------------------


def test_parse_k5_snapshot_collects_statuses_per_row():
    """Разбор конверта отдаёт статусы построчно и проводит их диагностику."""
    body = {
        "presentations": [
            _row(
                external_id="PR-1",
                documents=[{"external_id": "DOC-1", "status": "В"}],
                increment_status="на согласовании",
            ),
            _row(
                external_id="PR-2",
                documents=[{"external_id": "DOC-2", "status": "странный статус"}],
            ),
        ]
    }
    snapshot = parse_k5_snapshot(body)
    assert len(snapshot.statuses) == 2
    assert snapshot.statuses[0].documents[0].status == DOC_STATUS_APPROVED_WITH_REMARKS
    assert snapshot.statuses[0].set_status is not None
    assert snapshot.statuses[0].set_status.state == SET_STATE_UNDER_REVIEW
    assert snapshot.statuses[1].documents[0].status is None
    # Неопознанное значение не отказ: предъявления разобраны полностью.
    assert [item.external_id for item in snapshot.presentations] == ["PR-1", "PR-2"]
    assert any("PR-2" in note for note in snapshot.diagnostics)


def test_outcome_read_exposes_statuses_from_raw():
    """Чтение этапа отдаёт бейджи А/В/С и состояние комплекта из `raw` строки."""
    outcome = PresentationOutcome(
        release_stage_id=None,  # type: ignore[arg-type]  # модель чтения
        external_id="PR-1",
        outcome=PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS,
        payload_version="k5-presentations-v1.<hash>",
        raw=_row(
            documents=[
                {"external_id": "DOC-1", "status": "А"},
                {"external_id": "DOC-2", "status": "С"},
            ],
            increment_status="C",
        ),
        source=ExternalIdSource.SOD,
    )
    documents, set_status = _presentation_statuses(outcome)
    assert [doc.status for doc in documents] == [
        DOC_STATUS_APPROVED,
        DOC_STATUS_NOT_APPROVED,
    ]
    assert set_status is not None
    assert set_status.state == DOC_STATUS_NOT_APPROVED
    assert set_status.recognized is True


def test_outcome_read_without_statuses_returns_empty():
    """Нет статусов в `raw` — пустые списки, а не «А» и не падение."""
    outcome = PresentationOutcome(
        release_stage_id=None,  # type: ignore[arg-type]
        external_id="PR-2",
        outcome=PresentationOutcomeStatus.ACCEPTED,
        payload_version="k5-presentations-v1.<hash>",
        raw={},
        source=ExternalIdSource.SOD,
    )
    documents, set_status = _presentation_statuses(outcome)
    assert documents == []
    assert set_status is None
