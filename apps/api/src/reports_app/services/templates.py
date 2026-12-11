"""Templates: a Manager uploads one, the worker analyzes it, then it is reviewed.

This step is the upload. The file is checked and stored first. The version, its job and the
audit event are then saved together, so there is no version without a job. If saving fails the
blob is deleted again.
"""

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, BinaryIO
from uuid import UUID, uuid4

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import Job, TemplateVersion
from reports_app.errors import (
    AppError,
    ErrorCode,
    invalid_input,
    invalid_policy,
    invalid_state,
    not_found,
    storage_unavailable,
)
from reports_app.observability.logging import current_correlation_id
from reports_app.services.audit import AuditAction, AuditService, EntityType
from reports_app.services.positions import NewUnitOfWork
from reports_app.services.template_policies import apply_policy_changes
from reports_app.services.template_review import ReviewTree, build_review_tree
from reports_app.services.uploads import save_template
from reports_app.storage.blob_store import BlobNotFoundError, BlobStore, InvalidBlobKeyError
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values, sample_values_without
from reports_core.template.template_map import TemplateMap

logger = logging.getLogger(__name__)

ANALYZE_TEMPLATE = "analyze_template"
MAX_NAME = 80
MAX_DESCRIPTION = 200


def clean_text(text: str | None) -> str | None:
    """Trimmed, with every run of spaces and line breaks inside it as one space. None if
    nothing is left."""
    return " ".join((text or "").split()) or None


def default_name(file_name: str | None) -> str | None:
    """The name a template gets at upload: the file name without its path and `.docx`, cleaned
    and cut to the limit. None if nothing is left."""
    base = re.split(r"[/\\]", file_name or "")[-1]
    base = re.sub(r"\.docx$", "", base, flags=re.IGNORECASE)
    return clean_text((clean_text(base) or "")[:MAX_NAME])


@dataclass
class TemplateReview:
    id: UUID
    status: str
    note: str | None  # an error code when the analysis failed
    name: str | None
    description: str | None
    number: int | None  # null until confirmed
    tree: ReviewTree | None  # null until the analysis has finished


