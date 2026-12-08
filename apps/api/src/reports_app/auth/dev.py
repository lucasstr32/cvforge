"""Dev auth mode: tokens signed with a local secret, for local work and tests only.

Startup refuses this mode unless ENV is `local` or `test` (see AuthSettings). The secret is
created by the developer in their env file; this module reads it only by the variable's name and
never logs it. The claims checks are the same as for the API's own tokens.

Run `python -m reports_app.auth.dev --role Manager` yourself to get a token for curl. It prints
the token, so the agent does not run it.
"""

import argparse
import os
import time
from collections.abc import Mapping

import jwt

from reports_app.auth.jwt import JwtValidator
from reports_app.auth.models import Role
from reports_app.auth.tokens import read_secret

DEV_SECRET_ENV = "AUTH_DEV_SECRET"
DEV_ISSUER = "reports-dev-issuer"
DEV_AUDIENCE = "reports-dev-audience"
TOKEN_LIFETIME_SECONDS = 3600

# One fixed identity per role, so dev users are stable between runs.
_DEV_USERS = {
    Role.CONSULTANT: ("00000000-0000-0000-0000-00000000c001", "Dev Consultant"),
    Role.MANAGER: ("00000000-0000-0000-0000-00000000a001", "Dev Manager"),
}


def dev_validator(env: Mapping[str, str]) -> JwtValidator:
    secret = _read_secret(env)
    return JwtValidator(
        key_resolver=lambda token: secret,
        issuer=DEV_ISSUER,
        audience=DEV_AUDIENCE,
        algorithm="HS256",
    )


def mint_token(secret: str, role: Role) -> str:
    oid, name = _DEV_USERS[role]
    now = int(time.time())
    claims = {
        "iss": DEV_ISSUER,
        "aud": DEV_AUDIENCE,
        "iat": now,
        "exp": now + TOKEN_LIFETIME_SECONDS,
        "oid": oid,
        "name": name,
        "preferred_username": f"{role.value.lower()}@dev.invalid",
        "scp": "access_as_user",
        "roles": [role.value],
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def _read_secret(env: Mapping[str, str]) -> str:
    return read_secret(env, DEV_SECRET_ENV)


def main() -> None:
    parser = argparse.ArgumentParser(description="Print a dev access token for the given role.")
    parser.add_argument("--role", required=True, choices=[role.value for role in Role])
    args = parser.parse_args()
    print(mint_token(_read_secret(os.environ), Role(args.role)))


if __name__ == "__main__":
    main()
