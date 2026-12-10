"""DTO для разделов проекта (ProjectSection, подзадача R1.3).

Роуты справочника разделов (`GET/POST/PATCH/DELETE
/api/projects/{project_id}/sections`) — подзадача R2.6; DTO вводится здесь,
потому что раздел появляется как доменная сущность R1.3 и форма ответа должна
быть зафиксирована до правок API.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.entities.project_section import (
    SECTION_CODE_MAX_LENGTH,
    SECTION_NAME_MAX_LENGTH,
)


class ProjectSectionSchema(BaseModel):
    """Базовые поля раздела проекта."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    code: str = Field(min_length=1, max_length=SECTION_CODE_MAX_LENGTH)
    name: str | None = Field(default=None, max_length=SECTION_NAME_MAX_LENGTH)
    order: int | None = Field(default=None, ge=0)


class ProjectSectionCreate(ProjectSectionSchema):
    """DTO создания раздела: код обязателен, `name` по умолчанию равен коду."""

    pass


class ProjectSectionUpdate(BaseModel):
    """DTO правки раздела (все поля опциональны).

    `code` меняется только пока на раздел нет ссылок (правило П-4): при
    наличии ссылок сервис отвечает конфликтом (409), а не молчаливым
    переименованием.
    """

    model_config = ConfigDict(populate_by_name=True)

    code: str | None = Field(default=None, min_length=1, max_length=SECTION_CODE_MAX_LENGTH)
    name: str | None = Field(default=None, max_length=SECTION_NAME_MAX_LENGTH)
    order: int | None = Field(default=None, ge=0)


class ProjectSectionRead(ProjectSectionSchema):
    """DTO чтения раздела проекта."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    order: int
    created_at: datetime
    updated_at: datetime
