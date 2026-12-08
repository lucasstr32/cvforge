"""Templates: a Manager uploads one, the worker analyzes it, then it is reviewed.

This step is the upload. The file is checked and stored first. The version, its job and the
audit event are then saved together, so there is no version without a job. If saving fails the
blob is deleted again.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import BinaryIO
from uuid import UUID, uuid4

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import Job, TemplateVersion
from reports_app.errors import AppError, invalid_state, not_found, storage_unavailable
from reports_app.observability.logging import current_correlation_id
from reports_app.services.audit import AuditAction, AuditService, EntityType
from reports_app.services.positions import NewUnitOfWork
from reports_app.services.template_policies import apply_policy_changes
from reports_app.services.template_review import ReviewTree, build_review_tree
from reports_app.services.uploads import save_template
from reports_app.storage.blob_store import BlobNotFoundError, BlobStore, InvalidBlobKeyError
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.template_map import TemplateMap

logger = logging.getLogger(__name__)

ANALYZE_TEMPLATE = "analyze_template"
_CANCELLABLE = ("analyzing", "pending_review", "failed")


@dataclass
class TemplateReview:
    id: UUID
    status: str
    note: str | None  # an error code when the analysis failed
    tree: ReviewTree | None  # null until the analysis has finished


class TemplateService:
    def __init__(self, new_uow: NewUnitOfWork, store: BlobStore) -> None:
        self._new_uow = new_uow
        self._store = store

    def upload(self, stream: BinaryIO, actor: CurrentUser) -> UUID:
        """Checks and stores the file, and queues its analysis. Returns the new version id."""
        try:
            stored = save_template(self._store, stream)
        except AppError:
            raise
        except Exception as error:
            # Only the type is logged: the message could hold a path.
            logger.warning("storing a template failed: %s", type(error).__name__)
            raise storage_unavailable() from None
        version = TemplateVersion(uploaded_by=actor.oid, blob_key=stored.key, sha256=stored.sha256)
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

    def list_versions(self) -> list[TemplateVersion]:
        """Every confirmed version, newest first."""
        with self._new_uow() as uow:
            return uow.template_versions.list_confirmed()

    def review(self, version_id: UUID) -> TemplateReview:
        """The status of one version, with the review tree once the analysis has finished."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
        if version is None:
            raise not_found()
        tree = None
        if version.template_map is not None:
            tree = build_review_tree(version.template_map, version.analysis_warnings or [])
        return TemplateReview(version.id, version.status, version.note, tree)

    def sample(self, version_id: UUID) -> bytes:
        """The template filled with fake values marked SAMPLE, for the Manager to look at. No
        model call and no personal data. Only a version waiting for review or in use has one."""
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
        return render(
            docx,
            TemplateMap.model_validate(version.template_map),
            sample_values(version.extraction_schema),
        )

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
            # First write: it takes the row lock, so a cancel at the same time waits and then
            # finds the version no longer in review.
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
        """The uploaded file of a version that has one: not a cancelled version, whose file is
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

    def cancel(self, version_id: UUID, actor: CurrentUser) -> TemplateVersion:
        """Drops a version that is not in use and deletes its file. The file goes after the save,
        so a failed save leaves the version with its file."""
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None:
                raise not_found()
            if version.status in ("confirmed", "cancelled"):
                raise invalid_state()
            # One write that checks the status, so a confirm or the analysis finishing at the
            # same time cannot be overwritten (or overwrite this).
            if not uow.template_versions.transition(version_id, _CANCELLABLE, "cancelled"):
                raise invalid_state()
            version.status = "cancelled"
            AuditService(uow.audit).record(
                actor, AuditAction.TEMPLATE_CANCEL, EntityType.TEMPLATE_VERSION, version.id
            )
            uow.commit()
        self._delete_blob(version.blob_key)
        return version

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
            # One write that checks the status, so two retries (or a cancel) at the same time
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

    def _delete_blob(self, key: str) -> None:
        try:
            self._store.delete(key)
        except Exception as error:  # best effort: a failed clean-up must not hide the cause
            logger.warning("blob clean-up failed: %s", type(error).__name__)
