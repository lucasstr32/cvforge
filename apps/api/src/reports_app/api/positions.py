"""Positions routes. Both roles can use all of them."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Position, PositionSummary
from reports_app.services.positions import CandidateRow, PositionService

# Trimmed first, then checked: a title of spaces is empty, so it is refused.
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class CreatePosition(BaseModel):
    job_title: Text200
    hiring_company: Text200


class PositionOut(BaseModel):
    id: UUID
    job_title: str
    hiring_company: str
    created_at: datetime | None


class CandidateOut(BaseModel):
    id: UUID
    display_name: str | None
    file_name: str | None
    report_id: UUID | None
    report_status: str | None
    error_code: str | None
    is_outdated: bool
    download_report_id: UUID | None


class ReportStatusOut(BaseModel):
    report_id: UUID
    candidate_id: UUID
    status: str
    error_code: str | None
    is_outdated: bool
    download_report_id: UUID | None


class PositionDetailOut(PositionOut):
    candidates: list[CandidateOut]


def _candidate_out(row: CandidateRow) -> CandidateOut:
    return CandidateOut(**vars(row))


def _out(position: Position | PositionSummary) -> PositionOut:
    return PositionOut(
        id=position.id,
        job_title=position.job_title,
        hiring_company=position.hiring_company,
        created_at=position.created_at,
    )


def positions_router(service: PositionService) -> APIRouter:
    both_roles = require_role(Role.CONSULTANT, Role.MANAGER)
    router = APIRouter(prefix="/positions")

    @router.post("", status_code=201)
    def create_position(
        body: CreatePosition, user: Annotated[CurrentUser, Depends(both_roles)]
    ) -> PositionOut:
        return _out(service.create(body.job_title, body.hiring_company, user))

    @router.get("", dependencies=[Depends(both_roles)])
    def list_positions() -> list[PositionOut]:
        return [_out(position) for position in service.list()]

    @router.get("/{position_id}", dependencies=[Depends(both_roles)])
    def get_position(position_id: UUID) -> PositionDetailOut:
        detail = service.get_detail(position_id)
        return PositionDetailOut(
            **_out(detail.position).model_dump(),
            candidates=[_candidate_out(row) for row in detail.candidates],
        )

    @router.get("/{position_id}/reports", dependencies=[Depends(both_roles)])
    def list_reports(position_id: UUID) -> list[ReportStatusOut]:
        return [ReportStatusOut(**vars(row)) for row in service.list_reports(position_id)]

    return router
