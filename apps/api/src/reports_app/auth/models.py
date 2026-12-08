"""Who is calling: the signed-in user and the roles that can be granted."""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    # The values are stored in `users.role` and carried in the token's `roles` claim.
    CONSULTANT = "Consultant"
    MANAGER = "Manager"


@dataclass(frozen=True)
class CurrentUser:
    oid: str
    email: str
    display_name: str
    roles: frozenset[Role]
    # When the token was issued (its `iat`), so a session older than a password change or a
    # block can be refused. None when the token has no `iat`.
    issued_at: int | None = None
