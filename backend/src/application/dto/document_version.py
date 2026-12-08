"""DTO для версий ГОСТ-документов.

Спека 8.0 §0.3 п.10: байтов файлов в payload нет — в DTO только `s3_key`
(ключ объекта в хранилище) и метаданные.
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class DocumentVersionBase(BaseModel):
    """Базовые поля версии ГОСТ-документа."""

    version: str = Field(..., min_length=1, max_length=20)
    s3_key: str = Field(..., min_length=1, max_length=1000)
    file_name: str = Field(..., min_length=1, max_length=500)
    hash_sha256: str = Field(..., min_length=64, max_length=64)
    format_original: str = Field(..., min_length=1, max_length=20)
    format_archive: Optional[str] = Field(None, max_length=20)
    size_bytes: int = Field(..., ge=0)
    change_number: Optional[int] = Field(None, ge=0)


class DocumentVersionRead(DocumentVersionBase):
    """DTO для чтения версии ГОСТ-документа."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    document_id: uuid.UUID
    is_current: bool
    uploaded_by: Optional[uuid.UUID] = None
    uploaded_at: datetime
