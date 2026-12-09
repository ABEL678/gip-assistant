"""DTO для Change (изменение между ревизиями)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import ChangeStatus


class ChangeSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    revision_id: uuid.UUID
    field: str = Field(..., min_length=1, max_length=200)
    old_value: str | None = Field(None, max_length=1000)
    new_value: str | None = Field(None, max_length=1000)
    status: ChangeStatus


class ChangeCreate(ChangeSchema):
    pass


class ChangeUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    field: str | None = Field(None, min_length=1, max_length=200)
    old_value: str | None = Field(None, max_length=1000)
    new_value: str | None = Field(None, max_length=1000)
    status: ChangeStatus | None = None


class ChangeRead(ChangeSchema):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
