"""Доменная сущность Project (не зависит от SQLAlchemy)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import DataSecurityLevel, StageType


class ProjectNotFoundError(Exception):
    """Проект не найден (роуты отображают в 404)."""


@dataclass
class Project:
    """Проект."""

    name: str
    code: str
    stage: StageType = StageType.PD
    client: str | None = None
    contract_number: str | None = None
    data_security_level: DataSecurityLevel = DataSecurityLevel.GREEN
    owner_user_id: UUID | None = None
    # Организация-заказчик работ (пакет R1.2). None — организация не задана.
    organization_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
