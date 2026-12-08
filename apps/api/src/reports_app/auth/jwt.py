"""Validate an access token and turn it into a CurrentUser.

A validator accepts one issuer, one audience and one algorithm, so `alg=none` and a token meant
for another validator are refused. The key comes from an injected resolver: the API's own
secret or the dev secret. A failure is logged as a category only, never the token.
"""

import logging
from collections.abc import Callable
from typing import Any

import jwt

from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import AppError, forbidden, unauthenticated

logger = logging.getLogger(__name__)

REQUIRED_SCOPE = "access_as_user"
LEEWAY_SECONDS = 60

# Given the raw token, return the key that should have signed it. May raise PyJWTError.
KeyResolver = Callable[[str], Any]


class JwtValidator:
    """Each instance accepts exactly one algorithm, named by the caller."""

    def __init__(
        self,
        *,
        key_resolver: KeyResolver,
        issuer: str,
        audience: str,
        algorithm: str,
    ) -> None:
        self._key_resolver = key_resolver
        self._issuer = issuer
        self._audience = audience
        self._algorithm = algorithm

    def validate(self, token: str) -> CurrentUser:
        """Return the user, or raise 401 UNAUTHENTICATED (bad token) or 403 FORBIDDEN (no role)."""
        claims = self._decode(token)
        if REQUIRED_SCOPE not in str(claims.get("scp", "")).split():
            raise _rejected("missing_scope")
        roles = _known_roles(claims.get("roles"))
        if not roles:
            logger.info("token rejected: no_known_role")
            raise forbidden()
        return CurrentUser(
            oid=str(claims["oid"]),
            email=str(claims.get("email") or claims.get("preferred_username") or ""),
            display_name=str(claims.get("name") or ""),
            roles=roles,
            issued_at=claims["iat"] if isinstance(claims.get("iat"), int) else None,
        )

    def _decode(self, token: str) -> dict[str, Any]:
        try:
            # Refuse the wrong algorithm before the key lookup.
            if jwt.get_unverified_header(token).get("alg") != self._algorithm:
                raise _rejected("algorithm_mismatch")
            key = self._key_resolver(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                audience=self._audience,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud", "oid"]},
            )
            return claims
        except jwt.PyJWTError as exc:
            raise _rejected(type(exc).__name__) from None


def _rejected(category: str) -> AppError:
    logger.info("token rejected: %s", category)
    return unauthenticated()


def _known_roles(value: object) -> frozenset[Role]:
    if not isinstance(value, list):
        return frozenset()
    known = {role.value: role for role in Role}
    return frozenset(known[name] for name in value if name in known)
