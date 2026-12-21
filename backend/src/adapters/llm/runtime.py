"""Диспетчер LLM-провайдеров: TTL-кэш, светофор данных (G-B01), журнал (G-B02).

Каждая попытка `RuntimeLLMAdapter.generate` — успех, ошибка провайдера,
таймаут/отмена, отказ светофора или предусловия — оставляет запись
`LLMCallLog` (через `call_log_recorder` из Composition Root). Запись содержит
только метаданные: без сырых prompt/response/ключей и без текста ошибок.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from backend.src.adapters.llm.openai_compatible import OpenAICompatibleAdapter
from backend.src.adapters.llm.qwen import QwenAdapter
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_provider import (
    LLMProviderError,
    LLMProviderPort,
    LLMResult,
)
from backend.src.domain.services.llm_cost import LLMCostEstimator
from backend.src.domain.services.llm_data_security_policy import (
    POLICY_NAME,
    LLMPolicyDecision,
    LLMPolicyDeniedError,
    evaluate_llm_call_policy,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallCostStatus,
    LLMCallStatus,
    LLMProvider,
)

logger = logging.getLogger(__name__)

ActiveSettingsLoader = Callable[[], Awaitable[LLMSettings | None]]
ApiKeyLoader = Callable[[UUID], Awaitable[str | None]]
ProjectLoader = Callable[[UUID], Awaitable[Project | None]]
AdapterFactory = Callable[[LLMSettings, str | None], LLMProviderPort]
CallLogRecorder = Callable[[LLMCallLog], Awaitable[None]]

#: Политики вне светофора данных — для журнала (llm_call_logs.policy).
POLICY_RUNTIME = "llm_runtime"
POLICY_REQUEST = "llm_request"

_CORRELATION_MAX = 64
_LABEL_MAX = 100
_PROVIDER_MAX = 50
_POLICY_MAX = 64


@dataclass(frozen=True)
class _CallContext:
    """Безопасный контекст вызова для журнала (без сырых текстов)."""

    correlation_id: str
    purpose: str
    task_id: UUID | None
    prompt_version: str | None
    skill_version: str | None
    step: str | None


class RuntimeLLMAdapter(LLMProviderPort):
    """Выбирает активного провайдера, кэширует клиент, проверяет светофор."""

    TTL_SECONDS = 60.0

    def __init__(
        self,
        load_active_settings: ActiveSettingsLoader,
        load_api_key: ApiKeyLoader,
        load_project: ProjectLoader,
        *,
        ttl_seconds: float = TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        adapter_factory: AdapterFactory | None = None,
        external_allowed_hosts: frozenset[str] = frozenset(),
        local_allowed_hosts: frozenset[str] = frozenset(),
        call_log_recorder: CallLogRecorder | None = None,
        cost_estimator: LLMCostEstimator | None = None,
        allow_no_journal: bool = False,
    ) -> None:
        self._load_active_settings = load_active_settings
        self._load_api_key = load_api_key
        self._load_project = load_project
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._adapter_factory = adapter_factory or self._build_adapter
        # G-B01: allowlist внешних хостов и локального контура организации.
        # По умолчанию оба пусты → внешние вызовы запрещены (fail-closed),
        # локальными считаются только петлевые адреса.
        self._external_allowed_hosts = frozenset(external_allowed_hosts)
        self._local_allowed_hosts = frozenset(local_allowed_hosts)
        # G-B02: журнал вызовов и оценка стоимости.
        self._call_log_recorder = call_log_recorder
        self._cost_estimator = cost_estimator
        # MINOR-5: отсутствие журнала допустимо только явным флагом (тесты).
        # Прод-сборка (bootstrap) всегда передаёт recorder и флаг False.
        self._allow_no_journal = allow_no_journal

        self._adapter: LLMProviderPort | None = None
        self._cache_key: tuple[UUID, datetime | None] | None = None
        self._cached_at: float = float("-inf")
        self._in_flight: int = 0
        self._retired: list[LLMProviderPort] = []
        self._lock = asyncio.Lock()

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        *,
        project_id: UUID,
        purpose: str = "unspecified",
        correlation_id: str | None = None,
        task_id: UUID | None = None,
        prompt_version: str | None = None,
        skill_version: str | None = None,
        step: str | None = None,
    ) -> str:
        """Сгенерировать ответ: светофор G-B01 → адаптер → журнал G-B02.

        Контекст журнала (`purpose`, `correlation_id`, `task_id`,
        `prompt_version`, `skill_version`, `step`) опционален — обратная
        совместимость вызовов `generate(prompt, system_prompt,
        project_id=...)`. Без `correlation_id` генерируется новый UUID; без
        `purpose` — `unspecified`.

        При отказе светофора ключ не расшифровывается, адаптер не создаётся,
        сети нет — но запись `denied` в журнале остаётся.
        """
        if self._call_log_recorder is None and not self._allow_no_journal:
            # MINOR-5: молчаливый пропуск журнала запрещён — явная ошибка
            # конфигурации до обращения к проекту/провайдеру.
            raise LLMProviderError(
                "Журнал вызовов LLM не настроен: передайте call_log_recorder "
                "или явный allow_no_journal=True для тестового режима",
                code="call_log_not_configured",
            )
        started = time.monotonic()
        ctx = _CallContext(
            correlation_id=(
                _clip(correlation_id, _CORRELATION_MAX) or str(uuid4())
            ),
            purpose=_clip(purpose, _LABEL_MAX) or "unspecified",
            task_id=task_id,
            prompt_version=_clip(prompt_version, _LABEL_MAX),
            skill_version=_clip(skill_version, _LABEL_MAX),
            step=_clip(step, _LABEL_MAX),
        )

        settings: LLMSettings | None = None
        classification: DataSecurityLevel | None = None
        decision: LLMPolicyDecision | None = None
        policy: str | None = None
        reason_code: str | None = None
        error_code: str | None = None
        status = LLMCallStatus.ERROR
        input_tokens: int | None = None
        output_tokens: int | None = None
        total_tokens: int | None = None
        cost_est: Decimal | None = None
        cost_status = LLMCallCostStatus.UNKNOWN

        try:
            # 1. Проект и его уровень конфиденциальности (без сети/ключа).
            try:
                project = await self._load_project_safe(project_id)
            except LLMProviderError as exc:
                error_code = exc.code or "project_load_error"
                raise
            if project is None:
                status = LLMCallStatus.DENIED
                policy = POLICY_REQUEST
                reason_code = "project_not_found"
                raise ValueError(f"Проект {project_id} не найден")
            if isinstance(project.data_security_level, DataSecurityLevel):
                classification = project.data_security_level

            # 2. Активные настройки провайдера.
            try:
                settings = await self._load_active_settings_safe()
            except LLMProviderError as exc:
                error_code = exc.code or "settings_load_error"
                raise
            if settings is None:
                await self._retire_current()
                status = LLMCallStatus.DENIED
                policy = POLICY_RUNTIME
                reason_code = "llm_not_configured"
                raise LLMProviderError(
                    "LLM не настроена: нет активного провайдера",
                    code="llm_not_configured",
                )

            # 3. Светофор данных G-B01 — до расшифровки ключа, адаптера, сети.
            decision = evaluate_llm_call_policy(
                classification,
                settings,
                external_allowed_hosts=self._external_allowed_hosts,
                local_allowed_hosts=self._local_allowed_hosts,
            )
            policy = POLICY_NAME
            reason_code = decision.code
            if not decision.allowed:
                status = LLMCallStatus.DENIED
                logger.warning(
                    "llm_policy_denied code=%s provider=%s model=%s "
                    "project_id=%s correlation_id=%s",
                    decision.code,
                    _provider_value(settings),
                    settings.model_name,
                    project_id,
                    ctx.correlation_id,
                )
                raise LLMPolicyDeniedError(decision.code, decision.reason)

            # 4. Адаптер: расшифровка ключа + фабрика (только после allow).
            try:
                adapter = await self._acquire_adapter(settings)
            except LLMProviderError as exc:
                error_code = exc.code or "adapter_init_error"
                raise

            # 5. Вызов провайдера с измерением latency и учётом usage.
            try:
                try:
                    logger.info(
                        "llm_request provider=%s model=%s project_id=%s "
                        "correlation_id=%s purpose=%s",
                        _provider_value(settings),
                        settings.model_name,
                        project_id,
                        ctx.correlation_id,
                        ctx.purpose,
                    )
                    raw = await adapter.generate(
                        prompt,
                        system_prompt,
                        project_id=project_id,
                    )
                finally:
                    await self._release_adapter()

                (
                    content,
                    input_tokens,
                    output_tokens,
                    total_tokens,
                ) = _extract_result(raw)
                cost_est, cost_status = self._estimate_cost(
                    settings, input_tokens, output_tokens
                )
                status = LLMCallStatus.SUCCESS
                return content
            except asyncio.CancelledError:
                status = LLMCallStatus.STOPPED
                error_code = "cancelled"
                raise
            except LLMProviderError as exc:
                status = LLMCallStatus.ERROR
                error_code = exc.code or "provider_error"
                raise
            except TimeoutError:
                status = LLMCallStatus.ERROR
                error_code = "timeout"
                raise
            except Exception:
                status = LLMCallStatus.ERROR
                error_code = "internal_error"
                raise
        except LLMPolicyDeniedError:
            raise
        except LLMProviderError:
            raise
        except asyncio.CancelledError:
            if status is not LLMCallStatus.DENIED:
                status = LLMCallStatus.STOPPED
                error_code = error_code or "cancelled"
            raise
        except ValueError:
            # Неизвестный уровень/битый запрос: статус выставлен выше.
            raise
        except Exception:
            if status is not LLMCallStatus.DENIED:
                status = LLMCallStatus.ERROR
                error_code = error_code or "internal_error"
            raise
        finally:
            latency_ms = max(0, int(round((time.monotonic() - started) * 1000)))
            entry = LLMCallLog(
                correlation_id=ctx.correlation_id,
                purpose=ctx.purpose,
                project_id=project_id,
                task_id=ctx.task_id,
                provider=(
                    _clip(_provider_value(settings), _PROVIDER_MAX)
                    if settings is not None
                    else None
                ),
                model=(
                    _clip(settings.model_name, _LABEL_MAX)
                    if settings is not None
                    else None
                ),
                classification=(
                    classification.value if classification is not None else None
                ),
                prompt_version=ctx.prompt_version,
                skill_version=ctx.skill_version,
                step=ctx.step,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                cost_est=cost_est,
                cost_status=cost_status,
                latency_ms=latency_ms,
                status=status,
                policy=_clip(policy, _POLICY_MAX),
                reason_code=_clip(reason_code, _POLICY_MAX),
                error_code=_clip(error_code, _POLICY_MAX),
            )
            await self._write_call_log(
                entry,
                call_failed=status is not LLMCallStatus.SUCCESS,
            )

    async def health_check(self) -> bool:
        """Проверить доступность активного провайдера. Никогда не бросает."""
        try:
            settings = await self._load_active_settings_safe()
            if settings is None:
                await self._retire_current()
                return False

            adapter = await self._acquire_adapter(settings)
            try:
                return await adapter.health_check()
            finally:
                await self._release_adapter()
        except Exception:
            return False

    async def invalidate(self) -> None:
        """Сбросить кэш (после смены настроек)."""
        await self._retire_current()

    async def aclose(self) -> None:
        """Освободить ресурсы."""
        await self._retire_current()

    # ---------- Call log (G-B02) ----------

    def _estimate_cost(
        self,
        settings: LLMSettings,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> tuple[Decimal | None, LLMCallCostStatus]:
        if self._cost_estimator is None:
            return None, LLMCallCostStatus.UNKNOWN
        return self._cost_estimator.estimate(
            provider=_provider_value(settings) if settings is not None else None,
            model=settings.model_name if settings is not None else None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    async def _write_call_log(
        self,
        entry: LLMCallLog,
        *,
        call_failed: bool,
    ) -> None:
        """Записать attempt в журнал.

        Если журнал недоступен: при ошибке/отказе исходное исключение важнее
        (пишем ERROR в лог и пробрасываем его), а при успешном вызове
        непокрытый журналом успех не отдаётся вызывающему (fail-closed:
        `LLMProviderError`, code=call_log_write_error).
        """
        recorder = self._call_log_recorder
        if recorder is None:
            if self._allow_no_journal:
                return
            if call_failed:
                logger.error(
                    "llm_call_log_not_configured correlation_id=%s status=%s",
                    entry.correlation_id,
                    entry.status.value,
                )
                return
            raise LLMProviderError(
                "Журнал вызовов LLM не настроен",
                code="call_log_not_configured",
            )
        try:
            await recorder(entry)
        except Exception as exc:
            logger.error(
                "llm_call_log_write_failed correlation_id=%s error_type=%s "
                "status=%s",
                entry.correlation_id,
                type(exc).__name__,
                entry.status.value,
            )
            if not call_failed:
                raise LLMProviderError(
                    "Не удалось записать журнал вызова LLM",
                    code="call_log_write_error",
                ) from exc

    # ---------- Cache ----------

    async def _acquire_adapter(self, settings: LLMSettings) -> LLMProviderPort:
        cache_key = (settings.id, settings.updated_at)

        async with self._lock:
            if (
                self._adapter is not None
                and self._cache_key == cache_key
                and self._clock() - self._cached_at < self._ttl_seconds
            ):
                self._in_flight += 1
                return self._adapter

            api_key = await self._load_api_key_safe(settings.id)
            try:
                new_adapter = self._adapter_factory(settings, api_key)
            except LLMProviderError:
                raise
            except Exception as exc:
                raise LLMProviderError(
                    "Не удалось построить LLM-адаптер",
                    code="adapter_init_error",
                ) from exc

            if self._adapter is not None:
                self._retired.append(self._adapter)

            self._adapter = new_adapter
            self._cache_key = cache_key
            self._cached_at = self._clock()
            self._in_flight += 1
            logger.info(
                "llm_adapter_created provider=%s model=%s settings_id=%s",
                _provider_value(settings),
                settings.model_name,
                settings.id,
            )
            return new_adapter

    async def _release_adapter(self) -> None:
        async with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            retired: list[LLMProviderPort] = []
            if self._in_flight == 0 and self._retired:
                retired = self._retired
                self._retired = []

        for adapter in retired:
            await adapter.aclose()

    async def _retire_current(self) -> None:
        async with self._lock:
            if self._adapter is not None:
                self._retired.append(self._adapter)
                self._adapter = None
                self._cache_key = None
                self._cached_at = float("-inf")

            retired: list[LLMProviderPort] = []
            if self._in_flight == 0 and self._retired:
                retired = self._retired
                self._retired = []

        for adapter in retired:
            await adapter.aclose()

    # ---------- Loaders ----------

    async def _load_project_safe(self, project_id: UUID) -> Project | None:
        try:
            return await self._load_project(project_id)
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Не удалось загрузить проект для светофора",
                code="project_load_error",
            ) from exc

    async def _load_active_settings_safe(self) -> LLMSettings | None:
        try:
            return await self._load_active_settings()
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Не удалось загрузить настройки LLM",
                code="settings_load_error",
            ) from exc

    async def _load_api_key_safe(self, settings_id: UUID) -> str | None:
        try:
            return await self._load_api_key(settings_id)
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Не удалось расшифровать API-ключ LLM",
                code="key_decryption_error",
            ) from exc

    # ---------- Factory ----------

    def _build_adapter(
        self,
        settings: LLMSettings,
        api_key: str | None,
    ) -> LLMProviderPort:
        params = {
            key: value
            for key, value in (settings.params or {}).items()
            if value is not None
        }

        if settings.provider is LLMProvider.QWEN:
            return QwenAdapter(
                model_name=settings.model_name,
                base_url=settings.base_url or QwenAdapter.DEFAULT_BASE_URL,
                api_key=api_key,
                params=params,
            )

        if settings.provider is LLMProvider.OPENAI_COMPATIBLE:
            if not settings.base_url:
                raise LLMProviderError(
                    "Для openai_compatible не задан base_url",
                    code="adapter_config_error",
                )
            return OpenAICompatibleAdapter(
                model_name=settings.model_name,
                base_url=settings.base_url,
                api_key=api_key,
                params=params,
            )

        raise LLMProviderError(
            f"Неизвестный LLM-провайдер: {settings.provider}",
            code="unknown_provider",
        )


# ---------- Journal helpers (G-B02) ----------


def _clip(value: object, limit: int) -> str | None:
    """Обрезать строку контекста до размера колонки; пустое → None.

    Никаких сырых prompt/response/текстов ошибок сюда не передаётся —
    только короткие идентификаторы/метки вызывающего кода.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:limit]


def _provider_value(settings: LLMSettings | None) -> str | None:
    if settings is None:
        return None
    provider = settings.provider
    value = getattr(provider, "value", provider)
    return str(value) if value is not None else None


def _extract_result(
    raw: str | LLMResult,
) -> tuple[str, int | None, int | None, int | None]:
    """Достать content и usage. Строка → токены честно None (не выдумываем)."""
    if isinstance(raw, LLMResult):
        if not isinstance(raw.content, str):
            raise LLMProviderError(
                "LLM-провайдер вернул некорректный ответ",
                code="invalid_response",
            )
        input_tokens = _token_count(raw.input_tokens)
        output_tokens = _token_count(raw.output_tokens)
        total_tokens = _token_count(raw.total_tokens)
        if (
            total_tokens is None
            and input_tokens is not None
            and output_tokens is not None
        ):
            total_tokens = input_tokens + output_tokens
        return raw.content, input_tokens, output_tokens, total_tokens
    if isinstance(raw, str):
        return raw, None, None, None
    raise LLMProviderError(
        "LLM-провайдер вернул некорректный ответ",
        code="invalid_response",
    )


def _token_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value
