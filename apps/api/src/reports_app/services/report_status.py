"""Report status changes. See docs/error-handling.md (Per-report status model, Idempotent jobs).

Every change is a compare-and-set in the database: the status changes only while it is one of
the statuses allowed to lead to the new one. A late or duplicate change (a slow worker after
another took over, a retried step) therefore finds the report already further along and does
nothing: `move_report` returns False. `ready` and `failed` are final.

A report may go back to `queued` from any working status: the job is retried later, or its
worker crashed and the job is picked up again from the start.

The service does not commit; the caller's unit of work does.
"""

from uuid import UUID

from reports_app.domain.ports import ReportRepository

_WORKING = ("reading_cv", "extracting", "rendering")

_MOVES_INTO = {
    "queued": _WORKING,
    "reading_cv": ("queued",),
    "extracting": ("reading_cv",),
    "rendering": ("extracting",),
    "ready": ("rendering",),
    "failed": ("queued", *_WORKING),
}


def move_report(
    reports: ReportRepository, report_id: UUID, to: str, error_code: str | None = None
) -> bool:
    """True if the report moved. A `failed` move needs an error code; no other move takes one."""
    if to not in _MOVES_INTO:
        raise ValueError("unknown report status")
    if (to == "failed") != (error_code is not None):
        raise ValueError("only a failed report has an error code, and it always has one")
    return reports.transition(report_id, _MOVES_INTO[to], to, error_code)
