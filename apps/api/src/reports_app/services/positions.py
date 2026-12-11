"""Positions: what a Consultant creates before uploading the CVs of its candidates."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import Position, PositionSummary, Report
from reports_app.domain.ports import UnitOfWork
from reports_app.errors import not_found

NewUnitOfWork = Callable[[], UnitOfWork]


@dataclass
class CandidateRow:
    """What the position page shows for one candidate. The names are personal data."""

    id: UUID
    display_name: str | None  # null until extraction finishes
    file_name: str | None
    report_id: UUID | None
    report_status: str | None
    error_code: str | None
    is_outdated: bool
    download_report_id: UUID | None  # the newest ready report that is not superseded


@dataclass
class ReportStatusRow:
    """One candidate's latest report, for the status polling. No names, no file names."""

    report_id: UUID
    candidate_id: UUID
    status: str
    error_code: str | None
    is_outdated: bool
    download_report_id: UUID | None


@dataclass
class PositionDetail:
    position: Position
    candidates: list[CandidateRow]


class PositionService:
    def __init__(self, new_uow: NewUnitOfWork) -> None:
        self._new_uow = new_uow

    def create(self, job_title: str, hiring_company: str, actor: CurrentUser) -> Position:
        position = Position(
            job_title=job_title, hiring_company=hiring_company, created_by_email=actor.email
        )
        with self._new_uow() as uow:
            uow.positions.add(position)
            uow.commit()
        return position

    def list(self) -> list[PositionSummary]:
        with self._new_uow() as uow:
            return uow.positions.list()

    def get(self, id: UUID) -> Position:
        with self._new_uow() as uow:
            position = uow.positions.get(id)
        if position is None:
            raise not_found()
        return position

    def get_detail(self, id: UUID) -> PositionDetail:
        """The position with its candidates and each one's latest report: four queries in all,
        however many candidates there are."""
        with self._new_uow() as uow:
            position = uow.positions.get(id)
            if position is None:
                raise not_found()
            candidates = uow.candidates.list_for_position(id)
            file_names = {
                cv.candidate_id: cv.file_name
                for cv in uow.cv_documents.list_current_for_position(id)
            }
            # Oldest first, so the last report seen for a candidate is its latest.
            reports = uow.reports.list_for_position(id)
            active = uow.template_versions.get_active()
        latest = latest_by_candidate(reports)
        downloads = _download_by_candidate(reports)
        in_use = active.id if active else None
        rows = [
            CandidateRow(
                id=c.id,
                display_name=c.display_name,
                file_name=file_names.get(c.id),
                report_id=report.id if (report := latest.get(c.id)) else None,
                report_status=report.status if report else None,
                error_code=report.error_code if report else None,
                is_outdated=is_outdated_report(report, in_use) if report else False,
                download_report_id=downloads.get(c.id),
            )
            for c in candidates
        ]
        return PositionDetail(position, rows)

    def list_reports(self, id: UUID) -> Sequence[ReportStatusRow]:
        """The latest report of each candidate of the position, for the polling UI."""
        with self._new_uow() as uow:
            if uow.positions.get(id) is None:
                raise not_found()
            reports = uow.reports.list_for_position(id)
            active = uow.template_versions.get_active()
        in_use = active.id if active else None
        downloads = _download_by_candidate(reports)
        return [
            ReportStatusRow(
                r.id,
                r.candidate_id,
                r.status,
                r.error_code,
                is_outdated_report(r, in_use),
                downloads.get(r.candidate_id),
            )
            for r in latest_by_candidate(reports).values()
        ]


def is_outdated_report(report: Report, in_use: UUID | None) -> bool:
    """A report is outdated when its CV was replaced, or when it was made with a template
    version other than the one in use. A report that has not run yet has no version."""
    other_version = report.template_version_id is not None and report.template_version_id != in_use
    return report.is_outdated or other_version


def latest_by_candidate(reports: list[Report]) -> dict[UUID, Report]:
    # Oldest first, so the last report seen for a candidate is its latest.
    return {report.candidate_id: report for report in reports}


def _download_by_candidate(reports: list[Report]) -> dict[UUID, UUID]:
    """The report to download: the newest ready one that is not superseded."""
    return {
        r.candidate_id: r.id
        for r in reports
        if r.status == "ready" and r.superseded_at is None and r.blob_key is not None
    }
