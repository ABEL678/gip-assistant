"""Светофор данных LLM — fail-closed политика размещения и endpoint (G-B01).

Требования: FR-13, 152-ФЗ (P0-01 аудита backend). Модуль доменный и чистый:
не зависит от FastAPI/SQLAlchemy/Pydantic и не выполняет сети/расшифровки.

Правила (все проверки — ДО расшифровки ключа, создания адаптера и сети):

* неизвестный/пустой (None) уровень конфиденциальности проекта → deny;
* неизвестный провайдер / неизвестное размещение / некорректный endpoint → deny;
* `red` — разрешён только локальный контур, и только `qwen` (локальная модель).
  Любой внешний endpoint (включая `qwen` с внешним `base_url`) → deny;
* `yellow` наружу → deny: формального механизма обезличивания в ГИП пока нет,
  поэтому внешний вызов для `yellow` запрещён полностью (fail-closed);
* внешний вызов разрешён только для `green`, только по `https` и только на
  хост из настраиваемого allowlist внешних хостов. Пустой allowlist = внешние
  вызовы запрещены (никаких «российских хостов по умолчанию» не зашито);
* «локальный» = петлевой хост (`localhost`, `127.0.0.0/8`, `::1`) либо хост из
  настраиваемого перечня локального контура организации
  (`LLM_LOCAL_ALLOWED_HOSTS`). Внешний `qwen` с произвольным URL локальным
  не считается;
* явное размещение (`LLMSettings.placement`) не может расходиться с фактическим
  endpoint: `local` + внешний хост или `external` + локальный хост → deny.
"""

from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit

from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.ports.llm_provider import (
    DEFAULT_LOCAL_QWEN_BASE_URL,
    LLMProviderError,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMProvider,
    LLMProviderPlacement,
)

POLICY_NAME = "llm_data_security"


@dataclass(frozen=True)
class LLMPolicyDecision:
    """Результат проверки светофора данных."""

    allowed: bool
    code: str
    reason: str
    classification: DataSecurityLevel | None
    placement: LLMProviderPlacement | None


class LLMPolicyDeniedError(LLMProviderError, ValueError):
    """Отказ светофора данных (G-B01).

    Наследует и `LLMProviderError` (контракт LLM-порта, ошибки настройки), и
    `ValueError` (исторический тип отказа светофора в runtime — обратная
    совместимость вызывающего кода и тестов). `code`/`policy` — машинные
    коды без секретов; `str(exc)` — безопасное человекочитаемое объяснение.
    """

    def __init__(
        self,
        code: str,
        reason: str,
        *,
        policy: str = POLICY_NAME,
    ) -> None:
        super().__init__(reason, code=code)
        self.reason = reason
        self.policy = policy


