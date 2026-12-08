"""The access tokens the API signs after a password sign-in.

HS256 with a secret only the API knows. The web keeps the token in its encrypted session cookie
and sends it back on every call; it never needs the secret. The claims have the same shape as
dev tokens, so one `JwtValidator` checks both kinds, each with its own issuer and audience: a
dev token is refused here even if it was signed with the same secret.

`iat` lets the guard refuse a token issued before the user's last password change (step 6).
The secret is read only by its variable's name and never logged.
"""

from collections.abc import Mapping

import jwt

from reports_app.auth.jwt import JwtValidator
from reports_app.domain.entities import User

TOKEN_SECRET_ENV = "AUTH_TOKEN_SECRET"
API_ISSUER = "reports-api-issuer"
API_AUDIENCE = "reports-api-audience"
TOKEN_LIFETIME_SECONDS = 8 * 3600  # the same as the web session
MIN_SECRET_LENGTH = 32


def api_validator(env: Mapping[str, str]) -> JwtValidator:
    secret = read_secret(env, TOKEN_SECRET_ENV)
    return JwtValidator(
        key_resolver=lambda token: secret,
        issuer=API_ISSUER,
        audience=API_AUDIENCE,
        algorithm="HS256",
    )


def issue_token(secret: str, user: User, now: int) -> str:
    claims = {
        "iss": API_ISSUER,
        "aud": API_AUDIENCE,
        "iat": now,
        "exp": now + TOKEN_LIFETIME_SECONDS,
        "oid": str(user.id),
        "name": user.email,
        "preferred_username": user.email,
        "scp": "access_as_user",
        "roles": [user.role],
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def read_secret(env: Mapping[str, str], name: str) -> str:
    """The secret in `name`. The errors name the variable, never the value."""
    secret = env.get(name) or ""
    if not secret:
        raise ValueError(f"{name} is not set")
    if len(secret) < MIN_SECRET_LENGTH:
        raise ValueError(f"{name} must be at least {MIN_SECRET_LENGTH} characters")
    return secret
