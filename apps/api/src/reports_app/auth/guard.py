"""FastAPI dependencies that identify the caller and enforce a role.

Every route except the public allowlist must depend on a RoleGuard. The route-coverage test
walks each route's dependencies looking for one, so a route added without a guard fails CI.
"""

from typing import Annotated, Protocol

from fastapi import Depends, Request

from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import forbidden, unauthenticated


class TokenValidator(Protocol):
    def validate(self, token: str) -> CurrentUser: ...


def get_current_user(request: Request) -> CurrentUser:
    """Read the bearer token and validate it. A plain `def`, so FastAPI runs it in a thread
    and blocking work in it cannot stall the event loop."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated()
    validator: TokenValidator = request.app.state.validator
    return validator.validate(token)


class RoleGuard:
    """A dependency that lets a request through only if the user has one of `allowed_roles`."""

    def __init__(self, allowed_roles: frozenset[Role]) -> None:
        self.allowed_roles = allowed_roles

    def __call__(self, user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if not user.roles & self.allowed_roles:
            raise forbidden()
        return user


def require_role(*roles: Role) -> RoleGuard:
    return RoleGuard(frozenset(roles))
