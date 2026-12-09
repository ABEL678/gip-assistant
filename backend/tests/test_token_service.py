"""Тесты JWT-сервиса токенов (каркас Auth, веха 6)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from jose import jwt

from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.ports.token_service_port import InvalidTokenError

SECRET = "test-secret"
ALG = "HS256"


@pytest.fixture
def token_service() -> JoseTokenService:
    return JoseTokenService(secret=SECRET, alg=ALG, expire_minutes=15)


def test_create_and_decode(token_service: JoseTokenService):
    """Токен выпускается и декодируется в тот же user_id."""
    user_id = uuid4()

    token = token_service.create_access_token(user_id)

    assert isinstance(token, str)
    assert token.count(".") == 2
    assert token_service.decode_access_token(token) == user_id


def test_payload_contains_sub_type_exp(token_service: JoseTokenService):
    """В payload: sub, type=access, exp."""
    user_id = uuid4()

    payload = jwt.decode(
        token_service.create_access_token(user_id),
        SECRET,
        algorithms=[ALG],
    )

    assert payload["sub"] == str(user_id)
    assert payload["type"] == "access"
    assert payload["exp"] > payload["iat"]


def test_expired_token_rejected():
    """Просроченный токен — InvalidTokenError."""
    user_id = uuid4()
    expired_service = JoseTokenService(
        secret=SECRET, alg=ALG, expire_minutes=-1
    )

    token = expired_service.create_access_token(user_id)

    with pytest.raises(InvalidTokenError):
        JoseTokenService(secret=SECRET, alg=ALG).decode_access_token(token)


def test_foreign_secret_rejected(token_service: JoseTokenService):
    """Подпись чужим секретом — InvalidTokenError."""
    foreign_service = JoseTokenService(
        secret="other-secret", alg=ALG, expire_minutes=15
    )

    token = foreign_service.create_access_token(uuid4())

    with pytest.raises(InvalidTokenError):
        token_service.decode_access_token(token)


def test_non_access_type_rejected(token_service: JoseTokenService):
    """Токен не типа access — InvalidTokenError."""
    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "iat": 1_800_000_000,
            "exp": 9_999_999_999,
            "type": "refresh",
        },
        SECRET,
        algorithm=ALG,
    )

    with pytest.raises(InvalidTokenError):
        token_service.decode_access_token(token)


def test_missing_exp_rejected(token_service: JoseTokenService):
    """Без exp — InvalidTokenError."""
    token = jwt.encode(
        {"sub": str(uuid4()), "type": "access"},
        SECRET,
        algorithm=ALG,
    )

    with pytest.raises(InvalidTokenError):
        token_service.decode_access_token(token)


def test_garbage_token_rejected(token_service: JoseTokenService):
    """Мусор вместо токена — InvalidTokenError."""
    with pytest.raises(InvalidTokenError):
        token_service.decode_access_token("not-a-jwt")


def test_create_and_decode_refresh(token_service: JoseTokenService):
    user_id = uuid4()
    claims = token_service.decode_refresh_token(
        token_service.create_refresh_token(user_id)
    )
    assert claims.user_id == user_id
    assert claims.jti is not None
    assert claims.expires_at > datetime.now(UTC)


def test_access_token_is_not_refresh(token_service: JoseTokenService):
    token = token_service.create_access_token(uuid4())
    with pytest.raises(InvalidTokenError):
        token_service.decode_refresh_token(token)


def test_refresh_token_is_not_access(token_service: JoseTokenService):
    token = token_service.create_refresh_token(uuid4())
    with pytest.raises(InvalidTokenError):
        token_service.decode_access_token(token)
