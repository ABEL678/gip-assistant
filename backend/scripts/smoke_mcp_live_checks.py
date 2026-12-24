"""G-B12 live smoke: проверки живого стека MCP/LLMCallLog (без wipe/dev-БД).

Вызывается из ``smoke_mcp_live.py run``. Все проверки БД допускаются только
для DSN с именем базы ``test_*`` (см. ``is_test_db``).
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx

from backend.scripts.smoke_live_common import (
    EXPECTED_TOOLS,
    FORBIDDEN_LLM_COLUMNS,
    REQUIRED_LLM_COLUMNS,
    UNKNOWN_TOOL,
    apply_db_env,
    blocked_result,
    emit_result,
    git_commit,
    is_test_db,
    jwt_claims,
    make_engine,
    now_iso,
    parse_dsn,
    row_dict,
    scan_text,
)


@asynccontextmanager
async def _mcp_session(mcp_url: str, token: str):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    headers = {"Authorization": f"Bearer {token}"}
    async with streamablehttp_client(mcp_url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), 20)
            yield session


async def _db_latest(engine, sql: str, params: dict[str, Any]) -> dict[str, Any] | None:
    from sqlalchemy import text

    with engine.connect() as conn:
        row = conn.execute(text(sql), params).first()
    return row_dict(row) if row is not None else None


def resolve_config(args) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if args.prepared_file:
        cfg.update(json.loads(Path(args.prepared_file).read_text(encoding="utf-8")))
    env_map = {
        "mcp_url": "GIP_SMOKE_MCP_URL",
        "backend_url": "GIP_SMOKE_BACKEND_URL",
        "database_url": "GIP_SMOKE_DATABASE_URL",
        "agent_token": "GIP_SMOKE_AGENT_TOKEN",
        "readonly_token": "GIP_SMOKE_READONLY_TOKEN",
        "service_token": "GIP_SMOKE_SERVICE_TOKEN",
        "project_id": "GIP_SMOKE_PROJECT_ID",
        "foreign_project_id": "GIP_SMOKE_FOREIGN_PROJECT_ID",
        "goal_id": "GIP_SMOKE_GOAL_ID",
    }
    for key, env_name in env_map.items():
        if os.environ.get(env_name):
            cfg[key] = os.environ[env_name]
    for key in env_map:
        value = getattr(args, key, None)
        if value:
            cfg[key] = value
    if not cfg.get("foreign_project_id") and cfg.get("project_id"):
        cfg["foreign_project_id"] = str(uuid4())
    return cfg


def _check(checks: list[dict[str, Any]], check_id: str, status: str, detail: str = "") -> None:
    checks.append({"id": check_id, "status": status, "detail": detail})


async def _run_mcp_checks(cfg, engine, marker, checks, gateway_log) -> None:
    project_id = cfg["project_id"]
    foreign_project_id = cfg["foreign_project_id"]
    goal_id = cfg["goal_id"]
    agent_token = cfg["agent_token"]
    readonly_token = cfg.get("readonly_token")
    mcp_url = cfg["mcp_url"]
    backend_url = cfg["backend_url"].rstrip("/")
    service_token = cfg.get("service_token")
    main_sub = jwt_claims(agent_token).get("sub")
    readonly_sub = cfg.get("readonly_subject_id") or jwt_claims(readonly_token or "").get("sub")

    # 1) /mcp без токена → 401
    try:
        response = httpx.post(
            mcp_url,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "gb12-smoke", "version": "1.0"},
                },
            },
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            timeout=15,
        )
        ok = response.status_code == 401
        _check(checks, "mcp_401_without_token", "passed" if ok else "failed", f"http {response.status_code}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "mcp_401_without_token", "failed", f"{type(err).__name__}: {err}")

    # 2) живая MCP-сессия с основным токеном: ровно 3 Tool
    try:
        async with _mcp_session(mcp_url, agent_token) as session:
            tools = (await asyncio.wait_for(session.list_tools(), 20)).tools
            names = {tool.name for tool in tools}
            ok = names == EXPECTED_TOOLS and len(tools) == 3
            _check(checks, "mcp_list_tools_3", "passed" if ok else "failed", f"tools={sorted(names)}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "mcp_list_tools_3", "failed", f"{type(err).__name__}: {err}")
        return

    # 3) неизвестный Tool → ошибка MCP + durable denied/unknown_tool
    try:
        async with _mcp_session(mcp_url, agent_token) as session:
            res = await asyncio.wait_for(
                session.call_tool(UNKNOWN_TOOL, {"project_id": project_id, "title": marker, "message": marker}),
                30,
            )
            ok = bool(res.isError)
            _check(checks, "mcp_unknown_tool_error", "passed" if ok else "failed", f"isError={res.isError}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "mcp_unknown_tool_error", "failed", f"{type(err).__name__}: {err}")

    # 4) недостаточный scope (readonly token → create_rfi) → ошибка MCP
    if not readonly_token:
        _check(checks, "mcp_scope_denied", "skipped", "GIP_SMOKE_READONLY_TOKEN is not set")
    else:
        try:
            async with _mcp_session(mcp_url, readonly_token) as session:
                res = await asyncio.wait_for(
                    session.call_tool(
                        "create_rfi",
                        {"project_id": project_id, "title": marker, "rfi_cause_goal_id": goal_id},
                    ),
                    30,
                )
                ok = bool(res.isError)
                _check(checks, "mcp_scope_denied", "passed" if ok else "failed", f"isError={res.isError}")
        except Exception as err:  # noqa: BLE001
            _check(checks, "mcp_scope_denied", "failed", f"{type(err).__name__}: {err}")

    # 5) чужой проект → ошибка MCP
    try:
        async with _mcp_session(mcp_url, agent_token) as session:
            res = await asyncio.wait_for(
                session.call_tool("read_rfi_remarks", {"project_id": foreign_project_id}), 30
            )
            ok = bool(res.isError)
            _check(checks, "mcp_foreign_project_denied", "passed" if ok else "failed", f"isError={res.isError}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "mcp_foreign_project_denied", "failed", f"{type(err).__name__}: {err}")

    # 6) create_rfi в своём проекте → успех (бизнес-мутация в тестовой БД)
    try:
        async with _mcp_session(mcp_url, agent_token) as session:
            res = await asyncio.wait_for(
                session.call_tool(
                    "create_rfi",
                    {"project_id": project_id, "title": marker, "rfi_cause_goal_id": goal_id},
                ),
                30,
            )
            ok = not res.isError
            _check(checks, "mcp_create_rfi_success", "passed" if ok else "failed", f"isError={res.isError}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "mcp_create_rfi_success", "failed", f"{type(err).__name__}: {err}")

    # 7) прямой HTTP backend: 401/403/404 и позитивный 200
    if not service_token:
        _check(checks, "backend_http_authz", "skipped", "GIP_SMOKE_SERVICE_TOKEN is not set")
    else:
        try:
            async with httpx.AsyncClient(base_url=backend_url, timeout=15) as client:
                overdue = f"/api/agent-gateway/rfis/overdue?project_id={project_id}"
                auth = {"Authorization": f"Bearer {service_token}", "X-Agent-Token": agent_token}
                no_auth = await client.get(overdue)
                ok_200 = await client.get(overdue, headers=auth)
                service_only = await client.get(overdue, headers={"Authorization": f"Bearer {service_token}"})
                foreign = await client.get(
                    f"/api/agent-gateway/rfis/overdue?project_id={foreign_project_id}", headers=auth
                )
                scope_denied = None
                if readonly_token:
                    scope_denied = await client.post(
                        "/api/agent-gateway/rfis",
                        headers={"Authorization": f"Bearer {service_token}", "X-Agent-Token": readonly_token},
                        json={"project_id": project_id, "title": marker, "rfi_cause_goal_id": goal_id},
                    )
            ok = (
                no_auth.status_code == 401
                and ok_200.status_code == 200
                and service_only.status_code == 401
                and foreign.status_code == 404
                and (scope_denied is None or scope_denied.status_code == 403)
            )
            detail = (
                f"no_auth={no_auth.status_code} positive={ok_200.status_code} "
                f"service_only={service_only.status_code} foreign={foreign.status_code} "
                f"scope_denied={scope_denied.status_code if scope_denied is not None else 'n/a'}"
            )
            _check(checks, "backend_http_authz", "passed" if ok else "failed", detail)
        except Exception as err:  # noqa: BLE001
            _check(checks, "backend_http_authz", "failed", f"{type(err).__name__}: {err}")

    # 11) stdout gateway не содержит маркер ПД (если передан лог)
    if gateway_log:
        try:
            log_text = Path(gateway_log).read_text(encoding="utf-8", errors="replace")
            ok = marker not in log_text
            _check(checks, "gateway_stdout_no_pii", "passed" if ok else "failed", "marker absent" if ok else "PII marker found in gateway log")
        except Exception as err:  # noqa: BLE001
            _check(checks, "gateway_stdout_no_pii", "failed", f"{type(err).__name__}: {err}")
    else:
        _check(checks, "gateway_stdout_no_pii", "skipped", "--gateway-log not provided")

    # 8) durable journal: проверки БД
    if engine is None:
        for cid in (
            "db_unknown_tool_journal",
            "db_scope_denied_journal",
            "db_foreign_project_journal",
            "db_create_rfi_journal_no_pii",
            "db_revocation_immediate",
            "db_llm_call_log_denied_no_pii",
        ):
            _check(checks, cid, "skipped", "no test_* database DSN — DB/journal checks skipped")
        return

    await _run_db_checks(cfg, engine, marker, checks, project_id, main_sub, readonly_sub)


async def _run_db_checks(cfg, engine, marker, checks, project_id, main_sub, readonly_sub) -> None:
    from sqlalchemy import text

    backend_url = cfg["backend_url"].rstrip("/")
    mcp_url = cfg["mcp_url"]
    service_token = cfg.get("service_token")
    readonly_token = cfg.get("readonly_token")

    try:
        row = await _db_latest(
            engine,
            "SELECT * FROM tool_call_logs WHERE tool = :tool ORDER BY created_at DESC LIMIT 1",
            {"tool": UNKNOWN_TOOL},
        )
        ok = (
            row is not None
            and row["decision"] == "denied"
            and row["status"] == "denied"
            and row["error_code"] == "unknown_tool"
            and row["reason"] == "tool_not_registered"
            and marker not in scan_text(row)
        )
        _check(checks, "db_unknown_tool_journal", "passed" if ok else "failed", "denied/unknown_tool row without PII" if ok else f"row={row}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "db_unknown_tool_journal", "failed", f"{type(err).__name__}: {err}")

    if readonly_sub:
        try:
            row = await _db_latest(
                engine,
                "SELECT * FROM tool_call_logs WHERE tool = 'create_rfi' AND subject_id = CAST(:sub AS uuid) "
                "ORDER BY created_at DESC LIMIT 1",
                {"sub": readonly_sub},
            )
            ok = (
                row is not None
                and row["decision"] == "denied"
                and row["status"] == "denied"
                and row["error_code"] == "scope_required"
                and row["reason"] == "scope_required:rfi:write"
                and marker not in scan_text(row)
            )
            _check(checks, "db_scope_denied_journal", "passed" if ok else "failed", "denied/scope_required row" if ok else f"row={row}")
        except Exception as err:  # noqa: BLE001
            _check(checks, "db_scope_denied_journal", "failed", f"{type(err).__name__}: {err}")
    else:
        _check(checks, "db_scope_denied_journal", "skipped", "readonly subject id unavailable")

    try:
        row = await _db_latest(
            engine,
            "SELECT * FROM tool_call_logs WHERE tool = 'read_rfi_remarks' AND subject_id = CAST(:sub AS uuid) "
            "ORDER BY created_at DESC LIMIT 1",
            {"sub": main_sub},
        )
        ok = (
            row is not None
            and row["decision"] == "denied"
            and row["status"] == "denied"
            and row["error_code"] == "project_not_bound"
            and str(row["project_id"]) == project_id
            and marker not in scan_text(row)
        )
        _check(checks, "db_foreign_project_journal", "passed" if ok else "failed", "denied/project_not_bound row" if ok else f"row={row}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "db_foreign_project_journal", "failed", f"{type(err).__name__}: {err}")

    try:
        row = await _db_latest(
            engine,
            "SELECT * FROM tool_call_logs WHERE tool = 'create_rfi' AND subject_id = CAST(:sub AS uuid) "
            "AND status = 'success' ORDER BY created_at DESC LIMIT 1",
            {"sub": main_sub},
        )
        summary = (row or {}).get("argument_summary") or {}
        title_summary = summary.get("title") if isinstance(summary, dict) else None
        ok = (
            row is not None
            and row["decision"] == "allowed"
            and row["status"] == "success"
            and row["error_code"] is None
            and marker not in scan_text(row)
            and isinstance(title_summary, dict)
            and set(title_summary) <= {"type", "length", "sha256"}
            and title_summary.get("length") == len(marker)
            and bool(title_summary.get("sha256"))
        )
        rfi_row = await _db_latest(
            engine,
            "SELECT id, title FROM tasks WHERE project_id = CAST(:pid AS uuid) AND title = :title LIMIT 1",
            {"pid": project_id, "title": marker},
        )
        ok = ok and rfi_row is not None
        _check(checks, "db_create_rfi_journal_no_pii", "passed" if ok else "failed", "success row, title only as length/sha256; RFI persisted in test DB" if ok else f"row={row}")
    except Exception as err:  # noqa: BLE001
        _check(checks, "db_create_rfi_journal_no_pii", "failed", f"{type(err).__name__}: {err}")

    # 9) немедленный отзыв read-only токена (только своя строка тестового токена)
    if readonly_token and (cfg.get("readonly_jti") or jwt_claims(readonly_token).get("jti")):
        try:
            jti = cfg.get("readonly_jti") or jwt_claims(readonly_token).get("jti")
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE mcp_agent_tokens SET revoked_at = now() WHERE jti = CAST(:jti AS uuid) AND revoked_at IS NULL"),
                    {"jti": jti},
                )
            revoked_resp = None
            if service_token:
                async with httpx.AsyncClient(base_url=backend_url, timeout=15) as client:
                    revoked_resp = await client.get(
                        f"/api/agent-gateway/rfis/overdue?project_id={project_id}",
                        headers={"Authorization": f"Bearer {service_token}", "X-Agent-Token": readonly_token},
                    )
            is_error = True
            try:
                async with _mcp_session(mcp_url, readonly_token) as session:
                    res = await asyncio.wait_for(
                        session.call_tool("read_rfi_remarks", {"project_id": project_id}), 30
                    )
                    is_error = bool(res.isError)
            except Exception as err:  # noqa: BLE001 - отказ на уровне сессии тоже deny
                is_error = "401" in str(err) or "Unauthorized" in str(err) or type(err).__name__ == "ExceptionGroup"
            row = await _db_latest(
                engine,
                "SELECT * FROM tool_call_logs WHERE tool = 'read_rfi_remarks' AND subject_id = CAST(:sub AS uuid) "
                "AND status = 'denied' AND error_code = 'backend_401' ORDER BY created_at DESC LIMIT 1",
                {"sub": readonly_sub},
            )
            ok = (
                (revoked_resp is None or revoked_resp.status_code == 401)
                and is_error
                and row is not None
                and row["decision"] == "denied"
                and marker not in scan_text(row)
            )
            _check(checks, "db_revocation_immediate", "passed" if ok else "failed", f"backend_401={revoked_resp.status_code if revoked_resp is not None else 'n/a'} mcp_error={is_error} row={'yes' if row else 'no'}")
        except Exception as err:  # noqa: BLE001
            _check(checks, "db_revocation_immediate", "failed", f"{type(err).__name__}: {err}")
    else:
        _check(checks, "db_revocation_immediate", "skipped", "readonly token/jti unavailable")

    # 10) LLMCallLog: живая запись denied (red + внешний qwen) без сырых текстов
    try:
        detail = await _llm_call_log_check(engine, project_id, marker)
        _check(checks, "db_llm_call_log_denied_no_pii", "passed", detail)
    except Exception as err:  # noqa: BLE001
        _check(checks, "db_llm_call_log_denied_no_pii", "failed", f"{type(err).__name__}: {err}")


async def _llm_call_log_check(engine, project_id: str, marker: str) -> str:
    from sqlalchemy import text

    from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
    from backend.src.bootstrap import persist_llm_call_log
    from backend.src.domain.entities.llm_settings import LLMSettings
    from backend.src.domain.entities.project import Project
    from backend.src.domain.services.llm_data_security_policy import LLMPolicyDeniedError
    from backend.src.domain.value_objects.enums import (
        DataSecurityLevel,
        LLMProvider,
        LLMProviderPlacement,
    )

    correlation_id = f"gb12-smoke-{uuid4().hex}"

    async def load_settings():
        return LLMSettings(
            provider=LLMProvider.QWEN,
            model_name="gb12-smoke-model",
            base_url="https://qwen.invalid/v1",
            placement=LLMProviderPlacement.EXTERNAL,
            is_active=True,
        )

    async def load_project(pid):
        return Project(
            id=pid,
            name="GB12 smoke",
            code="GB12-SMOKE",
            data_security_level=DataSecurityLevel.RED,
        )

    async def forbidden_key():
        raise AssertionError("key loader must not be called for denied policy")

    def forbidden_factory(*_args, **_kwargs):
        raise AssertionError("adapter factory must not be called for denied policy")

    runtime = RuntimeLLMAdapter(
        load_settings,
        forbidden_key,
        load_project,
        adapter_factory=forbidden_factory,
        call_log_recorder=persist_llm_call_log,
    )
    try:
        await runtime.generate(
            marker,
            f"{marker}-system",
            project_id=UUID(project_id),
            purpose="gb12_live_smoke",
            correlation_id=correlation_id,
        )
    except LLMPolicyDeniedError as err:
        if err.code != "red_external_forbidden":
            raise AssertionError(f"unexpected policy code: {err.code}") from None
    else:
        raise AssertionError("red project with external qwen must be denied")

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM llm_call_logs WHERE correlation_id = :corr"),
            {"corr": correlation_id},
        ).first()
    if row is None:
        raise AssertionError("LLMCallLog row was not written")
    data = row_dict(row)
    if not (
        data["status"] == "denied"
        and data["reason_code"] == "red_external_forbidden"
        and data["classification"] == "red"
        and data["cost_est"] is None
        and data["cost_status"] == "unknown"
        and data["input_tokens"] is None
        and data["output_tokens"] is None
        and data["total_tokens"] is None
        and data["policy"] == "llm_data_security"
        and marker not in scan_text(data)
    ):
        raise AssertionError(f"unexpected LLMCallLog row: {data}")

    with engine.connect() as conn:
        cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'llm_call_logs'"
                )
            ).all()
        }
    missing = REQUIRED_LLM_COLUMNS - cols
    forbidden = FORBIDDEN_LLM_COLUMNS & cols
    if missing or forbidden:
        raise AssertionError(f"llm_call_logs schema guard: missing={sorted(missing)} forbidden={sorted(forbidden)}")
    return "denied/red_external_forbidden row committed; no raw prompt/system/key columns"


async def run_smoke(args) -> int:
    cfg = resolve_config(args)
    json_out = getattr(args, "json_out", None)
    # Fail-closed (G-B12, MINOR): run выполняет записи в стенд (create_rfi,
    # HTTP-вызовы backend) и читает журнал в БД, поэтому без test_*-DSN
    # отказываем ДО любых действий. Раньше отсутствие/не-test DSN молча
    # пропускало DB-проверки и всё равно шло писать в стенд.
    dsn = cfg.get("database_url")
    if not dsn:
        return blocked_result(
            "refused: database_url (test_* DSN) is required for run; "
            "no actions performed",
            json_out=json_out,
        )
    try:
        url = parse_dsn(dsn)
    except Exception as err:  # noqa: BLE001
        return blocked_result(
            f"refused: invalid database_url ({type(err).__name__}); "
            "no actions performed",
            json_out=json_out,
        )
    if not is_test_db(url):
        return blocked_result(
            "refused: database_url database name must start with 'test_' "
            "(dev DB never touched); no actions performed",
            json_out=json_out,
        )
    missing = [k for k in ("mcp_url", "backend_url", "agent_token", "project_id", "goal_id") if not cfg.get(k)]
    if missing:
        return blocked_result(
            "missing configuration: " + ", ".join(missing)
            + " (use --prepared-file or GIP_SMOKE_* env; see module docstring)",
            json_out=json_out,
        )
    apply_db_env(url)
    engine = make_engine(dsn)

    marker = args.marker or f"GB12-SMOKE-PII-{uuid4().hex[:12]}"
    checks: list[dict[str, Any]] = []
    await _run_mcp_checks(cfg, engine, marker, checks, getattr(args, "gateway_log", None))

    if any(c["status"] == "failed" for c in checks):
        overall = "failed"
    elif any(
        c["status"] == "skipped" and c["id"] != "gateway_stdout_no_pii"
        for c in checks
    ):
        # Скан stdout — необязательная внешняя проверка (в CI лог снимается
        # после запуска smoke через `docker compose logs gateway`).
        overall = "partial"
    else:
        overall = "passed"
    result = {
        "status": overall,
        "date": now_iso(),
        "commit": git_commit(),
        "mcp_url": cfg["mcp_url"],
        "backend_url": cfg["backend_url"],
        "project_id": cfg["project_id"],
        "pii_marker": marker,
        "checks": checks,
        "note": (
            "DB checks were skipped (no test_* DSN or invalid DSN)"
            if engine is None
            else "all DB writes stayed inside the test_* database"
        ),
    }
    emit_result(result, json_out)
    if overall == "passed":
        return 0
    if overall == "failed":
        return 1
    return 3
