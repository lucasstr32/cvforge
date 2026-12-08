"""Generating a report again.

A regenerated report is a new row and a new job on the candidate's current CV. The position's
pinned version is applied by the worker, as for the first report, and extraction always runs
again. The old report stays downloadable until the new one is `ready`; then it is superseded.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import REPORT_IN_PROGRESS, Candidate, Job, Report
from reports_app.domain.ports import UnitOfWork
from reports_app.errors import invalid_state, not_found
from reports_app.observability.logging import current_correlation_id
from reports_app.services.positions import NewUnitOfWork

GENERATE_REPORT = "generate_report"


@dataclass
class Regenerated:
    candidate_id: UUID
    report_id: UUID


def has_report_in_progress(uow: UnitOfWork, candidate: Candidate) -> bool:
    return any(r.status in REPORT_IN_PROGRESS for r in uow.reports.list_for_candidate(candidate.id))


def queue_report(uow: UnitOfWork, candidate: Candidate, actor: CurrentUser) -> Report:
    """A queued report on the candidate's current CV, with its job. Does not commit.
    Refuses (409) while the candidate has a report in progress."""
    cv = uow.cv_documents.get_current(candidate.id)
    if cv is None or has_report_in_progress(uow, candidate):
        raise invalid_state()
    report = Report(candidate_id=candidate.id, cv_document_id=cv.id, requested_by=actor.oid)
    uow.reports.add(report)
    uow.jobs.add_if_new(
        Job(
            kind=GENERATE_REPORT,
            subject_id=report.id,
            idempotency_key=f"{GENERATE_REPORT}:{report.id}",
            correlation_id=current_correlation_id(),
        )
    )
    return report


def supersede_older(uow: UnitOfWork, ready: Report) -> list[str]:
    """Marks the candidate's older ready reports superseded and drops their file keys. Returns
    the keys, so the caller deletes the files after the commit. Does not commit."""
    keys: list[str] = []
    for report in uow.reports.list_for_candidate(ready.candidate_id):
        if report.id == ready.id or report.status != "ready" or report.superseded_at is not None:
            continue
        if report.blob_key is not None:
            keys.append(report.blob_key)
        report.superseded_at = datetime.now(UTC)
        report.blob_key = None
        uow.reports.update(report)
    return keys


class RegenerationService:
    def __init__(self, new_uow: NewUnitOfWork) -> None:
        self._new_uow = new_uow

    def regenerate(self, candidate_id: UUID, actor: CurrentUser) -> Regenerated:
        with self._new_uow() as uow:
            candidate = uow.candidates.get(candidate_id)
            if candidate is None:
                raise not_found()
            report = queue_report(uow, candidate, actor)
            uow.commit()
        return Regenerated(candidate_id, report.id)
