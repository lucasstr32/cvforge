"""The access tokens the API signs after a password sign-in."""

import secrets
import time

import jwt
import pytest

from reports_app.auth.dev import dev_validator
from reports_app.auth.dev import mint_token as mint_dev_token
from reports_app.auth.models import Role
from reports_app.auth.tokens import (
    TOKEN_LIFETIME_SECONDS,
    TOKEN_SECRET_ENV,
    api_validator,
    issue_token,
)
from reports_app.domain.entities import User
from reports_app.errors import AppError

USER = User(email="ana@example.test", role="Manager", status="active")


@pytest.fixture
def env() -> dict[str, str]:
    return {TOKEN_SECRET_ENV: secrets.token_hex(32)}


def test_an_issued_token_gives_the_user(env: dict[str, str]) -> None:
    now = int(time.time())
    user = api_validator(env).validate(issue_token(env[TOKEN_SECRET_ENV], USER, now))

    assert user.oid == str(USER.id)
    assert user.email == "ana@example.test"
    assert user.roles == frozenset({Role.MANAGER})


def test_a_token_records_when_it_was_issued_and_lasts_eight_hours(env: dict[str, str]) -> None:
    now = int(time.time())
    claims = jwt.decode(
        issue_token(env[TOKEN_SECRET_ENV], USER, now), options={"verify_signature": False}
    )
    assert claims["iat"] == now
    assert claims["exp"] - now == TOKEN_LIFETIME_SECONDS == 8 * 3600


def test_an_expired_token_is_refused(env: dict[str, str]) -> None:
    issued = int(time.time()) - TOKEN_LIFETIME_SECONDS - 120  # past the 60 s leeway
    with pytest.raises(AppError) as excinfo:
        api_validator(env).validate(issue_token(env[TOKEN_SECRET_ENV], USER, issued))
    assert excinfo.value.status_code == 401


def test_a_token_from_another_secret_is_refused(env: dict[str, str]) -> None:
    token = issue_token(secrets.token_hex(32), USER, int(time.time()))
    with pytest.raises(AppError) as excinfo:
        api_validator(env).validate(token)
    assert excinfo.value.status_code == 401


def test_a_dev_token_is_refused_even_with_the_same_secret(env: dict[str, str]) -> None:
    # Same algorithm and key, but another issuer and audience.
    token = mint_dev_token(env[TOKEN_SECRET_ENV], Role.MANAGER)
    with pytest.raises(AppError) as excinfo:
        api_validator(env).validate(token)
    assert excinfo.value.status_code == 401


def test_an_api_token_is_refused_in_dev_mode(env: dict[str, str]) -> None:
    token = issue_token(env[TOKEN_SECRET_ENV], USER, int(time.time()))
    with pytest.raises(AppError):
        dev_validator({"AUTH_DEV_SECRET": env[TOKEN_SECRET_ENV]}).validate(token)


def test_a_missing_secret_is_refused() -> None:
    with pytest.raises(ValueError, match=TOKEN_SECRET_ENV):
        api_validator({})


def test_a_short_secret_is_refused_without_echoing_it() -> None:
    with pytest.raises(ValueError, match="at least 32") as excinfo:
        api_validator({TOKEN_SECRET_ENV: "short-secret"})
    assert "short-secret" not in str(excinfo.value)
