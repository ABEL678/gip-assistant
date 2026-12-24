"""DTO для Project."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import DataSecurityLevel, StageType


class ProjectBase(BaseModel):
    """Общие поля проекта."""

    name: str = Field(..., min_length=1, max_length=500)
    code: str = Field(..., min_length=1, max_length=50)
    stage: StageType = StageType.PD
    client: str | None = Field(default=None, max_length=300)
    contract_number: str | None = Field(default=None, max_length=100)
    # G-B01: без fail-open значения по умолчанию. Не передан — `None`
    # («не задан»), светофор LLM такой проект не пропустит.
    data_security_level: DataSecurityLevel | None = None


class ProjectCreate(ProjectBase):
    """Создание проекта (POST /api/projects)."""

    pass


class ProjectUpdate(BaseModel):
    """Частичное обновление (PATCH /api/projects/{id})."""

    name: str | None = Field(default=None, min_length=1, max_length=500)
    stage: StageType | None = None
    client: str | None = Field(default=None, max_length=300)
    contract_number: str | None = Field(default=None, max_length=100)
    data_security_level: DataSecurityLevel | None = None


class ProjectRead(ProjectBase):
    """Чтение проекта (GET /api/projects, GET /api/projects/{id}).

    Терпимый список (аудит Г12, S-1): в агрегирующем ответе строка с
    нечитаемой стадией приходит с `stage=null` и фактическим кодом в
    `stage_raw` — строка не скрывается и список не пустеет. Для здоровой
    строки `stage` — `PP`/`PD`/`RD`, `stage_raw` — `null`.

    Поля DTO **аддитивны**: `stage_raw` появилось правкой по вердикту,
    `stage` стало необязательным. Карточка проекта (`GET
    /api/projects/{id}`) на дефектной строке по-прежнему отвечает `409`
    (`unknown_stage`), а не отдаёт `null`: `409` остаётся у карточки и
    синхронизации.
    """

    model_config = ConfigDict(from_attributes=True)

    stage: StageType | None = None
    stage_raw: str | None = None
    id: uuid.UUID
    owner_user_id: uuid.UUID | None = None
    # G-B07: организация проекта (аддитивно). `null` — не задана: для
    # не-администратора такой проект закрыт (fail-closed).
    organization_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
