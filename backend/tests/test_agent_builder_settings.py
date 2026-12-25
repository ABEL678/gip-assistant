"""Тесты настроек интеграции К7 (3.3): fail-closed и разбор параметров."""

from __future__ import annotations

import httpx
import pytest

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.bootstrap import build_agent_builder_port
from backend.src.config.settings import Settings

BASE = "https://sod.example.ru/api/v1"
PROJECT_ID = "11111111-1111-1111-1111-111111111111"


def _settings(**overrides) -> Settings:
    values = {
        "SOD_AGENT_BUILDER_ENABLED": True,
        "SOD_BASE_URL": BASE,
        "SOD_AGENT_BUILDER_TOKEN": "sod-token",
        "SOD_AGENT_BUILDER_PROJECT_MAP": f"{PROJECT_ID}=sod-ext-1",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_enabled_builds_client():
    settings = _settings()
    assert settings.agent_builder_ready is True
    port = build_agent_builder_port(settings)
    assert isinstance(port, AgentBuilderClient)


@pytest.mark.parametrize(
    "overrides",
    [
        {"SOD_AGENT_BUILDER_ENABLED": False},
        {"SOD_AGENT_BUILDER_TOKEN": ""},
        {"SOD_AGENT_BUILDER_TOKEN": "   "},
        {"SOD_BASE_URL": ""},
    ],
)
def test_fail_closed_returns_none_without_client(monkeypatch, overrides):
    def _boom(*args, **kwargs):
        raise AssertionError("клиент не должен создаваться при выключенной интеграции")

    monkeypatch.setattr(httpx, "AsyncClient", _boom)
    settings = _settings(**overrides)
    assert settings.agent_builder_ready is False
    assert build_agent_builder_port(settings) is None


def test_default_scopes_are_all_k7_scopes():
    settings = Settings(_env_file=None)
    assert settings.agent_builder_scopes_set == frozenset(
        {"agent:read", "agent:write", "agent:run", "agent:resume"}
    )
    assert settings.SOD_AGENT_BUILDER_ENABLED is False
    assert settings.agent_builder_ready is False


def test_scopes_csv_and_empty_fail_closed():
    settings = _settings(SOD_AGENT_BUILDER_SCOPES=" agent:read , agent:run ")
    assert settings.agent_builder_scopes_set == frozenset(
        {"agent:read", "agent:run"}
    )
    empty = _settings(SOD_AGENT_BUILDER_SCOPES="")
    assert empty.agent_builder_scopes_set == frozenset()
    # Пустой набор scope — ни один вызов не разрешён (fail-closed в клиенте).
    port = build_agent_builder_port(empty)
    assert port is not None
    assert port._scopes == frozenset()


def test_project_map_parsing_and_normalization():
    settings = _settings(
        SOD_AGENT_BUILDER_PROJECT_MAP=(
            f" {PROJECT_ID.upper()} = sod-ext-1 , broken , "
            "22222222-2222-2222-2222-222222222222=sod-ext-2"
        )
    )
    mapping = settings.agent_builder_project_map
    assert mapping == {
        PROJECT_ID: "sod-ext-1",
        "22222222-2222-2222-2222-222222222222": "sod-ext-2",
    }
    assert _settings(SOD_AGENT_BUILDER_PROJECT_MAP="").agent_builder_project_map == {}


def test_company_is_diagnostic_only():
    settings = _settings(SOD_AGENT_BUILDER_COMPANY="stream-kad")
    port = build_agent_builder_port(settings)
    assert settings.SOD_AGENT_BUILDER_COMPANY == "stream-kad"
    # Компания не уходит в запросы СОД: клиент её вообще не хранит.
    assert not hasattr(port, "_company")
