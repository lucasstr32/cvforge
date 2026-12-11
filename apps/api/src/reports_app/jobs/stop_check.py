"""Ends a job quietly when its work is no longer wanted.

A user can stop a job, which removes the worker's lease (`JobRepository.stop`). The model call
in progress cannot be cut off, but the gateway runs `StopCheck.check` before each attempt, so
no further call is made once the lease is gone. `check` raises `JobStopped` then, and the worker
ends the job without a retry, a give-up or a completion.

The lease is also gone when another worker reclaimed the job after this one stalled. Ending
quietly is right then too: the other worker owns the job now.

The worker sets the current job around each handler. Outside a job `check` does nothing.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from reports_app.domain.entities import Job
from reports_app.domain.ports import UnitOfWork


class JobStopped(Exception):
    """The job's lease is not held by this worker any more. Not an error: the job just ends."""


class StopCheck:
    def __init__(self, new_uow: Callable[[], UnitOfWork], worker_id: str) -> None:
        self._new_uow = new_uow
        self._worker_id = worker_id
        self._job: Job | None = None

    @contextmanager
    def running(self, job: Job) -> Iterator[None]:
        """Checks are for `job` while the block runs."""
        self._job = job
        try:
            yield
        finally:
            self._job = None

    def check(self) -> None:
        job = self._job
        if job is None:
            return
        with self._new_uow() as uow:
            if not uow.jobs.is_held(job.id, self._worker_id):
                raise JobStopped
