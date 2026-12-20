"""DTO админки LLM (6.14c-d).

Ответные схемы (`LLMSettingsRead`) никогда не содержат plaintext-ключа:
только `api_key_last4`. Поле `api_key` есть лишь во входных схемах
(create/update) и в ответ не попадает.
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


class LLMSettingsCreate(BaseModel):
    """Создание настройки LLM. `api_key` шифруется на сервисе (Fernet)."""

    provider: LLMProvider
    model_name: str = Field(..., min_length=1, max_length=100)
    base_url: str | None = Field(None, max_length=500)
    params: dict[str, Any] = Field(default_factory=dict)
    api_key: str | None = Field(None, max_length=1000)


class LLMSettingsUpdate(BaseModel):
    """Частичное обновление. `api_key` пустой/отсутствующий — ключ не меняем."""

    provider: LLMProvider | None = None
    model_name: str | None = Field(None, min_length=1, max_length=100)
    base_url: str | None = Field(None, max_length=500)
    params: dict[str, Any] | None = None
    api_key: str | None = Field(None, max_length=1000)


class LLMSettingsRead(BaseModel):
    """Настройка LLM для API: без ciphertext и без plaintext-ключа."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: LLMProvider
    model_name: str
    base_url: str | None = None
    api_key_last4: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LLMStatusRead(BaseModel):
    """Статус активного провайдера + результат health_check."""

    provider: LLMProvider | None = None
    model_name: str | None = None
    is_active: bool = False
    updated_at: datetime | None = None
    healthy: bool = False


class LLMSwitchRequest(BaseModel):
    """Активировать настройку по ID."""

    settings_id: uuid.UUID


class LLMCallLogRead(BaseModel):
    """Запись журнала вызовов LLM: только метаданные, без промптов/ответов/ключей."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    provider: LLMProvider | None = None
    model_name: str | None = None
    sensitivity: DataSecurityLevel | None = None
    outcome: LLMCallOutcome
    reason: str | None = None
    created_at: datetime


class LLMCallLogPage(BaseModel):
    """Страница журнала: items + total по фильтру + эхо limit/offset."""

    items: list[LLMCallLogRead]
    total: int
    limit: int
    offset: int
