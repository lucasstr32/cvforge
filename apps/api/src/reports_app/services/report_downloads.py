"""Which report files a user may download, and what they are called.

A report is downloadable only when it is `ready` and has a stored file. The key always comes
from the database, never from the client. Every file handed out is audited in the same unit
of work, so there is no download without an audit entry. The file name is built from the
candidate's name and the job title, so it is personal data: it goes into a header or a zip entry
and nowhere else, never into the audit log.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import Report
from reports_app.domain.ports import UnitOfWork
from reports_app.errors import not_found
from reports_app.services.audit import AuditAction, AuditService, EntityType

_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')
_MAX_PART = 80


@dataclass(frozen=True)
class ReportFile:
    key: str
    filename: str


@dataclass(frozen=True)
class ZipDownload:
    filename: str
    files: list[ReportFile]


def _clean(text: str, fallback: str) -> str:
    """No path separators, control characters or reserved characters. Dots are kept inside a
    name but a name cannot be made only of them, so it is never `..`."""
    cleaned = " ".join(_UNSAFE.sub(" ", text).split()).replace("..", ".")[:_MAX_PART].strip(" .")
    return cleaned or fallback


def report_filename(candidate_name: str | None, job_title: str) -> str:
    name = _clean(candidate_name or "", "Candidate")
    return f"Candidate Report - {name} - {_clean(job_title, 'Position')}.docx"


class ReportDownloadService:
    def __init__(self, new_uow: Callable[[], UnitOfWork]) -> None:
        self._new_uow = new_uow

    def one(self, report_id: UUID, actor: CurrentUser) -> ReportFile:
        with self._new_uow() as uow:
            report = uow.reports.get(report_id)
            if report is None or not _downloadable(report):
                raise not_found()
            candidate = uow.candidates.get(report.candidate_id)
            position = uow.positions.get(candidate.position_id) if candidate else None
            if candidate is None or position is None:
                raise not_found()
            _audit(uow, actor, report)
            uow.commit()
            return ReportFile(
                _key(report), report_filename(candidate.display_name, position.job_title)
            )

    def zip_of_position(self, position_id: UUID, actor: CurrentUser) -> ZipDownload:
        with self._new_uow() as uow:
            position = uow.positions.get(position_id)
            if position is None:
                raise not_found()
            names = {c.id: c.display_name for c in uow.candidates.list_for_position(position_id)}
            ready = [r for r in uow.reports.list_for_position(position_id) if _downloadable(r)]
            if not ready:
                raise not_found()
            files: list[ReportFile] = []
            used: set[str] = set()
            for report in ready:
                filename = _unique(
                    report_filename(names.get(report.candidate_id), position.job_title), used
                )
                files.append(ReportFile(_key(report), filename))
                _audit(uow, actor, report)
            uow.commit()
        zip_name = f"Candidate Reports - {_clean(position.job_title, 'Position')}.zip"
        return ZipDownload(zip_name, files)


def _downloadable(report: Report) -> bool:
    return report.status == "ready" and report.blob_key is not None


def _key(report: Report) -> str:
    assert report.blob_key is not None
    return report.blob_key


def _audit(uow: UnitOfWork, actor: CurrentUser, report: Report) -> None:
    AuditService(uow.audit).record(actor, AuditAction.REPORT_DOWNLOAD, EntityType.REPORT, report.id)


def _unique(filename: str, used: set[str]) -> str:
    """Two candidates can share a name: the later ones get ' (2)', ' (3)'."""
    stem = filename.removesuffix(".docx")
    candidate, number = filename, 1
    while candidate.lower() in used:
        number += 1
        candidate = f"{stem} ({number}).docx"
    used.add(candidate.lower())
    return candidate
