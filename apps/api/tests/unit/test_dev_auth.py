"""Dev auth: HS256 tokens signed with a local secret, for local work and tests only."""

import secrets
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from reports_app.auth.dev import DEV_AUDIENCE, DEV_ISSUER, dev_validator, mint_token
from reports_app.auth.jwt import JwtValidator
from reports_app.auth.models import Role
from reports_app.errors import AppError
from reports_app.main import create_app_from_env

SECRET_VAR = "AUTH_DEV_SECRET"
# The app builds its engine from these. No connection is made until a route uses them.
DB_ENV = {
    "DATABASE_URL": "postgresql+psycopg://app@localhost/x_test",
    "DB_PASSWORD": "unused",
    "STORAGE_BACKEND": "azure",
    "AZURE_STORAGE_ACCOUNT_URL": "https://account.blob.core.windows.net",
    "AZURE_CLIENT_ID": "unused",
}


@pytest.fixture
def env() -> dict[str, str]:
    # A random secret per test, passed in a dict. The real environment is never read.
    return {**DB_ENV, "AUTH_MODE": "dev", "ENV": "local", SECRET_VAR: secrets.token_hex(32)}


def test_a_minted_token_validates_with_its_role(env: dict[str, str]) -> None:
    validator = dev_validator(env)
    for role in Role:
        user = validator.validate(mint_token(env[SECRET_VAR], role))
        assert user.roles == frozenset({role})


def test_a_token_from_another_secret_is_rejected(env: dict[str, str]) -> None:
    token = mint_token(secrets.token_hex(32), Role.MANAGER)
    with pytest.raises(AppError) as excinfo:
        dev_validator(env).validate(token)
    assert excinfo.value.status_code == 401


def test_a_dev_token_is_rejected_by_a_validator_for_another_algorithm(
    env: dict[str, str],
) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    rs256 = JwtValidator(
        key_resolver=lambda token: key, issuer=DEV_ISSUER, audience=DEV_AUDIENCE, algorithm="RS256"
    )
    with pytest.raises(AppError) as excinfo:
        rs256.validate(mint_token(env[SECRET_VAR], Role.MANAGER))
    assert excinfo.value.status_code == 401


def test_an_rs256_token_is_rejected_in_dev_mode(env: dict[str, str]) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    claims = {
        "iss": DEV_ISSUER,
        "aud": DEV_AUDIENCE,
        "exp": now + 3600,
        "oid": "oid",
        "scp": "access_as_user",
        "roles": ["Manager"],
    }
    token = jwt.encode(claims, key, algorithm="RS256")
    with pytest.raises(AppError) as excinfo:
        dev_validator(env).validate(token)
    assert excinfo.value.status_code == 401


def test_a_missing_secret_is_refused() -> None:
    with pytest.raises(ValueError, match=SECRET_VAR):
        dev_validator({"AUTH_MODE": "dev", "ENV": "local"})


def test_a_short_secret_is_refused_without_echoing_it() -> None:
    with pytest.raises(ValueError, match="at least 32") as excinfo:
        dev_validator({SECRET_VAR: "short-secret"})
    assert "short-secret" not in str(excinfo.value)


def test_app_from_env_in_dev_mode_serves_me(env: dict[str, str]) -> None:
    client = TestClient(create_app_from_env(env))
    headers = {"Authorization": f"Bearer {mint_token(env[SECRET_VAR], Role.CONSULTANT)}"}
    response = client.get("/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["roles"] == ["Consultant"]


def test_app_from_env_refuses_dev_mode_in_production(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="AUTH_MODE=dev"):
        create_app_from_env({**env, "ENV": "production"})


# Password mode: the secrets are random per run, the addresses made up.
PASSWORD_MODE_ENV = {
    **DB_ENV,
    "ENV": "production",
    "AUTH_TOKEN_SECRET": secrets.token_hex(32),
    "AUTH_BOOTSTRAP_CODE": secrets.token_hex(32),
    "EMAIL_MODE": "smtp",
    "EMAIL_FROM": "reports@example.test",
    "APP_BASE_URL": "https://reports.example.test",
    "SMTP_HOST": "smtp.example.test",
    "SMTP_USERNAME": "sender",
    "SMTP_PASSWORD": "unused",
}


def test_app_from_env_turns_docs_off_in_production() -> None:
    assert TestClient(create_app_from_env(PASSWORD_MODE_ENV)).get("/docs").status_code == 404


@pytest.mark.parametrize("missing", ["AUTH_BOOTSTRAP_CODE", "EMAIL_MODE", "SMTP_PASSWORD"])
def test_app_from_env_in_password_mode_needs_its_secrets_and_email_settings(missing: str) -> None:
    env = {k: v for k, v in PASSWORD_MODE_ENV.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        create_app_from_env(env)


def test_password_mode_offers_the_sign_in_routes_and_dev_mode_does_not(
    env: dict[str, str],
) -> None:
    assert TestClient(create_app_from_env(PASSWORD_MODE_ENV)).get("/auth/setup").status_code != 404
    assert TestClient(create_app_from_env(env)).get("/auth/setup").status_code == 404


def test_app_from_env_in_password_mode_needs_the_token_secret() -> None:
    with pytest.raises(ValueError, match="AUTH_TOKEN_SECRET"):
        create_app_from_env({**DB_ENV, "ENV": "production"})
