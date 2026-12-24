"""G-B12 · воспроизводимый живой smoke MCP/LLMCallLog (без destructive wipe).

Два режима:

* ``prepare`` — засевает ОДНУ ТЕСТОВУЮ БД (имя обязано начинаться с ``test_``)
  минимальным набором (организация, ГИП, проект A, проект B другой
  организации, членство) и выпускает через штатный ``manage_mcp_access``
  agent-токен (все scope, проект A), read-only agent-токен (``rfi:read``) и
  service-токен; пишет их в закрытый ``--prepared-file`` (в stdout секреты не
  печатаются). Dev-БД и ``.env`` не трогаются.
* ``run`` — проверяет живой стенд по ``--mcp-url`` / ``--backend-url`` (или
  ``--prepared-file``/env ``GIP_SMOKE_*``): 401 без токена, 3 Tool, отказ по
  scope и чужому проекту, неизвестный Tool → durable ``tool_call_logs``,
  запись create_rfi без ПД в журнале, немедленный отзыв, прямой HTTP
  backend (401/403/404), запись ``LLMCallLog`` (denied red-external) без
  сырых текстов. Fail-closed: без ``database_url`` с именем БД ``test_*``
  (или с невалидным DSN) ``run`` печатает ``blocked`` и exit 2 ДО любых
  действий — ни MCP-вызовов, ни HTTP-запросов к стенду. Без
  стенда/конфигурации — тоже ``blocked`` и exit 2.

Коды выхода: 0 passed, 1 failed, 2 blocked, 3 partial (часть проверок
пропущена: например, не передан внешний --gateway-log или readonly-токен).

Подробности проверок — ``smoke_mcp_live_checks.py``, общие утилиты —
``smoke_live_common.py``.

Примеры:
    python backend/scripts/smoke_mcp_live.py prepare --dsn postgresql+psycopg2://gip:gip@127.0.0.1:15555/test_gip_smoke --token-secret <hex> --prepared-file smoke.json --mcp-url http://127.0.0.1:18080/mcp --backend-url http://127.0.0.1:18000
    python backend/scripts/smoke_mcp_live.py run --prepared-file smoke.json --gateway-log gateway.log --json-out smoke-result.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.scripts.smoke_live_common import (  # noqa: E402
    apply_db_env,
    blocked_result,
    emit_result,
    git_commit,
    is_test_db,
    jwt_claims,
    make_engine,
    now_iso,
    parse_dsn,
)


def _seed_test_db(dsn: str, ids: dict[str, UUID], suffix: str) -> None:
    from sqlalchemy import text

    engine = make_engine(dsn)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO organizations (id, name) VALUES (:id, :name)"),
            [
                {"id": ids["org_a"], "name": f"GB12 smoke org A {suffix}"},
                {"id": ids["org_b"], "name": f"GB12 smoke org B {suffix}"},
            ],
        )
        conn.execute(
            text(
                "INSERT INTO users (id, name, role, organization_id, is_active, is_admin) "
                "VALUES (:id, :name, 'GIP', :org, true, false)"
            ),
            {"id": ids["owner"], "name": f"GB12 smoke GIP {suffix}", "org": ids["org_a"]},
        )
        conn.execute(
            text(
                "INSERT INTO projects (id, name, code, owner_user_id, organization_id, stage, data_security_level) "
                "VALUES (:id, :name, :code, :owner, :org, 'PD', 'red')"
            ),
            {
                "id": ids["project_a"],
                "name": f"GB12 smoke A {suffix}",
                "code": f"GB12-{suffix}-A",
                "owner": ids["owner"],
                "org": ids["org_a"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO projects (id, name, code, organization_id, stage) "
                "VALUES (:id, :name, :code, :org, 'PD')"
            ),
            {
                "id": ids["project_b"],
                "name": f"GB12 smoke B {suffix}",
                "code": f"GB12-{suffix}-B",
                "org": ids["org_b"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO project_members (id, project_id, user_id, role_in_project) "
                "VALUES (:id, :project, :user, 'gip')"
            ),
            {"id": ids["member"], "project": ids["project_a"], "user": ids["owner"]},
        )
        # Причина RFI обязательна (XOR decision/goal): даём цель в проекте A.
        conn.execute(
            text(
                "INSERT INTO goals (id, project_id, formulation, state, verification_status, created_by) "
                "VALUES (:id, :project, :formulation, 'plan', 'requires_check', :owner)"
            ),
            {
                "id": ids["goal"],
                "project": ids["project_a"],
                "formulation": "GB12 smoke goal",
                "owner": ids["owner"],
            },
        )


async def _issue_tokens(ids: dict[str, UUID], secret: str, suffix: str):
    from backend.scripts import manage_mcp_access as mca
    from backend.src.config import get_settings

    settings = get_settings()
    async with mca.AsyncSessionLocal() as session:
        async with session.begin():
            main = await mca._issue_subject_in_session(
                session,
                SimpleNamespace(
                    name=f"gb12-smoke-main-{suffix}",
                    project_id=ids["project_a"],
                    owner_user_id=ids["owner"],
                    profile="agent_rfi",
                    scopes="rfi:read,rfi:write,agentlog:read,agentlog:write",
                    ttl_days=1,
                ),
                secret=secret,
                settings=settings,
            )
            readonly = await mca._issue_subject_in_session(
                session,
                SimpleNamespace(
                    name=f"gb12-smoke-readonly-{suffix}",
                    project_id=ids["project_a"],
                    owner_user_id=ids["owner"],
                    profile="agent_rfi",
                    scopes="rfi:read",
                    ttl_days=1,
                ),
                secret=secret,
                settings=settings,
            )
            service = await mca._issue_service_token_in_session(
                session,
                SimpleNamespace(
                    subject="gip-mcp-gateway",
                    scopes="gateway:proxy,audit:write",
                    ttl_days=1,
                ),
                secret=secret,
                settings=settings,
            )
    return main, readonly, service


def cmd_prepare(args) -> int:
    try:
        url = parse_dsn(args.dsn)
    except Exception as err:  # noqa: BLE001
        return blocked_result(f"invalid --dsn: {type(err).__name__}")
    if not is_test_db(url):
        return blocked_result(
            "refused: --dsn database name must start with 'test_' (dev DB never touched)"
        )
    if not args.token_secret or len(args.token_secret) < 16:
        return blocked_result("refused: --token-secret must be at least 16 chars")
    apply_db_env(url)
    os.environ["GATEWAY_TOKEN_SECRET"] = args.token_secret
    suffix = uuid4().hex[:10]
    ids = {
        "org_a": uuid4(),
        "org_b": uuid4(),
        "owner": uuid4(),
        "project_a": uuid4(),
        "project_b": uuid4(),
        "member": uuid4(),
        "goal": uuid4(),
    }
    try:
        _seed_test_db(args.dsn, ids, suffix)
        main, readonly, service = asyncio.run(_issue_tokens(ids, args.token_secret, suffix))
    except Exception as err:  # noqa: BLE001
        return blocked_result(f"prepare failed: {type(err).__name__}: {err}")

    prepared = {
        "mcp_url": args.mcp_url,
        "backend_url": args.backend_url,
        "database_url": args.dsn,
        "agent_token": main,
        "readonly_token": readonly,
        "readonly_jti": jwt_claims(readonly).get("jti"),
        "readonly_subject_id": jwt_claims(readonly).get("sub"),
        "main_subject_id": jwt_claims(main).get("sub"),
        "service_token": service,
        "project_id": str(ids["project_a"]),
        "foreign_project_id": str(ids["project_b"]),
        "goal_id": str(ids["goal"]),
    }
    path = Path(args.prepared_file)
    path.write_text(json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    emit_result(
        {
            "status": "prepared",
            "date": now_iso(),
            "commit": git_commit(),
            "prepared_file": str(path),
            "project_id": prepared["project_id"],
            "foreign_project_id": prepared["foreign_project_id"],
            "database": url.database,
            "note": "tokens are stored only in prepared_file (not printed)",
        },
        None,
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="G-B12 live MCP/LLMCallLog smoke (test_* DB only)")
    sub = parser.add_subparsers(dest="command", required=True)

    prep = sub.add_parser("prepare", help="засеять test_*-БД и выпустить токены стенда")
    prep.add_argument("--dsn", required=True, help="postgresql+psycopg2://.../test_*")
    prep.add_argument("--token-secret", required=True, help="GATEWAY_TOKEN_SECRET стенда")
    prep.add_argument("--prepared-file", required=True)
    prep.add_argument("--mcp-url", default="http://127.0.0.1:8080/mcp")
    prep.add_argument("--backend-url", default="http://127.0.0.1:8000")

    run = sub.add_parser("run", help="выполнить живой smoke по заданному стенду")
    run.add_argument("--prepared-file")
    run.add_argument("--mcp-url")
    run.add_argument("--backend-url")
    run.add_argument("--dsn", dest="database_url")
    run.add_argument("--agent-token")
    run.add_argument("--readonly-token")
    run.add_argument("--service-token")
    run.add_argument("--project-id")
    run.add_argument("--foreign-project-id")
    run.add_argument("--marker")
    run.add_argument("--gateway-log")
    run.add_argument("--json-out")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "prepare":
        return cmd_prepare(args)
    from backend.scripts.smoke_mcp_live_checks import run_smoke

    return asyncio.run(run_smoke(args))


if __name__ == "__main__":
    sys.exit(main())
