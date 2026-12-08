"""JwtValidator: one issuer, one audience, one algorithm. Tokens are signed with a throwaway key
made in memory."""

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from reports_app.auth.jwt import JwtValidator
from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import AppError

ISSUER = "https://login.example.test/tenant-id/v2.0"
AUDIENCE = "client-id"
OID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture(scope="module")
def private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def other_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def validator(private_key: rsa.RSAPrivateKey) -> JwtValidator:
    public_key = private_key.public_key()
    return JwtValidator(
        key_resolver=lambda token: public_key,
        issuer=ISSUER,
        audience=AUDIENCE,
        algorithm="RS256",
    )


def make_token(key: Any, *, algorithm: str = "RS256", **overrides: Any) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + 3600,
        "oid": OID,
        "name": "Test Consultant",
        "preferred_username": "consultant@example.test",
        "scp": "access_as_user",
        "roles": ["Consultant"],
    }
    claims.update(overrides)
    # A claim set to None is removed, so a test can leave a claim out.
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm)


def assert_rejected(validator: JwtValidator, token: str, *, status: int, code: str) -> None:
    with pytest.raises(AppError) as excinfo:
        validator.validate(token)
    assert excinfo.value.status_code == status
    assert excinfo.value.code == code


def test_valid_token_gives_current_user(validator: JwtValidator, private_key: Any) -> None:
    issued = int(time.time())
    user = validator.validate(make_token(private_key, iat=issued))
    assert user == CurrentUser(
        oid=OID,
        email="consultant@example.test",
        display_name="Test Consultant",
        roles=frozenset({Role.CONSULTANT}),
        issued_at=issued,
    )


def test_both_roles_are_kept(validator: JwtValidator, private_key: Any) -> None:
    user = validator.validate(make_token(private_key, roles=["Consultant", "Manager"]))
    assert user.roles == frozenset({Role.CONSULTANT, Role.MANAGER})


def test_unknown_roles_are_ignored(validator: JwtValidator, private_key: Any) -> None:
    user = validator.validate(make_token(private_key, roles=["Manager", "Janitor"]))
    assert user.roles == frozenset({Role.MANAGER})


@pytest.mark.parametrize("roles", [None, [], ["Janitor"]])
def test_no_known_role_is_forbidden(validator: JwtValidator, private_key: Any, roles: Any) -> None:
    token = make_token(private_key, roles=roles)
    assert_rejected(validator, token, status=403, code="FORBIDDEN")


def test_expired_token_is_unauthenticated(validator: JwtValidator, private_key: Any) -> None:
    token = make_token(private_key, exp=int(time.time()) - 120)
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_small_clock_skew_is_accepted(validator: JwtValidator, private_key: Any) -> None:
    validator.validate(make_token(private_key, exp=int(time.time()) - 30))


def test_wrong_audience_is_unauthenticated(validator: JwtValidator, private_key: Any) -> None:
    token = make_token(private_key, aud="another-client")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_wrong_issuer_is_unauthenticated(validator: JwtValidator, private_key: Any) -> None:
    token = make_token(private_key, iss="https://login.example.test/other-tenant/v2.0")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_token_without_scope_is_unauthenticated(validator: JwtValidator, private_key: Any) -> None:
    # An ID token has no `scp` claim, so it must not be accepted as an access token.
    token = make_token(private_key, scp=None)
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_token_with_another_scope_is_unauthenticated(
    validator: JwtValidator, private_key: Any
) -> None:
    token = make_token(private_key, scp="User.Read")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_scope_may_be_one_of_several(validator: JwtValidator, private_key: Any) -> None:
    validator.validate(make_token(private_key, scp="User.Read access_as_user"))


def test_token_signed_with_another_key_is_unauthenticated(
    validator: JwtValidator, other_key: Any
) -> None:
    assert_rejected(validator, make_token(other_key), status=401, code="UNAUTHENTICATED")


def test_alg_none_is_unauthenticated(validator: JwtValidator) -> None:
    token = make_token(None, algorithm="none")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_hs256_is_unauthenticated(validator: JwtValidator) -> None:
    token = make_token("a-shared-secret-of-at-least-32-bytes!", algorithm="HS256")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")


def test_another_algorithm_is_rejected_before_any_key_is_looked_up(private_key: Any) -> None:
    # A key lookup may be expensive, so a token that can't pass anyway must not trigger one.
    lookups: list[str] = []

    def resolver(token: str) -> Any:
        lookups.append(token)
        return private_key.public_key()

    validator = JwtValidator(
        key_resolver=resolver, issuer=ISSUER, audience=AUDIENCE, algorithm="RS256"
    )
    token = make_token("a-shared-secret-of-at-least-32-bytes!", algorithm="HS256")
    assert_rejected(validator, token, status=401, code="UNAUTHENTICATED")
    assert lookups == []


def test_garbage_is_unauthenticated(validator: JwtValidator) -> None:
    assert_rejected(validator, "not-a-jwt", status=401, code="UNAUTHENTICATED")


def test_key_lookup_failure_is_unauthenticated(private_key: Any) -> None:
    def unknown_kid(token: str) -> Any:
        raise jwt.PyJWKClientError("unknown kid")

    validator = JwtValidator(
        key_resolver=unknown_kid, issuer=ISSUER, audience=AUDIENCE, algorithm="RS256"
    )
    assert_rejected(validator, make_token(private_key), status=401, code="UNAUTHENTICATED")
