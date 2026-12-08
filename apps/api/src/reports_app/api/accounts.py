"""Account management for Managers: list every account, invite by email, block and
unblock, change a role and delete. Every route needs the Manager role; the rules are in
services/accounts.py."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from reports_app.api.rate_limit import RateLimiter
from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.services.accounts import AccountService


class AccountOut(BaseModel):
    id: UUID
    email: str
    role: str
    status: str
    created_at: datetime | None


class InvitationIn(BaseModel):
    email: str
    role: Literal["Consultant", "Manager"]


class InvitationOut(BaseModel):
    id: UUID


class RoleIn(BaseModel):
    role: Literal["Consultant", "Manager"]


class DeletedOut(BaseModel):
    positions_reassigned: int


def accounts_router(service: AccountService) -> APIRouter:
    manager = require_role(Role.MANAGER)
    # Per Manager: 30 invitations in an hour (each one sends an email).
    invite_limit = RateLimiter(limit=30, window_seconds=60 * 60)
    router = APIRouter(prefix="/accounts")

    @router.get("")
    def list_accounts(user: Annotated[CurrentUser, Depends(manager)]) -> list[AccountOut]:
        return [
            AccountOut(
                id=a.id, email=a.email, role=a.role, status=a.status, created_at=a.created_at
            )
            for a in service.list_accounts()
        ]

    @router.post("/invitations", status_code=202)
    def invite(body: InvitationIn, user: Annotated[CurrentUser, Depends(manager)]) -> InvitationOut:
        invite_limit.check(user.oid)
        return InvitationOut(id=service.invite(user, body.email, body.role))

    @router.post("/{user_id}/block", status_code=204)
    def block(user_id: UUID, user: Annotated[CurrentUser, Depends(manager)]) -> Response:
        service.block(user, user_id)
        return Response(status_code=204)

    @router.post("/{user_id}/unblock", status_code=204)
    def unblock(user_id: UUID, user: Annotated[CurrentUser, Depends(manager)]) -> Response:
        service.unblock(user, user_id)
        return Response(status_code=204)

    @router.post("/{user_id}/role", status_code=204)
    def change_role(
        user_id: UUID, body: RoleIn, user: Annotated[CurrentUser, Depends(manager)]
    ) -> Response:
        service.change_role(user, user_id, body.role)
        return Response(status_code=204)

    @router.delete("/{user_id}")
    def delete_account(user_id: UUID, user: Annotated[CurrentUser, Depends(manager)]) -> DeletedOut:
        return DeletedOut(positions_reassigned=service.delete(user, user_id))

    return router
