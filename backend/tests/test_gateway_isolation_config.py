"""Конфигурационный тест: gateway остаётся internal-only и без доступа к БД."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _gateway_block(text: str) -> str:
    start = text.index("  gateway:")
    end = text.index("\nvolumes:", start)
    return text[start:end]


def test_gateway_compose_is_internal_only_without_db_env():
    text = (ROOT / "docker" / "docker-compose.yml").read_text(encoding="utf-8")
    gateway = _gateway_block(text)
    assert "- agent_net" in gateway
    assert "GATEWAY_TOKEN_SECRET" in gateway
    assert "GATEWAY_SERVICE_TOKEN" in gateway
    for forbidden in ("DB_HOST", "DB_PASSWORD", "DATABASE_URL", "POSTGRES", "GATEWAY_AGENT_TOKEN"):
        assert forbidden not in gateway
    network = text[text.index("  agent_net:") :]
    assert "internal: true" in network


def test_gateway_package_has_no_database_driver():
    pyproject = (ROOT / "gip-mcp-gateway" / "pyproject.toml").read_text(
        encoding="utf-8"
    ).lower()
    for forbidden in ("sqlalchemy", "asyncpg", "psycopg"):
        assert forbidden not in pyproject


# ---------- MINOR-2: compose/.env.example/README для квот и таймаутов ----------

_QUOTA_TIMEOUT_DEFAULTS = {
    "GATEWAY_TOOL_TIMEOUT_SECONDS": "15",
    "GATEWAY_TOOL_TIMEOUT_OVERRIDES_JSON": "",
    "GATEWAY_QUOTA_WINDOW_SECONDS": "60",
    "GATEWAY_QUOTA_PER_SUBJECT": "120",
    "GATEWAY_QUOTA_PER_PROJECT": "300",
    "GATEWAY_QUOTA_PER_TOOL": "60",
    "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON": "",
}


def test_gateway_compose_passes_quota_and_timeout_env_with_code_defaults():
    """Семь новых переменных проброшены в контейнер ${VAR:-default}, и
    значения по умолчанию совпадают с дефолтами кода (settings.py)."""
    from gip_mcp_gateway.settings import GatewaySettings

    text = (ROOT / "docker" / "docker-compose.yml").read_text(encoding="utf-8")
    gateway = _gateway_block(text)
    for name, expected in _QUOTA_TIMEOUT_DEFAULTS.items():
        used_default = expected if expected else ""
        assert f"{name}: ${{{name}:-{used_default}}}" in gateway, name
        code_default = GatewaySettings.model_fields[name].default
        if isinstance(code_default, str):
            assert code_default == expected, name
        elif isinstance(code_default, float):
            assert float(expected) == code_default, name
        else:
            assert str(code_default) == expected, name


def test_gateway_quota_timeout_documented_with_units():
    """`.env.example` и README описывают те же переменные со значениями по
    умолчанию и единицами измерения (секунды / вызовы за окно)."""
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    env_lines = {
        line.split("=", 1)[0]: line.split("=", 1)[1]
        for line in env_example.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    for name, expected in _QUOTA_TIMEOUT_DEFAULTS.items():
        assert env_lines.get(name) == expected, name
    assert "секунд" in env_example
    assert "вызовов" in env_example

    readme = (ROOT / "gip-mcp-gateway" / "README.md").read_text(
        encoding="utf-8"
    )
    for name in _QUOTA_TIMEOUT_DEFAULTS:
        assert name in readme, name
    assert "секунд" in readme
