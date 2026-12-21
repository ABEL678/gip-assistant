"""Unit-тесты подписанных MCP-токенов (G-B03): jti/audience/issuer/срок/типы."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.security.gateway_token import (
    InvalidGatewayTokenError,
    issue_agent_token,
    issue_service_token,
    verify_agent_token,
    verify_service_token,
)

SECRET = "unit-test-secret"
ISSUER = "gip-assistant"


def _agent_token(**overrides):
    params = {
        "subject_id": uuid4(),
        "project_id": uuid4(),
        "organization_id": uuid4(),
        "owner_user_id": uuid4(),
        "profile": "agent_rfi",
        "scopes": ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"],
        "ttl_seconds": 600,
        "issuer": ISSUER,
        "audience": "gip-mcp-gateway",
    }
    params.update(overrides)
    jti = params.pop("jti", None) or uuid4()
    token = issue_agent_token(SECRET, jti=jti, **params)
    return token, jti, params


def test_agent_token_roundtrip_claims():
    token, jti, params = _agent_token()
    claims = verify_agent_token(
        token,
        SECRET,
        audience="gip-mcp-gateway",
        issuer=ISSUER,
    )
    assert claims.jti == jti
    assert claims.token_use == "agent"
    assert claims.sub == str(params["subject_id"])
    assert claims.project_id == params["project_id"]
    assert claims.organization_id == params["organization_id"]
    assert claims.owner_user_id == params["owner_user_id"]
    assert claims.profile == "agent_rfi"
    assert claims.scopes == frozenset(params["scopes"])
    assert claims.audience == "gip-mcp-gateway"
    assert claims.issuer == ISSUER


def test_service_token_roundtrip_has_jti_and_audience():
    jti = uuid4()
    token = issue_service_token(
        SECRET, jti=jti, scopes=["gateway:proxy", "audit:write"], ttl_seconds=600
    )
    claims = verify_service_token(token, SECRET)
    assert claims.jti == jti
    assert claims.token_use == "service"
    assert claims.sub == "gip-mcp-gateway"
    assert claims.scopes == frozenset({"gateway:proxy", "audit:write"})
    assert claims.audience == "gip-backend"
    assert claims.project_id is None


def test_expired_agent_token_rejected():
    now = datetime.now(UTC) - timedelta(hours=2)
    token, _, _ = _agent_token(ttl_seconds=60, now=now)
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token(token, SECRET)


def test_wrong_audience_rejected():
    token, _, _ = _agent_token(audience="other")
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token(token, SECRET)


def test_wrong_issuer_rejected():
    token, _, _ = _agent_token(issuer="other-issuer")
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token(token, SECRET)


def test_wrong_secret_rejected():
    token, _, _ = _agent_token()
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token(token, "another-secret")


def test_token_use_confusion_rejected():
    agent, _, _ = _agent_token()
    service = issue_service_token(SECRET)
    with pytest.raises(InvalidGatewayTokenError):
        verify_service_token(agent, SECRET)
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token(service, SECRET)


def test_missing_ttl_or_empty_secret_rejected():
    with pytest.raises(InvalidGatewayTokenError):
        issue_agent_token(
            SECRET,
            subject_id=uuid4(),
            project_id=uuid4(),
            organization_id=None,
            owner_user_id=uuid4(),
            profile="agent_rfi",
            scopes=["rfi:read"],
            ttl_seconds=0,
        )
    with pytest.raises(InvalidGatewayTokenError):
        issue_service_token("")
    with pytest.raises(InvalidGatewayTokenError):
        verify_agent_token("not-a-jwt", "")
