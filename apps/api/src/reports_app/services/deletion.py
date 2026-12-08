"""Deleting a candidate or a position with everything personal that belongs to it.

The order matters. The rows go in one transaction, with the audit event, so either all of it
is deleted and recorded or none of it is. The blobs go after the commit: a failure before it
leaves everything in place, and no row is left pointing at a blob that is already gone. A blob
that cannot be deleted does not undo the deletion: it is logged by key.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.ports import UnitOfWork
from reports_app.errors import not_found
from reports_app.services.audit import AuditAction, AuditService, EntityType
from reports_app.services.positions import NewUnitOfWork
from reports_app.storage.blob_store import BlobStore

logger = logging.getLogger(__name__)


@dataclass
class DeletionSummary:
    """Counts only. Nothing here names a person or a file."""

    candidates: int
    cvs: int
    reports: int


class DeletionService:
    def __init__(self, new_uow: NewUnitOfWork, store: BlobStore) -> None:
        self._new_uow = new_uow
        self._store = store

    def delete_candidate(self, candidate_id: UUID, actor: CurrentUser) -> DeletionSummary:
        with self._new_uow() as uow:
            candidate = uow.candidates.get(candidate_id)
            if candidate is None:
                raise not_found()
            keys, summary = _collect(uow, [candidate_id])
            if not uow.candidates.delete(candidate_id):
                raise not_found()  # another Manager deleted it first: record nothing
            AuditService(uow.audit).record(
                actor,
                AuditAction.CANDIDATE_DELETE,
                EntityType.CANDIDATE,
                candidate_id,
                {
                    "position_id": candidate.position_id,
                    "cv_count": summary.cvs,
                    "report_count": summary.reports,
                },
            )
            uow.commit()
        self._delete_blobs(keys)
        return summary

    def delete_position(self, position_id: UUID, actor: CurrentUser) -> DeletionSummary:
        with self._new_uow() as uow:
            if uow.positions.get(position_id) is None:
                raise not_found()
            candidates = [c.id for c in uow.candidates.list_for_position(position_id)]
            keys, summary = _collect(uow, candidates)
            if not uow.positions.delete(position_id):
                raise not_found()  # another Manager deleted it first: record nothing
            AuditService(uow.audit).record(
                actor,
                AuditAction.POSITION_DELETE,
                EntityType.POSITION,
                position_id,
                {
                    "candidate_count": summary.candidates,
                    "cv_count": summary.cvs,
                    "report_count": summary.reports,
                },
            )
            uow.commit()
        self._delete_blobs(keys)
        return summary

    def _delete_blobs(self, keys: list[str]) -> None:
        """Best effort: the rows are already gone, so a blob that cannot be deleted is logged
        and the others carry on. The key is a folder and an ID. The extension is left out
        because the log scrubber redacts file names."""
        for key in keys:
            try:
                self._store.delete(key)
            except Exception as error:
                logger.warning(
                    "blob delete failed: %s (%s)", key.rsplit(".", 1)[0], type(error).__name__
                )


def _collect(uow: UnitOfWork, candidate_ids: list[UUID]) -> tuple[list[str], DeletionSummary]:
    """The blob keys of every CV (old ones too) and report of these candidates, and the counts."""
    keys: list[str] = []
    cv_count = report_count = 0
    for candidate_id in candidate_ids:
        for cv in uow.cv_documents.list_for_candidate(candidate_id):
            cv_count += 1
            keys.append(cv.blob_key)
        for report in uow.reports.list_for_candidate(candidate_id):
            report_count += 1
            if report.blob_key is not None:
                keys.append(report.blob_key)
    return keys, DeletionSummary(len(candidate_ids), cv_count, report_count)
