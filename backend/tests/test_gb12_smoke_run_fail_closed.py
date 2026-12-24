"""G-B12 (MINOR): `smoke run`/`prepare` fail-closed на не-`test_*` DSN.

`run` раньше при отсутствии/не-`test_*` DSN только пропускал DB-проверки и
всё равно выполнял MCP-вызовы записи (`create_rfi`, HTTP backend) по
указанным URL. Теперь без `test_*` DSN (или с невалидным DSN) он отвечает
`blocked` (exit 2) ДО любых действий: ни MCP-проверок, ни подключения к БД.
Здесь всё замокано — реальные сеть/БД не трогаются.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.scripts import smoke_mcp_live as live
from backend.scripts import smoke_mcp_live_checks as checks

_TEST_DSN = "postgresql+psycopg2://gip:gip@127.0.0.1:5598/test_gip_smoke"


def _run_args(prepared_file: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        prepared_file=prepared_file,
        mcp_url=None,
        backend_url=None,
        database_url=None,
        agent_token=None,
        readonly_token=None,
        service_token=None,
        project_id=None,
        foreign_project_id=None,
        goal_id=None,
        marker=None,
        gateway_log=None,
        json_out=None,
    )


def _prepared(
    tmp_path,
    *,
    database_url: str | None = _TEST_DSN,
    drop_database_url: bool = False,
    **overrides,
) -> str:
    data = {
        "mcp_url": "http://127.0.0.1:18080/mcp",
        "backend_url": "http://127.0.0.1:18000",
        "database_url": database_url,
        "agent_token": "header.payload.signature",
        "project_id": str(uuid4()),
        "goal_id": str(uuid4()),
    }
    data.update(overrides)
    if drop_database_url:
        data.pop("database_url", None)
    path = tmp_path / "prepared.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "database_url",
    [
        None,
        "",
        "not-a-dsn",
        "postgresql+psycopg2://gip:gip@127.0.0.1:5432/gip_assistant",
        "postgresql+psycopg2://gip:gip@127.0.0.1:5432/xtest_db",
        "postgresql+psycopg2://gip:gip@127.0.0.1:5432",
    ],
)
async def test_run_refuses_missing_or_non_test_dsn_before_any_action(
    tmp_path, monkeypatch, capsys, database_url
):
    path = _prepared(
        tmp_path,
        database_url=database_url,
        drop_database_url=database_url is None,
    )

    actions: list[str] = []

    async def forbidden_mcp(*args, **kwargs):  # pragma: no cover - не должен зваться
        actions.append("mcp_checks")

    def forbidden_engine(*args, **kwargs):  # pragma: no cover - не должен зваться
        actions.append("make_engine")
        raise AssertionError("DB connection must not be opened for non-test DSN")

    def forbidden_env(*args, **kwargs):  # pragma: no cover - не должен зваться
        actions.append("apply_db_env")

    monkeypatch.setattr(checks, "_run_mcp_checks", forbidden_mcp)
    monkeypatch.setattr(checks, "make_engine", forbidden_engine)
    monkeypatch.setattr(checks, "apply_db_env", forbidden_env)

    code = await checks.run_smoke(_run_args(path))

    assert code == 2
    assert actions == []
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked"
    assert "refused" in result["reason"]
    assert result["checks"] == []


@pytest.mark.asyncio
async def test_run_with_test_dsn_proceeds_to_mcp_checks(tmp_path, monkeypatch, capsys):
    path = _prepared(tmp_path)
    seen: dict[str, object] = {}

    async def fake_mcp(cfg, engine, marker, checks_list, gateway_log):
        seen["database_url"] = cfg["database_url"]
        seen["engine"] = engine
        checks_list.append({"id": "stub", "status": "passed", "detail": ""})

    monkeypatch.setattr(checks, "_run_mcp_checks", fake_mcp)
    monkeypatch.setattr(checks, "make_engine", lambda dsn: ("engine", dsn))
    monkeypatch.setattr(
        checks, "apply_db_env", lambda url: seen.setdefault("db_name", url.database)
    )

    code = await checks.run_smoke(_run_args(path))

    assert code == 0
    assert seen["database_url"] == _TEST_DSN
    assert seen["engine"] == ("engine", _TEST_DSN)
    assert seen["db_name"] == "test_gip_smoke"
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert result["checks"] == [{"id": "stub", "status": "passed", "detail": ""}]


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql+psycopg2://gip:gip@127.0.0.1:5432/gip_assistant",
        "postgresql+psycopg2://gip:gip@127.0.0.1:5432",
        "not-a-dsn",
    ],
)
def test_prepare_refuses_non_test_dsn_without_db_or_file(tmp_path, monkeypatch, capsys, dsn):
    prepared = tmp_path / "prepared.json"
    actions: list[str] = []

    def forbidden_seed(*args, **kwargs):  # pragma: no cover - не должен зваться
        actions.append("seed")
        raise AssertionError("prepare must not touch DB for non-test DSN")

    monkeypatch.setattr(live, "_seed_test_db", forbidden_seed)
    args = SimpleNamespace(
        dsn=dsn,
        token_secret="s" * 32,
        prepared_file=str(prepared),
        mcp_url="http://127.0.0.1:18080/mcp",
        backend_url="http://127.0.0.1:18000",
    )

    code = live.cmd_prepare(args)

    assert code == 2
    assert actions == []
    assert not prepared.exists()
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked"
    assert result["checks"] == []
