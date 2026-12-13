"""DTO для вводных (Premise)."""

import uuid
from datetime import date as _date
from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from backend.src.domain.value_objects.enums import PremiseCategory
from backend.src.domain.value_objects.premise_data import (
    PremiseDataField,  # noqa: F401 — re-export для обратной совместимости
)


class PremiseSchema(BaseModel):
    """Базовые поля для вводных."""

    model_config = ConfigDict(populate_by_name=True)

    category: PremiseCategory
    name: str = Field(..., min_length=1, max_length=500)
    source: str | None = Field(None, max_length=500)
    date: _date | None = None
    actual: bool = True
    mandatory: bool = True
    link: str | None = Field(None, max_length=1000)
    valid_until: _date | None = None
    data: dict[str, PremiseDataField] = Field(default_factory=dict)
    source_goal_id: uuid.UUID | None = None
    source_document_id: uuid.UUID | None = None
    schema_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("schema", "field_schema"),
        serialization_alias="schema",
    )

    @field_validator("data", mode="before")
    @classmethod
    def _coerce_plain_values(cls, v: Any) -> Any:
        if not isinstance(v, dict):
            return v
        return {
            k: val if isinstance(val, dict) and "value" in val
            else {"value": val, "owner": None, "source": None}
            for k, val in v.items()
        }


class PremiseCreate(PremiseSchema):
    """DTO для создания вводной.

    project_id берётся из URL пути.
    """

    pass


class PremiseUpdate(BaseModel):
    """DTO для обновления вводной (все поля опциональны)."""

    model_config = ConfigDict(populate_by_name=True)

    category: PremiseCategory | None = None
    name: str | None = Field(None, min_length=1, max_length=500)
    source: str | None = Field(None, max_length=500)
    date: _date | None = None
    actual: bool | None = None
    mandatory: bool | None = None
    link: str | None = Field(None, max_length=1000)
    valid_until: _date | None = None
    data: dict[str, Any] | None = None
    source_goal_id: uuid.UUID | None = None
    source_document_id: uuid.UUID | None = None
    schema_: dict[str, Any] | None = Field(
        None,
        validation_alias=AliasChoices("schema", "field_schema"),
        serialization_alias="schema",
    )


class PremiseRead(PremiseSchema):
    """DTO для чтения вводной."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    project_id: uuid.UUID
    source_goal_id: uuid.UUID | None = None
    # Изменение доказательства доведено до исполнителя (DOMAIN.md §4.4.1):
    # False — после правки `data`, до ознакомления (`POST /premises/{id}/acknowledge`).
    notified: bool = True
    created_at: datetime
    updated_at: datetime
