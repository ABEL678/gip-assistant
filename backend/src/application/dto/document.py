"""DTO для ГОСТ-документов."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.document import (
    DocPartType,
    DocumentKind,
    LifecycleStatus,
)


class DocumentBase(BaseModel):
    """Базовые поля для ГОСТ-документов."""
    document_name: str = Field(..., min_length=1, max_length=500)
    cipher: str = Field(..., min_length=1, max_length=500)
    document_kind: DocumentKind = DocumentKind.PD
    doc_part_type: DocPartType | None = None
    document_type_id: uuid.UUID
    base_designation: str | None = Field(None, max_length=200)
    section_code: str | None = Field(None, max_length=50)
    mark: str | None = Field(None, max_length=50)
    entity_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    lifecycle_status: LifecycleStatus = LifecycleStatus.DRAFT
    version_parent_id: uuid.UUID | None = None
    replaces_id: uuid.UUID | None = None
    replaced_by_id: uuid.UUID | None = None
    rfi_id: uuid.UUID | None = None
    trigger_action_id: uuid.UUID | None = None


class DocumentCreate(DocumentBase):
    """DTO для создания ГОСТ-документа.

    project_id берётся из URL пути.
    guid генерируется доменом (uuid4) при создании.
    """
    pass


class DocumentUpdate(BaseModel):
    """DTO для обновления ГОСТ-документа (все поля опциональны)."""
    model_config = ConfigDict(populate_by_name=True)

    document_name: str | None = Field(None, min_length=1, max_length=500)
    document_kind: DocumentKind | None = None
    doc_part_type: DocPartType | None = None
    section_code: str | None = Field(None, max_length=50)
    mark: str | None = Field(None, max_length=50)
    base_designation: str | None = Field(None, max_length=200)
    lifecycle_status: LifecycleStatus | None = None
    rfi_id: uuid.UUID | None = None
    trigger_action_id: uuid.UUID | None = None


class DocumentRead(DocumentBase):
    """DTO для чтения ГОСТ-документа."""
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    guid: uuid.UUID
    project_id: uuid.UUID
    current_version_id: uuid.UUID | None = None
    signed_by: uuid.UUID | None = None
    signed_at: datetime | None = None
    signature_hash: str | None = None
    signature_status: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