class TemplateService:
    def __init__(self, new_uow: NewUnitOfWork, store: BlobStore) -> None:
        self._new_uow = new_uow
        self._store = store

    def upload(self, stream: BinaryIO, actor: CurrentUser, file_name: str | None = None) -> UUID:
        """Checks and stores the file, and queues its analysis. The version is named after the
        file. Returns the new version id."""
        try:
            stored = save_template(self._store, stream)
        except AppError:
            raise
        except Exception as error:
            # Only the type is logged: the message could hold a path.
            logger.warning("storing a template failed: %s", type(error).__name__)
            raise storage_unavailable() from None
        version = TemplateVersion(
            uploaded_by=actor.oid,
            blob_key=stored.key,
            sha256=stored.sha256,
            name=default_name(file_name),
        )
        job = Job(
            kind=ANALYZE_TEMPLATE,
            subject_id=version.id,
            idempotency_key=f"{ANALYZE_TEMPLATE}:{version.id}",
            correlation_id=current_correlation_id(),
        )
        try:
            with self._new_uow() as uow:
                uow.template_versions.add(version)
                uow.jobs.add_if_new(job)
                AuditService(uow.audit).record(
                    actor, AuditAction.TEMPLATE_UPLOAD, EntityType.TEMPLATE_VERSION, version.id
                )
                uow.commit()
        except BaseException:
            self._delete_blob(stored.key)
            raise
        return version.id

    def list_versions(self, actor: CurrentUser) -> tuple[list[TemplateVersion], dict[str, str]]:
        """Every version not deleted. The unfinished ones come first, so a Manager who left the
        page while one was being analyzed finds it again. Also the email of each account by its
        id, to say who uploaded and confirmed a version: only the id is stored with it."""
        with self._new_uow() as uow:
            emails = {str(user.id): user.email for user in uow.users.list_all()}
            return uow.template_versions.list_existing(), {**emails, actor.oid: actor.email}

    def review(self, version_id: UUID) -> TemplateReview:
        """The status of one version, with the review tree once the analysis has finished."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
        if version is None:
            raise not_found()
        tree = None
        if version.template_map is not None:
            tree = build_review_tree(version.template_map, version.analysis_warnings or [])
        return TemplateReview(
            version.id,
            version.status,
            version.note,
            version.name,
            version.description,
            version.number,
            tree,
        )

    def sample(self, version_id: UUID) -> bytes:
        """The template filled with fake values marked SAMPLE, for the Manager to look at. No
        model call and no personal data. Only a version waiting for review or in use has one."""
        docx, template_map, schema = self._reviewable(version_id)
        return render(docx, TemplateMap.model_validate(template_map), sample_values(schema))

    def preview(
        self,
        version_id: UUID,
        fields: Mapping[str, str],
        sections: Mapping[str, str],
        missing: str | None,
    ) -> bytes:
        """The sample as the Manager's unsaved policy choices would render it, with element
        bookmarks for the page to find things by. With `missing`, that element has no value, as
        for a CV that lacks it. Like `sample`, it saves nothing and writes no audit event."""
        docx, template_map, schema = self._reviewable(version_id)
        changed, _ = apply_policy_changes(template_map, fields, sections)
        tmap = TemplateMap.model_validate(changed)
        try:
            values = (
                sample_values(schema)
                if missing is None
                else sample_values_without(schema, tmap, missing)
            )
        except ValueError:
            raise invalid_policy() from None
        return render(docx, tmap, values, mark_elements=True)

    def _reviewable(self, version_id: UUID) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
        """The file, map and schema of a version that can be previewed, or not found."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
        if (
            version is None
            or version.status not in ("pending_review", "confirmed")
            or version.template_map is None
            or version.extraction_schema is None
        ):
            raise not_found()
        try:
            with self._store.open(version.blob_key) as stream:
                docx = stream.read()
        except (BlobNotFoundError, InvalidBlobKeyError):
            raise not_found() from None
        return docx, version.template_map, version.extraction_schema

    def confirm(
        self,
        version_id: UUID,
        actor: CurrentUser,
        fields: Mapping[str, str] | None = None,
        sections: Mapping[str, str] | None = None,
    ) -> TemplateVersion:
        """Puts a reviewed version in use. One transaction: the policy changes, the next number,
        the swap of the version in use and the audit event are saved together or not at all.
        The previous version is deactivated first, because the database allows one active row."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None:
                raise not_found()
            if version.status != "pending_review" or version.template_map is None:
                raise invalid_state()
            template_map, changes = apply_policy_changes(
                version.template_map, fields or {}, sections or {}
            )
            # First write: it takes the row lock, so a delete at the same time waits and then
            # finds the version in use.
            if not uow.template_versions.transition(version_id, ("pending_review",), "confirmed"):
                raise invalid_state()
            previous = uow.template_versions.get_active()
            if previous is not None:
                previous.is_active = False
                uow.template_versions.update(previous)
            version.template_map = template_map
            version.number = uow.template_versions.max_number() + 1
            version.status = "confirmed"
            version.is_active = True
            version.confirmed_by = actor.oid
            version.confirmed_at = datetime.now(UTC)
            uow.template_versions.update(version)
            AuditService(uow.audit).record(
                actor,
                AuditAction.TEMPLATE_CONFIRM,
                EntityType.TEMPLATE_VERSION,
                version.id,
                {"number": version.number, "policy_changes": changes},
            )
            uow.commit()
            return version

    def activate(self, version_id: UUID, actor: CurrentUser) -> TemplateVersion:
        """Puts an earlier confirmed version back in use. One transaction: the swap and the audit
        event are saved together or not at all. The previous version is deactivated first,
        because the database allows one active row. Positions already pinned keep their version:
        this only changes what new positions pin. The version already in use is left as it
        is, with no event."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None:
                raise not_found()
            if version.status != "confirmed":
                raise invalid_state()
            if version.is_active:
                return version
            # First write: it takes the row lock, so a delete at the same time waits, or has
            # already been saved and this one is refused.
            if not uow.template_versions.transition(version_id, ("confirmed",), "confirmed"):
                raise invalid_state()
            previous = uow.template_versions.get_active()
            if previous is not None:
                previous.is_active = False
                uow.template_versions.update(previous)
            version.is_active = True
            uow.template_versions.update(version)
            AuditService(uow.audit).record(
                actor,
                AuditAction.TEMPLATE_ACTIVATE,
                EntityType.TEMPLATE_VERSION,
                version.id,
                {"number": version.number or 0},
            )
            uow.commit()
            return version

    def original(self, version_id: UUID) -> tuple[int | None, bytes]:
        """The uploaded file of a version that has one: not a deleted version, whose file is
        gone, and not a failed one, which is not offered for download. Returns the version number
        (null until confirmed) and the bytes."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
        if version is None or version.status in ("cancelled", "failed"):
            raise not_found()
        try:
            with self._store.open(version.blob_key) as stream:
                return version.number, stream.read()
        except (BlobNotFoundError, InvalidBlobKeyError):
            raise not_found() from None

    def delete(self, version_id: UUID, actor: CurrentUser) -> None:
        """Deletes a version that is not in use, finished or not: its file and what was read from
        it. The row stays as `cancelled`, because reports point to it and its number is not used
        again. The file goes after the save, so a failed save leaves the version with its file."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None or version.status == "cancelled":
                raise not_found()
            blob_key, number = version.blob_key, version.number
            if not uow.template_versions.discard(version_id):
                raise invalid_state()
            AuditService(uow.audit).record(
                actor,
                AuditAction.TEMPLATE_DELETE,
                EntityType.TEMPLATE_VERSION,
                version_id,
                {"number": number or 0},
            )
            uow.commit()
        self._delete_blob(blob_key)

    def retry(self, version_id: UUID, actor: CurrentUser) -> TemplateVersion:
        """Queues the analysis of a failed version again. A failed version keeps its file, so
        there is nothing to upload. One transaction: the status change, the new job and the
        audit event are saved together. The job key is new each time, so a second retry after
        another failure is not taken for the first one."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None:
                raise not_found()
            if version.status != "failed":
                raise invalid_state()
            # One write that checks the status, so two retries (or a delete) at the same time
            # queue one job at most.
            if not uow.template_versions.transition(
                version_id, ("failed",), "analyzing", note=None
            ):
                raise invalid_state()
            version.status = "analyzing"
            version.note = None
            uow.jobs.add_if_new(
                Job(
                    kind=ANALYZE_TEMPLATE,
                    subject_id=version.id,
                    idempotency_key=f"{ANALYZE_TEMPLATE}:{version.id}:retry:{uuid4()}",
                    correlation_id=current_correlation_id(),
                )
            )
            AuditService(uow.audit).record(
                actor, AuditAction.TEMPLATE_RETRY, EntityType.TEMPLATE_VERSION, version.id
            )
            uow.commit()
            return version

    def stop(self, version_id: UUID, actor: CurrentUser) -> TemplateVersion:
        """Stops the analysis of a version: it is `failed` with the note `STOPPED`, and can be
        retried. One transaction: the job, the version and the audit event are saved together.
        The job goes first, the order the worker's `give_up` uses, so the two cannot deadlock.
        A version with no live job (a crash left it so) is stopped all the same. If the version
        is not analyzing any more (it just finished, or was deleted), nothing is saved and the
        answer is 409. The model call in progress is not cut off: the worker drops its answer."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None:
                raise not_found()
            uow.jobs.stop(ANALYZE_TEMPLATE, version_id)
            if not uow.template_versions.transition(
                version_id, ("analyzing",), "failed", note=ErrorCode.STOPPED.value
            ):
                raise invalid_state()
            version.status = "failed"
            version.note = ErrorCode.STOPPED.value
            AuditService(uow.audit).record(
                actor, AuditAction.TEMPLATE_STOP, EntityType.TEMPLATE_VERSION, version_id
            )
            uow.commit()
            return version

    def edit_details(
        self, version_id: UUID, name: str | None, description: str | None, actor: CurrentUser
    ) -> TemplateVersion:
        """Changes the name and the description of a version that is not deleted, in any
        status. Both are cleaned: trimmed, inner spaces and line breaks made one space, blank
        saved as none. Over the limit is 400. The audit event holds no text."""
        name, description = clean_text(name), clean_text(description)
        if (name and len(name) > MAX_NAME) or (description and len(description) > MAX_DESCRIPTION):
            raise invalid_input()
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None or not uow.template_versions.update_details(
                version_id, name, description
            ):
                raise not_found()
            version.name, version.description = name, description
            AuditService(uow.audit).record(
                actor,
                AuditAction.TEMPLATE_EDIT_DETAILS,
                EntityType.TEMPLATE_VERSION,
                version_id,
                {"name_set": name is not None, "description_set": description is not None},
            )
            uow.commit()
            return version

    def _delete_blob(self, key: str) -> None:
        try:
            self._store.delete(key)
        except Exception as error:  # best effort: a failed clean-up must not hide the cause
            logger.warning("blob clean-up failed: %s", type(error).__name__)
