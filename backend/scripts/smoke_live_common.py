"""G-B12 live smoke: общие константы и утилиты (без побочных эффектов)."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

EXPECTED_TOOLS = {"read_rfi_remarks", "create_rfi", "send_notification"}
UNKNOWN_TOOL = "drop_everything_gb12"
FORBIDDEN_LLM_COLUMNS = {
    "prompt",
    "system_prompt",
    "response",
    "content",
    "messages",
    "api_key",
    "raw_prompt",
    "raw_response",
}
REQUIRED_LLM_COLUMNS = {
    "correlation_id",
    "purpose",
    "provider",
    "model",
    "classification",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cost_est",
    "cost_status",
    "latency_ms",
    "status",
    "policy",
    "reason_code",
    "error_code",
}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(_REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def emit_result(result: dict[str, Any], json_out: str | None) -> None:
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if json_out:
        Path(json_out).write_text(text + "\n", encoding="utf-8")
    print(text)


def blocked_result(reason: str, *, json_out: str | None = None) -> int:
    emit_result(
        {
            "status": "blocked",
            "date": now_iso(),
            "commit": git_commit(),
            "reason": reason,
            "checks": [],
        },
        json_out,
    )
    return 2


def jwt_claims(token: str) -> dict[str, Any]:
    try:
        segment = token.split(".")[1]
        padded = segment + "=" * (-len(segment) % 4)
        return json.loads(base64.urlsafe_b64decode(padded))
    except Exception:  # noqa: BLE001
        return {}


def parse_dsn(dsn: str):
    from sqlalchemy.engine import make_url

    return make_url(dsn)


def is_test_db(url) -> bool:
    return bool(url.database) and url.database.startswith("test_")


def apply_db_env(url) -> None:
    """Прокинуть DB_* из DSN в окружение процесса (backend settings)."""
    os.environ["DB_HOST"] = str(url.host or "localhost")
    os.environ["DB_PORT"] = str(url.port or 5432)
    os.environ["DB_NAME"] = str(url.database or "")
    os.environ["DB_USER"] = str(url.username or "")
    os.environ["DB_PASSWORD"] = str(url.password or "")


def make_engine(dsn: str):
    from sqlalchemy import create_engine

    return create_engine(dsn, pool_pre_ping=True)


def row_dict(row) -> dict[str, Any]:
    return {key: value for key, value in dict(row._mapping).items()}


def scan_text(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, default=str)
