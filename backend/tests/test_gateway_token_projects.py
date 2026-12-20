"""Тесты клейма `projects` сервисного токена gateway→backend (R2, долг 4.3(а)).

Покрыто: выпуск/проверка клейма (каноничные UUID, без дублей, детерминированный
порядок), старый формат без клейма (проходит аутентификацию, но проектных прав
не даёт — fail-closed проверяет роут), отказ выпуска на не-UUID, отказ проверки
на битом клейме (не список / не UUID → 401), CLI `issue_gateway_token.py`
(`--projects` обязателен, негодный/пустой список → код 2).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from jose import jwt

from backend.scripts.issue_gateway_token import DEFAULT_SCOPES, main
from backend.src.adapters.security.gateway_token import (
    InvalidGatewayTokenError,
    issue_gateway_token,
    verify_gateway_token,
)

SECRET = "test-gateway-secret"
_ALG = "HS256"


def _claims(**overrides) -> dict:
    now = datetime.now(UTC)
    base = {
        "sub": "gip-mcp-gateway",
        "scope": ["rfi:read"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=1)).timestamp()),
    }
    base.update(overrides)
    return base


# ---------- выпуск и проверка ----------


def test_issue_and_verify_roundtrip_with_projects():
    """Клейм `projects`: каноничные строки UUID, дубли убраны, порядок sorted."""
    first, second = uuid4(), uuid4()
    token = issue_gateway_token(
        secret=SECRET,
        scopes=["rfi:read"],
        projects=[first, str(second), first],
    )

    claims = jwt.decode(token, SECRET, algorithms=[_ALG])
    assert claims["sub"] == "gip-mcp-gateway"
    assert claims["scope"] == ["rfi:read"]
    assert claims["projects"] == sorted([str(first), str(second)])
    assert {"iat", "exp"} <= set(claims)

    principal = verify_gateway_token(token, SECRET)
    assert principal.sub == "gip-mcp-gateway"
    assert principal.scopes == frozenset({"rfi:read"})
    assert principal.projects == frozenset({first, second})


def test_issue_without_projects_keeps_legacy_shape():
    """`projects=None` — клейма нет (старый формат); principal без проектов."""
    token = issue_gateway_token(secret=SECRET, scopes=["rfi:read"])

    claims = jwt.decode(token, SECRET, algorithms=[_ALG])
    assert "projects" not in claims
    assert verify_gateway_token(token, SECRET).projects == frozenset()


@pytest.mark.parametrize("bad", ["not-a-uuid", 123, None, ""])
def test_issue_rejects_invalid_project(bad):
    """Не-UUID в выпуске — доменная ошибка, токен не выпускается."""
    with pytest.raises(InvalidGatewayTokenError):
        issue_gateway_token(
            secret=SECRET, scopes=["rfi:read"], projects=[bad]
        )


@pytest.mark.parametrize(
    "bad_claim",
    [
        "00000000-0000-0000-0000-000000000000",  # строка вместо списка
        [123],
        ["not-a-uuid"],
        [None],
        {"project": "00000000-0000-0000-0000-000000000000"},
        True,
    ],
    ids=["str", "int", "not-uuid", "null-item", "dict", "bool"],
)
def test_malformed_projects_claim_is_invalid_token(bad_claim):
    """Битый клейм `projects` — недействительный токен (401), не «все проекты»."""
    token = jwt.encode(_claims(projects=bad_claim), SECRET, algorithm=_ALG)

    with pytest.raises(InvalidGatewayTokenError):
        verify_gateway_token(token, SECRET)


def test_empty_projects_claim_means_no_projects():
    """`projects: []` — валидный токен с пустым периметром (403 на роутах)."""
    token = jwt.encode(_claims(projects=[]), SECRET, algorithm=_ALG)

    assert verify_gateway_token(token, SECRET).projects == frozenset()


def test_expired_token_still_invalid():
    """Истёкший срок — по-прежнему недействителен."""
    now = datetime.now(UTC)
    token = jwt.encode(
        _claims(
            projects=[str(uuid4())],
            iat=int((now - timedelta(days=2)).timestamp()),
            exp=int((now - timedelta(days=1)).timestamp()),
        ),
        SECRET,
        algorithm=_ALG,
    )
    with pytest.raises(InvalidGatewayTokenError):
        verify_gateway_token(token, SECRET)


# ---------- CLI выпуска ----------


def test_cli_issues_token_with_projects(monkeypatch, capsys):
    """CLI: `--projects` попадает в клейм `projects` выпущенного токена."""
    project_id = uuid4()
    monkeypatch.setenv("GATEWAY_TOKEN_SECRET", SECRET)

    code = main(["--scopes", DEFAULT_SCOPES, "--projects", str(project_id)])

    assert code == 0
    token = capsys.readouterr().out.strip()
    principal = verify_gateway_token(token, SECRET)
    assert principal.projects == frozenset({project_id})
    assert principal.scopes == frozenset(DEFAULT_SCOPES.split(","))


def test_cli_requires_projects(monkeypatch):
    """Без `--projects` CLI отказывает (argparse, код 2) — токен не выпущен."""
    monkeypatch.setenv("GATEWAY_TOKEN_SECRET", SECRET)

    with pytest.raises(SystemExit) as exc_info:
        main(["--scopes", DEFAULT_SCOPES])

    assert exc_info.value.code == 2


@pytest.mark.parametrize("raw", ["bad-uuid", " , "])
def test_cli_rejects_bad_or_empty_projects(monkeypatch, capsys, raw):
    """Негодный/пустой список проектов — код 2, токен в stdout не печатается."""
    monkeypatch.setenv("GATEWAY_TOKEN_SECRET", SECRET)

    assert main(["--scopes", DEFAULT_SCOPES, "--projects", raw]) == 2
    assert capsys.readouterr().out.strip() == ""
