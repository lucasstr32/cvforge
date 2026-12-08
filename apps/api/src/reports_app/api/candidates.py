"""CV upload, CV update and regenerate routes. Both roles can use them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, UploadFile
from pydantic import BaseModel

from reports_app.api.rate_limit import RateLimiter
from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import ErrorCode, invalid_input
from reports_app.services.candidates import CandidateService, CvUpload
from reports_app.services.regeneration import RegenerationService


class AcceptedOut(BaseModel):
    index: int
    candidate_id: UUID
    report_id: UUID


class RejectedOut(BaseModel):
    """A file is named by its index in the request, never by its name."""

    index: int
    code: ErrorCode


class CvUpdatedOut(BaseModel):
    candidate_id: UUID


class RegeneratedOut(BaseModel):
    candidate_id: UUID
    report_id: UUID


class UploadOut(BaseModel):
    accepted: list[AcceptedOut]
    rejected: list[RejectedOut]


def candidates_router(
    service: CandidateService, regeneration: RegenerationService, upload_limiter: RateLimiter
) -> APIRouter:
    both_roles = require_role(Role.CONSULTANT, Role.MANAGER)
    router = APIRouter()

    @router.post("/positions/{position_id}/cvs", status_code=202)
    def upload_cvs(
        position_id: UUID,
        files: list[UploadFile],
        user: Annotated[CurrentUser, Depends(both_roles)],
    ) -> UploadOut:
        upload_limiter.check(user.oid, cost=len(files))
        uploads = [CvUpload(f.file, f.filename) for f in files]
        result = service.add_from_uploads(position_id, uploads, user)
        return UploadOut(
            accepted=[AcceptedOut(**vars(a)) for a in result.accepted],
            rejected=[RejectedOut(**vars(r)) for r in result.rejected],
        )

    @router.post("/candidates/{candidate_id}/cv")
    def update_cv(
        candidate_id: UUID,
        files: list[UploadFile],
        user: Annotated[CurrentUser, Depends(both_roles)],
    ) -> CvUpdatedOut:
        upload_limiter.check(user.oid, cost=len(files))
        if len(files) != 1:
            raise invalid_input()
        upload = CvUpload(files[0].file, files[0].filename)
        return CvUpdatedOut(candidate_id=service.update_cv(candidate_id, upload))

    # Regenerate has no HTTP limit: the token budget caps model use.
    @router.post("/candidates/{candidate_id}/regenerate", status_code=202)
    def regenerate(
        candidate_id: UUID, user: Annotated[CurrentUser, Depends(both_roles)]
    ) -> RegeneratedOut:
        return RegeneratedOut(**vars(regeneration.regenerate(candidate_id, user)))

    return router
