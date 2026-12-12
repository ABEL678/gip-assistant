"""DTO задания сверху (пакет Г11, контракт ред. 2.5 §3.7).

Граница HTTP ↔ домен. Внутренние UUID наружу не выходят: единственный
идентификатор задания — `external_id` вида `gip-assign-<hex16>` (§1.2).

Проверка полей намеренно **мягкая**: пустое `reason` пропускается в домен,
чтобы отказ пришёл в терминах контракта (`422 reason_required`) с человеку
понятным текстом, а не как ошибка схемы FastAPI. По той же причине `value`
ограничен общим пределом 255 (как у приёмной стороны, С14), а точная граница
20 применяется в домене только к `kind="section"`: иначе длинное значение
типа объекта получало бы 422 с текстом про код раздела.
"""

from pydantic import BaseModel, Field

from backend.src.domain.value_objects.spine_assignment import (
    MAX_NAME_LEN,
    MAX_REASON_LEN,
    MAX_VALUE_LEN,
    AssignmentKind,
    AssignmentOutcome,
)


class SpineAssignmentRequest(BaseModel):
    """Форма «Задать в СОД»: ровно один объект на вызов (§3.7)."""

    kind: AssignmentKind
    value: str = Field(
        ...,
        max_length=MAX_VALUE_LEN,
        description="object_type — значение из OBJECT_TYPE_CHOICES; "
        "section — код раздела/марки (≤20).",
    )
    name: str | None = Field(
        default=None,
        max_length=MAX_NAME_LEN,
        description="Наименование раздела по нормативу (только section).",
    )
    reason: str = Field(
        default="",
        max_length=MAX_REASON_LEN,
        description="Основание задания — обязательно (§3.7).",
    )


class SpineAssignmentResult(BaseModel):
    """Исход задания для человека: исход, текст, HTTP-код ГИП и СОД."""

    outcome: AssignmentOutcome
    ok: bool
    message: str
    external_id: str
    http_status: int | None = None
    applied_value: str | None = None
    payload_version: str | None = None
    sent: bool = False
