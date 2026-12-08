"""Deletion routes. Managers only. A success has no body."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.services.deletion import DeletionService


def deletion_router(service: DeletionService) -> APIRouter:
    manager_only = require_role(Role.MANAGER)
    router = APIRouter()

    @router.delete("/positions/{position_id}", status_code=204)
    def delete_position(
        position_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> Response:
        service.delete_position(position_id, user)
        return Response(status_code=204)

    @router.delete("/candidates/{candidate_id}", status_code=204)
    def delete_candidate(
        candidate_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> Response:
        service.delete_candidate(candidate_id, user)
        return Response(status_code=204)

    return router
