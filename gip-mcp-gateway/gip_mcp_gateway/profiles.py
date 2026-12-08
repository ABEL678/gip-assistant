"""Профили агентов и фиксированный реестр Tool (шаг 4.3).

Набор Tool фиксирован тремя (RULES.md §12.5.3): добавление четвёртого — только
через ревью `ARCHITECTURE.md §7.6`. Профиль агента задаётся env
`GATEWAY_AGENT_PROFILE`; в шаге 4.3 единственный профиль — `agent_rfi`.
"""

TOOL_READ_RFI_REMARKS = "read_rfi_remarks"
TOOL_CREATE_RFI = "create_rfi"
TOOL_SEND_NOTIFICATION = "send_notification"

# Действие журнала для tool send_notification (внешней доставки нет:
# решение владельца 09.12.2026 — пишем только AgentLog).
ACTION_NOTIFY = "notify"

PROFILE_AGENT_RFI = "agent_rfi"

# Порядок фиксирован: используется в /healthz и в описании MCP-сервера.
TOOLS: tuple[str, ...] = (
    TOOL_READ_RFI_REMARKS,
    TOOL_CREATE_RFI,
    TOOL_SEND_NOTIFICATION,
)

ALLOWED_TOOLS: frozenset[str] = frozenset(TOOLS)

# Профиль агента RFI (RULES.md §12.5.4): доступны все три Tool.
agent_rfi: frozenset[str] = ALLOWED_TOOLS

PROFILES: dict[str, frozenset[str]] = {
    PROFILE_AGENT_RFI: ALLOWED_TOOLS,
}


class ProfileError(Exception):
    """Ошибка политики профиля агента."""


class UnknownProfileError(ProfileError):
    """Профиль не зарегистрирован (неизвестное значение env)."""


class UnknownToolError(ProfileError):
    """Tool не входит в фиксированный реестр."""


class ToolNotAllowedError(ProfileError):
    """Tool существует, но не разрешён профилю агента."""


def tools_for_profile(profile: str) -> frozenset[str]:
    """Набор Tool, разрешённых профилю.

    Raises:
        UnknownProfileError: профиль не зарегистрирован.
    """
    try:
        return PROFILES[profile]
    except KeyError as err:
        raise UnknownProfileError(
            f"Профиль {profile!r} не разрешён: доступны {sorted(PROFILES)}"
        ) from err


def ensure_tool_allowed(tool: str, profile: str) -> None:
    """Проверить, что Tool разрешён профилю; backend при отказе не вызывается.

    Raises:
        UnknownToolError: Tool не из фиксированного реестра.
        ToolNotAllowedError: Tool не разрешён профилю.
        UnknownProfileError: профиль не зарегистрирован.
    """
    if tool not in ALLOWED_TOOLS:
        raise UnknownToolError(
            f"Tool {tool!r} не входит в реестр: разрешены {list(TOOLS)}"
        )
    allowed = tools_for_profile(profile)
    if tool not in allowed:
        raise ToolNotAllowedError(
            f"Tool {tool!r} не разрешён профилю {profile!r}: "
            f"доступны {sorted(allowed)}"
        )
