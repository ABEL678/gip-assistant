"""Fail-fast JWT_SECRET в prod (шаг 6.1)."""

import pytest

from backend.src.config.settings import validate_jwt_secret


@pytest.mark.parametrize(
    "secret",
    ["", "change_me", "CHANGE_ME_RANDOM_64_CHARS", "short"],
)
def test_prod_rejects_weak_secret(secret: str) -> None:
    with pytest.raises(RuntimeError):
        validate_jwt_secret("prod", secret)


def test_prod_accepts_strong_secret() -> None:
    validate_jwt_secret("prod", "x" * 32)


def test_dev_allows_weak_secret() -> None:
    validate_jwt_secret("dev", "change_me")
