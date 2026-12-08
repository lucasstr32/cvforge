"""Clean-up when the worker starts: fail what no job is working on.

A report or a template version is "in progress" only while a job for it is pending or running.
If its job is dead or gone (a crash between the two writes, a bug) nothing would ever finish it,
and the user would wait for ever. At start the worker fails each such report, with the error
code of its latest job (INTERNAL if it has none), and each such version in `analyzing`.

It is safe at any time, even with another worker running: a report and its job are saved in one
transaction, so a report that exists always has a live job until the job is over.

A failure here is logged by type only and the worker starts anyway: the clean-up can wait for
the next start.
"""

import logging
from collections.abc import Callable

from reports_app.domain.ports import UnitOfWork

log = logging.getLogger(__name__)


def fail_orphaned(new_uow: Callable[[], UnitOfWork]) -> int:
    """Returns how many reports and template versions were failed (0 if it could not run)."""
    try:
        with new_uow() as uow:
            reports = uow.reports.fail_without_live_job()
            versions = uow.template_versions.fail_without_live_job()
            uow.commit()
    except Exception as error:  # noqa: BLE001
        log.warning("reconcile_error error_type=%s", type(error).__name__)
        return 0
    if reports or versions:
        log.info("reconcile_done reports=%d template_versions=%d", reports, versions)
    return reports + versions