def evaluate_llm_call_policy(
    level: DataSecurityLevel | None,
    settings: LLMSettings,
    *,
    external_allowed_hosts: frozenset[str] = frozenset(),
    local_allowed_hosts: frozenset[str] = frozenset(),
) -> LLMPolicyDecision:
    """Решить, допустим ли вызов LLM с данным уровнем проекта.

    Ничего не выбрасывает: вызывающий сам решает, превращать ли `allowed=False`
    в `LLMPolicyDeniedError` (runtime делает это до ключа/адаптера/сети).
    """
    classification = level if isinstance(level, DataSecurityLevel) else None
    if classification is None:
        return _deny(
            "unknown_classification",
            "LLM запрещён: уровень конфиденциальности проекта не задан или "
            "неизвестен (fail-closed)",
            None,
            None,
        )

    provider = settings.provider if isinstance(settings.provider, LLMProvider) else None
    if provider is None:
        return _deny(
            "unknown_provider",
            "LLM запрещён: неизвестный провайдер (fail-closed)",
            classification,
            None,
        )

    url = _effective_base_url(settings, provider)
    parsed = _parse_endpoint(url)
    if parsed is None:
        return _deny(
            "invalid_endpoint",
            "LLM запрещён: endpoint провайдера не задан или некорректен "
            "(fail-closed)",
            classification,
            None,
        )

    host = parsed[0]
    scheme = parsed[1]
    local_hosts = _normalize_hosts(local_allowed_hosts)
    endpoint_is_local = _is_loopback(host) or host in local_hosts

    declared = settings.placement
    if declared is None:
        placement = (
            LLMProviderPlacement.LOCAL
            if endpoint_is_local
            else LLMProviderPlacement.EXTERNAL
        )
    elif isinstance(declared, LLMProviderPlacement):
        placement = declared
        if (placement is LLMProviderPlacement.LOCAL) != endpoint_is_local:
            return _deny(
                "placement_mismatch",
                "LLM запрещён: заявленное размещение провайдера не совпадает "
                "с фактическим endpoint (fail-closed)",
                classification,
                placement,
            )
    else:
        return _deny(
            "unknown_placement",
            "LLM запрещён: неизвестное размещение провайдера (fail-closed)",
            classification,
            None,
        )

    if placement is LLMProviderPlacement.LOCAL:
        if classification is DataSecurityLevel.RED and provider is not LLMProvider.QWEN:
            return _deny(
                "red_provider_forbidden",
                "LLM запрещён: проект в красной зоне (data_security_level=red) — "
                "разрешён только локальный qwen",
                classification,
                placement,
            )
        return LLMPolicyDecision(
            allowed=True,
            code="allowed_local",
            reason="Локальный вызов LLM разрешён",
            classification=classification,
            placement=placement,
        )

    # Внешний endpoint: red/yellow наружу запрещены.
    if classification is DataSecurityLevel.RED:
        return _deny(
            "red_external_forbidden",
            "LLM запрещён: проект в красной зоне (data_security_level=red) — "
            "внешний провайдер запрещён",
            classification,
            placement,
        )
    if classification is DataSecurityLevel.YELLOW:
        return _deny(
            "yellow_external_not_anonymized",
            "LLM запрещён: проект в жёлтой зоне (data_security_level=yellow) — "
            "внешний вызов без обезличивания запрещён",
            classification,
            placement,
        )

    # Остался только green (неизвестные уровни отсечены выше).
    if scheme != "https":
        return _deny(
            "external_requires_https",
            "LLM запрещён: внешний endpoint должен использовать https",
            classification,
            placement,
        )
    if host not in _normalize_hosts(external_allowed_hosts):
        return _deny(
            "endpoint_not_allowlisted",
            "LLM запрещён: endpoint не входит в разрешённый перечень внешних "
            "хостов (fail-closed)",
            classification,
            placement,
        )
    return LLMPolicyDecision(
        allowed=True,
        code="allowed_external_allowlisted",
        reason="Внешний вызов LLM по разрешённому https endpoint допустим",
        classification=classification,
        placement=placement,
    )


def _deny(
    code: str,
    reason: str,
    classification: DataSecurityLevel | None,
    placement: LLMProviderPlacement | None,
) -> LLMPolicyDecision:
    return LLMPolicyDecision(
        allowed=False,
        code=code,
        reason=reason,
        classification=classification,
        placement=placement,
    )


def _effective_base_url(
    settings: LLMSettings,
    provider: LLMProvider,
) -> str | None:
    raw = (settings.base_url or "").strip()
    if raw:
        return raw
    if provider is LLMProvider.QWEN:
        return DEFAULT_LOCAL_QWEN_BASE_URL
    return None


def _parse_endpoint(url: str | None) -> tuple[str, str] | None:
    """Вернуть `(normalized_host, scheme)` или `None` для некорректного URL."""
    if not url:
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    if not parsed.hostname:
        return None
    # Учётные данные в URL, query и fragment — признак нештатного endpoint:
    # fail-closed, чтобы нельзя было подменить хост/проксировать «мимо».
    if parsed.username is not None or parsed.password is not None:
        return None
    if parsed.query or parsed.fragment:
        return None
    host = parsed.hostname.strip().lower().rstrip(".")
    if not host:
        return None
    return host, scheme


def _is_loopback(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _normalize_hosts(hosts: frozenset[str] | set[str] | tuple[str, ...]) -> set[str]:
    result: set[str] = set()
    for raw in hosts or ():
        if not isinstance(raw, str):
            continue
        value = raw.strip().lower().rstrip(".")
        if value:
            result.add(value)
    return result
