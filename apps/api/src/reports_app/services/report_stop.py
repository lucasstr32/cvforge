"""Stopping a report that is being made.

A stopped report is `failed` with the code `STOPPED`. Its candidate's earlier ready report is
left alone and stays downloadable, because an older report is superseded only when a newer one
is ready. "Generate again" then starts a new report.
"""

from uuid import UUID

from reports_app.errors import ErrorCode, invalid_state, not_found
from reports_app.services.positions import NewUnitOfWork
from reports_app.services.regeneration import GENERATE_REPORT
from reports_app.services.report_status import move_report


class ReportStopService:
    def __init__(self, new_uow: NewUnitOfWork) -> None:
        self._new_uow = new_uow

    def stop(self, report_id: UUID) -> None:
        """Fails the report with `STOPPED`. One transaction, the job first and then the report:
        the order the worker's `give_up` uses, so the two cannot deadlock. A report with no live
        job (a crash left it so) is stopped all the same. If the report is no longer in progress
        (it just finished or failed), nothing is saved and the answer is 409. No audit event,
        like "Generate again". A model call in progress is not cut off: the worker drops its
        answer and makes no further call. The route takes the report id, so a late click
        cannot stop a newer report of the same candidate."""
        with self._new_uow() as uow:
            report = uow.reports.get(report_id)
            if report is None:
                raise not_found()
            uow.jobs.stop(GENERATE_REPORT, report_id)
            if not move_report(uow.reports, report_id, "failed", ErrorCode.STOPPED.value):
                raise invalid_state()
            uow.commit()
