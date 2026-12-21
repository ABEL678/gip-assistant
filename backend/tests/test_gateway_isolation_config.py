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
