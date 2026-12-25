"""Composition Root. Собирает зависимости приложения."""

import logging
from functools import lru_cache
from uuid import UUID

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.adapters.db.repositories import (
    SqlAlchemyLLMCallLogRepository,
    SqlAlchemyLLMSettingsRepository,
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.adapters.security.fernet_cipher import FernetCipher
from backend.src.adapters.spine.client import SpineClient
from backend.src.adapters.storage import build_storage
from backend.src.config import Settings, settings
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.agent_builder_port import AgentBuilderPort
from backend.src.domain.ports.ai_port import AIPort
from backend.src.domain.ports.ai_stub import AIStub
from backend.src.domain.ports.llm_provider import LLMProviderPort
from backend.src.domain.ports.spine_port import SpinePort
from backend.src.domain.ports.storage_port import StoragePort
from backend.src.domain.services.llm_cost import LLMCostEstimator

logger = logging.getLogger(__name__)


async def load_active_llm_settings() -> LLMSettings | None:
    """Активная настройка LLM (короткоживущая сессия, только SELECT)."""
    async with AsyncSessionLocal() as session:
        return await SqlAlchemyLLMSettingsRepository(session).get_active()


async def load_llm_api_key(settings_id: UUID) -> str | None:
    """Расшифрованный API-ключ настройки LLM.

    Plaintext живёт только в памяти адаптера и не логируется.
    Ошибки расшифровки `RuntimeLLMAdapter` поднимает как `LLMProviderError`.
    """
    async with AsyncSessionLocal() as session:
        llm_settings = await SqlAlchemyLLMSettingsRepository(session).get_by_id(
            settings_id
        )
    if llm_settings is None or llm_settings.api_key_encrypted is None:
        return None
    return FernetCipher(settings.LLM_ENCRYPTION_KEY).decrypt(
        llm_settings.api_key_encrypted
    )


async def load_project_for_llm(project_id: UUID) -> Project | None:
    """Проект для проверки светофора (короткоживущая сессия, только SELECT)."""
    async with AsyncSessionLocal() as session:
        return await SqlAlchemyProjectRepository(session).get_by_id(project_id)


async def persist_llm_call_log(entry: LLMCallLog) -> None:
    """Дописать запись журнала вызовов LLM (G-B02) в БД.

    Короткоживущая сессия с собственным commit: журнал append-only и обязан
    пережить откат бизнес-транзакции вызывающего запроса. Сырых
    prompt/response/ключей в записи нет (см. `LLMCallLog`).
    """
    async with AsyncSessionLocal() as session:
        try:
            await SqlAlchemyLLMCallLogRepository(session).add(entry)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def build_llm_cost_estimator(app_settings: Settings) -> LLMCostEstimator:
    """Оценщик стоимости по `LLM_PRICE_TABLE` (пусто/битая → unknown)."""
    try:
        return LLMCostEstimator.from_json(app_settings.LLM_PRICE_TABLE)
    except ValueError as exc:
        logger.warning("llm_price_table_invalid error=%s", type(exc).__name__)
        return LLMCostEstimator()


def build_agent_builder_port(app_settings: Settings) -> AgentBuilderPort | None:
    """Клиент конструктора агентов СОД (К7) или None — fail-closed.

    Клиент не создаётся, если флаг выключен, токен или `SOD_BASE_URL`
    пусты: сетевых вызовов тогда нет вовсе (BFF отвечает 503).
    """
    if not app_settings.agent_builder_ready:
        return None
    return AgentBuilderClient(
        base_url=app_settings.SOD_BASE_URL,
        api_token=app_settings.SOD_AGENT_BUILDER_TOKEN,
        scopes=app_settings.agent_builder_scopes_set,
        enabled=True,
        timeout_seconds=app_settings.SOD_AGENT_BUILDER_TIMEOUT_SECONDS,
        max_attempts=app_settings.SOD_AGENT_BUILDER_MAX_ATTEMPTS,
        backoff_base_seconds=app_settings.SOD_AGENT_BUILDER_BACKOFF_BASE_SECONDS,
        backoff_max_seconds=app_settings.SOD_AGENT_BUILDER_BACKOFF_MAX_SECONDS,
    )


class Container:
    """Простой DI-контейнер для MVP. Без сторонних библиотек."""

    def __init__(self, app_settings: Settings) -> None:
        self.settings = app_settings
        # Черновики ТЗ (веха 5) — пока заглушка.
        self._ai_port: AIPort = AIStub()
        self._storage_port: StoragePort = build_storage(app_settings)
        self._spine_port: SpinePort = SpineClient(
            base_url=app_settings.SPINE_BASE_URL,
            api_token=app_settings.SPINE_API_TOKEN,
            scopes=app_settings.spine_scopes_set or None,
            enabled=app_settings.SPINE_ENABLED,
            timeout_seconds=app_settings.SPINE_TIMEOUT_SECONDS,
            max_attempts=app_settings.SPINE_MAX_ATTEMPTS,
            backoff_base_seconds=app_settings.SPINE_BACKOFF_BASE_SECONDS,
            backoff_factor=app_settings.SPINE_BACKOFF_FACTOR,
            backoff_max_seconds=app_settings.SPINE_BACKOFF_MAX_SECONDS,
            backoff_jitter=app_settings.SPINE_BACKOFF_JITTER,
        )
        self._agent_builder_port: AgentBuilderPort | None = (
            build_agent_builder_port(app_settings)
        )
        self._llm_provider: LLMProviderPort = RuntimeLLMAdapter(
            load_active_settings=load_active_llm_settings,
            load_api_key=load_llm_api_key,
            load_project=load_project_for_llm,
            external_allowed_hosts=app_settings.llm_external_allowed_hosts,
            local_allowed_hosts=app_settings.llm_local_allowed_hosts,
            call_log_recorder=persist_llm_call_log,
            cost_estimator=build_llm_cost_estimator(app_settings),
            # MINOR-5: прод-контур всегда журналирует вызовы; запись
            # обязательна даже при сбое — см. RuntimeLLMAdapter._write_call_log.
            allow_no_journal=False,
        )

    @property
    def ai_port(self) -> AIPort:
        return self._ai_port

    @property
    def storage_port(self) -> StoragePort:
        """Хранилище файлов по settings.STORAGE_BACKEND."""
        return self._storage_port

    @property
    def spine_port(self) -> SpinePort:
        """Транспорт спайна (СОД); журнал — в доменном SpineCallService."""
        return self._spine_port

    @property
    def agent_builder_port(self) -> AgentBuilderPort | None:
        """Клиент К7 или None (интеграция выключена — fail-closed)."""
        return self._agent_builder_port

    @property
    def llm_provider(self) -> LLMProviderPort:
        """RuntimeLLMAdapter: активный провайдер, TTL-кэш, светофор, журнал."""
        return self._llm_provider


@lru_cache
def get_container() -> Container:
    """Singleton-контейнер."""
    return Container(settings)
