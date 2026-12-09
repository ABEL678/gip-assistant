"""Маппинг замечаний предъявления К5 в Task/Decision (шаг 5.3).

Чистая функция без БД (unit-тесты): решает, что создать по протоколу.
Правила (план 5.3 §2.5, DOMAIN §4.2–4.3/§9.3 «система предлагает — ГИП
утверждает»):

- `outcome == rejected` → одно core `Decision(decision_type=presentation,
  state=proposed)` на протокол;
- `severity in {blocking, major}` → `Task` (начальный статус);
- `severity == minor` (и неизвестная) → только факт в `remarks`;
- уже материализованное (по `remark_actions` всех строк этапа) не дублируется.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from backend.src.domain.value_objects.enums import PresentationOutcomeStatus
from backend.src.domain.value_objects.spine_pull import K5Remark

MAX_FORMULATION_LEN = 500
CREATE_SEVERITIES = frozenset({"blocking", "major"})
KNOWN_SEVERITIES = frozenset({"blocking", "major", "minor"})


@dataclass(frozen=True)
class RemarkAction:
    """Решение о создании объекта по замечанию/протоколу.

    Args:
        kind: `decision` (решение по протоколу) или `task` (замечание).
        source_key: Ключ дедупликации созданного объекта.
        formulation: Формулировка Task / Decision.
        remark_external_id: id замечания в СОД (для Task).
        context: Контекст Decision.
        rationale: Обоснование Decision.
        severity: Severity замечания (для Task).
        section_code: Раздел ПП № 87 (для Task).
        due_date: Срок (для Task).
    """

    kind: str
    source_key: str
    formulation: str
    remark_external_id: str | None = None
    context: str | None = None
    rationale: str | None = None
    severity: str | None = None
    section_code: str | None = None
    due_date: date | None = None


@dataclass
class RemarkMappingResult:
    """Итог маппинга: новые объекты + диагностика."""

    actions: list[RemarkAction] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)


def _materialized_keys(existing_actions: list[dict]) -> tuple[set[str], set[str]]:
    """Ключи уже созданных объектов: (source_key, remark_external_id)."""
    source_keys: set[str] = set()
    remark_ids: set[str] = set()
    for action in existing_actions or []:
        if not isinstance(action, dict):
            continue
        source_key = action.get("source_key")
        if isinstance(source_key, str) and source_key:
            source_keys.add(source_key)
        remark_id = action.get("remark_external_id")
        if isinstance(remark_id, str) and remark_id:
            remark_ids.add(remark_id)
    return source_keys, remark_ids


def map_remarks(
    outcome: PresentationOutcomeStatus,
    remarks: list[K5Remark],
    backlog_item_external_ids: list[str],
    existing_actions: list[dict],
    *,
    protocol_external_id: str = "",
    increment_external_id: str | None = None,
) -> RemarkMappingResult:
    """Решить, какие объекты создать по протоколу (без БД).

    Args:
        outcome: Исход протокола.
        remarks: Замечания как есть (severity уже нормализован вызывающим).
        backlog_item_external_ids: Элементы состава, к которым отнесены
            замечания (для контекста решений).
        existing_actions: `remark_actions` всех строк этапа (дедупликация).
        protocol_external_id: id протокола в СОД.
        increment_external_id: Предъявленный комплект.

    Returns:
        `RemarkMappingResult` — новые объекты и диагностика.
    """
    result = RemarkMappingResult()
    source_keys, remark_ids = _materialized_keys(existing_actions)
    context = (
        f"комплект {increment_external_id or '—'}, "
        f"протокол {protocol_external_id}"
    )

    if outcome == PresentationOutcomeStatus.REJECTED:
        source_key = f"presentation:{protocol_external_id}"
        if source_key in source_keys:
            result.diagnostics.append(
                f"решение по протоколу {protocol_external_id} уже материализовано"
            )
        else:
            rationale_parts = [outcome.value]
            if remarks:
                rationale_parts.append(
                    "; ".join(r.formulation for r in remarks if r.formulation)
                )
            rationale = ": ".join(
                part for part in rationale_parts if part
            )[:500]
            result.actions.append(
                RemarkAction(
                    kind="decision",
                    source_key=source_key,
                    formulation=(
                        f"Разбор предъявления {protocol_external_id}"
                    )[:MAX_FORMULATION_LEN],
                    context=context[:500],
                    rationale=rationale or None,
                )
            )
            source_keys.add(source_key)

    for remark in remarks:
        severity = (remark.severity or "").strip().lower()
        if severity not in CREATE_SEVERITIES:
            # minor и неизвестная severity: только факт (не материализуем).
            continue
        remark_id = (remark.external_id or "").strip()
        source_key = (
            f"remark:{protocol_external_id}:{remark_id}"
            if remark_id
            else f"remark:{protocol_external_id}:{remark.formulation[:80]}"
        )
        if source_key in source_keys or (
            remark_id and remark_id in remark_ids
        ):
            result.diagnostics.append(
                f"замечание {remark_id or remark.formulation[:40]} "
                "уже материализовано"
            )
            continue
        formulation = (remark.formulation or "").strip()
        if not formulation:
            result.diagnostics.append(
                f"замечание {remark_id or '—'} без формулировки: задача не создана"
            )
            continue
        if len(formulation) > MAX_FORMULATION_LEN:
            result.diagnostics.append(
                f"замечание {remark_id or formulation[:40]}: формулировка "
                f"длиннее {MAX_FORMULATION_LEN} символов — задача не создана "
                "(факт принят)"
            )
            continue
        result.actions.append(
            RemarkAction(
                kind="task",
                source_key=source_key,
                formulation=formulation,
                remark_external_id=remark_id or None,
                context=context[:500],
                severity=severity,
                section_code=(remark.section_code or None),
                due_date=remark.due_date,
            )
        )
        source_keys.add(source_key)
        if remark_id:
            remark_ids.add(remark_id)

    return result
