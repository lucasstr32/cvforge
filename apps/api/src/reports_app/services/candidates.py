"""Candidates: one per uploaded CV. Each upload queues a report for the worker."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import BinaryIO
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import REPORT_IN_PROGRESS, Candidate, CvDocument, Job, Report
from reports_app.errors import (
    AppError,
    ErrorCode,
    invalid_input,
    invalid_state,
    no_template,
    not_found,
    storage_unavailable,
    too_many_files,
)
from reports_app.observability.logging import current_correlation_id
from reports_app.services.positions import NewUnitOfWork
from reports_app.services.uploads import MAX_CV_FILES, StoredCv, clean_file_name, save_cv
from reports_app.storage.blob_store import BlobStore

logger = logging.getLogger(__name__)

GENERATE_REPORT = "generate_report"


@dataclass
class CvUpload:
    stream: BinaryIO
    file_name: str | None  # as sent by the browser; personal data


@dataclass
class Accepted:
    index: int
    candidate_id: UUID
    report_id: UUID


@dataclass
class Rejected:
    """A file is named by its position in the request, never by its name."""

    index: int
    code: ErrorCode


@dataclass
class UploadResult:
    accepted: list[Accepted]
    rejected: list[Rejected]


class CandidateService:
    def __init__(self, new_uow: NewUnitOfWork, store: BlobStore) -> None:
        self._new_uow = new_uow
        self._store = store

    def add_from_uploads(
        self, position_id: UUID, files: Sequence[CvUpload], actor: CurrentUser
    ) -> UploadResult:
        """Whole-request problems raise an AppError. A problem with one file rejects that file
        and the others carry on."""
        if not files:
            raise invalid_input()
        if len(files) > MAX_CV_FILES:
            raise too_many_files()
        with self._new_uow() as uow:
            position = uow.positions.get(position_id)
            if position is None:
                raise not_found()
            # A report always uses the version in use, so one must exist.
            if uow.template_versions.get_active() is None:
                raise no_template()

        result = UploadResult(accepted=[], rejected=[])
        for index, upload in enumerate(files):
            try:
                result.accepted.append(self._add_one(index, position_id, upload, actor))
            except AppError as error:
                result.rejected.append(Rejected(index, error.code))
        return result

    def update_cv(self, candidate_id: UUID, upload: CvUpload) -> UUID:
        """Replaces the candidate's CV. The latest report becomes outdated and no new
        report is made: the consultant asks for it. Refused while a report is in progress,
        because its job would read the CV being replaced."""
        self._check_can_update(candidate_id)
        stored = self._save_cv(upload)
        old_key: str | None = None
        try:
            with self._new_uow() as uow:
                reports = uow.reports.list_for_candidate(candidate_id)
                if any(r.status in REPORT_IN_PROGRESS for r in reports):
                    raise invalid_state()
                old = uow.cv_documents.get_current(candidate_id)
                if old is not None:
                    old.is_current = False
                    uow.cv_documents.update(old)  # first, so only one CV is current at a time
                    old_key = old.blob_key
                uow.cv_documents.add(
                    CvDocument(
                        candidate_id=candidate_id,
                        blob_key=stored.key,
                        sha256=stored.sha256,
                        size_bytes=stored.size_bytes,
                        file_name=clean_file_name(upload.file_name),
                    )
                )
                if reports:
                    reports[-1].is_outdated = True
                    uow.reports.update(reports[-1])
                uow.commit()
        except BaseException:
            self._delete_blob(stored.key)
            raise
        if old_key is not None:
            self._delete_blob(old_key)
        return candidate_id

    def _check_can_update(self, candidate_id: UUID) -> None:
        with self._new_uow() as uow:
            if uow.candidates.get(candidate_id) is None:
                raise not_found()
            if any(
                r.status in REPORT_IN_PROGRESS for r in uow.reports.list_for_candidate(candidate_id)
            ):
                raise invalid_state()

    def _save_cv(self, upload: CvUpload) -> StoredCv:
        try:
            return save_cv(self._store, upload.stream)
        except AppError:
            raise
        except Exception as error:
            # Only the type is logged: the message could hold a path or a file name.
            logger.warning("storing a CV failed: %s", type(error).__name__)
            raise storage_unavailable() from None

    def _add_one(
        self, index: int, position_id: UUID, upload: CvUpload, actor: CurrentUser
    ) -> Accepted:
        stored = self._save_cv(upload)
        candidate = Candidate(position_id=position_id)
        cv = CvDocument(
            candidate_id=candidate.id,
            blob_key=stored.key,
            sha256=stored.sha256,
            size_bytes=stored.size_bytes,
            file_name=clean_file_name(upload.file_name),
        )
        report = Report(candidate_id=candidate.id, cv_document_id=cv.id, requested_by=actor.oid)
        job = Job(
            kind=GENERATE_REPORT,
            subject_id=report.id,
            idempotency_key=f"{GENERATE_REPORT}:{report.id}",
            correlation_id=current_correlation_id(),
        )
        try:
            with self._new_uow() as uow:
                uow.candidates.add(candidate)
                uow.cv_documents.add(cv)
                uow.reports.add(report)
                uow.jobs.add_if_new(job)
                uow.commit()
        except BaseException:
            self._delete_blob(stored.key)
            raise
        return Accepted(index, candidate.id, report.id)

    def _delete_blob(self, key: str) -> None:
        try:
            self._store.delete(key)
        except Exception as error:  # best effort: a failed clean-up must not hide the cause
            logger.warning("blob clean-up failed: %s", type(error).__name__)
