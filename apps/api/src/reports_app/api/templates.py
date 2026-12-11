"""Template routes. Managers only."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.services.template_review import ReviewTree
from reports_app.services.templates import TemplateService

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class TemplateUploadedOut(BaseModel):
    id: UUID
    status: str


class PolicyChanges(BaseModel):
    """Only the two policies can be sent. Anything else in the body is refused."""

    model_config = ConfigDict(extra="forbid")

    fields: dict[str, str] = {}  # field key -> remove_line | keep_label_blank
    sections: dict[str, str] = {}  # section key -> remove_section | keep_heading_blank_row


class PreviewRequest(PolicyChanges):
    """The unsaved choices, and optionally one element (field or section key) with no value."""

    missing: str | None = None


class TemplateStatusOut(BaseModel):
    id: UUID
    status: str
    number: int | None = None


class TemplateDetails(BaseModel):
    """Both keys are needed: null or blank clears the field. Anything else is refused."""

    model_config = ConfigDict(extra="forbid")

    name: str | None
    description: str | None


class TemplateDetailsOut(BaseModel):
    id: UUID
    name: str | None
    description: str | None


class TemplateVersionOut(BaseModel):
    id: UUID
    number: int | None
    name: str | None
    description: str | None
    status: str
    note: str | None
    uploaded_by: str | None  # an email, or null when the account no longer exists
    uploaded_at: datetime | None
    confirmed_by: str | None
    confirmed_at: datetime | None
    in_use: bool


class TemplateReviewOut(BaseModel):
    id: UUID
    status: str
    note: str | None
    name: str | None
    description: str | None
    number: int | None
    tree: ReviewTree | None


def templates_router(service: TemplateService) -> APIRouter:
    manager_only = require_role(Role.MANAGER)
    router = APIRouter()

    @router.post("/templates", status_code=202)
    def upload_template(
        file: UploadFile, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> TemplateUploadedOut:
        version_id = service.upload(file.file, user, file.filename)
        return TemplateUploadedOut(id=version_id, status="analyzing")

    @router.get("/templates")
    def list_templates(
        user: Annotated[CurrentUser, Depends(manager_only)],
    ) -> list[TemplateVersionOut]:
        versions, emails = service.list_versions(user)
        return [
            TemplateVersionOut(
                id=version.id,
                number=version.number,
                name=version.name,
                description=version.description,
                status=version.status,
                note=version.note,
                uploaded_by=emails.get(version.uploaded_by),
                uploaded_at=version.created_at,
                confirmed_by=emails.get(version.confirmed_by or ""),
                confirmed_at=version.confirmed_at,
                in_use=version.is_active,
            )
            for version in versions
        ]

    @router.get("/templates/{template_id}/review")
    def review_template(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> TemplateReviewOut:
        review = service.review(template_id)
        return TemplateReviewOut(
            id=review.id,
            status=review.status,
            note=review.note,
            name=review.name,
            description=review.description,
            number=review.number,
            tree=review.tree,
        )

    @router.get("/templates/{template_id}/sample.docx")
    def template_sample(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> Response:
        return Response(
            service.sample(template_id),
            media_type=DOCX,
            headers={
                "Content-Disposition": 'attachment; filename="sample-report.docx"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.post("/templates/{template_id}/preview.docx")
    def template_preview(
        template_id: UUID,
        user: Annotated[CurrentUser, Depends(manager_only)],
        request: PreviewRequest | None = None,
    ) -> Response:
        request = request or PreviewRequest()
        return Response(
            service.preview(template_id, request.fields, request.sections, request.missing),
            media_type=DOCX,
            headers={
                "Content-Disposition": 'inline; filename="preview-report.docx"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.post("/templates/{template_id}/confirm")
    def confirm_template(
        template_id: UUID,
        user: Annotated[CurrentUser, Depends(manager_only)],
        changes: PolicyChanges | None = None,
    ) -> TemplateStatusOut:
        changes = changes or PolicyChanges()
        version = service.confirm(template_id, user, changes.fields, changes.sections)
        return TemplateStatusOut(id=version.id, status=version.status, number=version.number)

    @router.post("/templates/{template_id}/activate")
    def activate_template(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> TemplateStatusOut:
        version = service.activate(template_id, user)
        return TemplateStatusOut(id=version.id, status=version.status, number=version.number)

    @router.get("/templates/{template_id}/file")
    def template_file(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> Response:
        number, docx = service.original(template_id)
        name = f"template-v{number}.docx" if number else "template.docx"
        return Response(
            docx,
            media_type=DOCX,
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.delete("/templates/{template_id}", status_code=204)
    def delete_template(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> Response:
        service.delete(template_id, user)
        return Response(status_code=204)

    @router.patch("/templates/{template_id}")
    def edit_template_details(
        template_id: UUID,
        details: TemplateDetails,
        user: Annotated[CurrentUser, Depends(manager_only)],
    ) -> TemplateDetailsOut:
        version = service.edit_details(template_id, details.name, details.description, user)
        return TemplateDetailsOut(id=version.id, name=version.name, description=version.description)

    @router.post("/templates/{template_id}/stop")
    def stop_template(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> TemplateStatusOut:
        version = service.stop(template_id, user)
        return TemplateStatusOut(id=version.id, status=version.status)

    @router.post("/templates/{template_id}/retry")
    def retry_template(
        template_id: UUID, user: Annotated[CurrentUser, Depends(manager_only)]
    ) -> TemplateStatusOut:
        version = service.retry(template_id, user)
        return TemplateStatusOut(id=version.id, status=version.status)

    return router
