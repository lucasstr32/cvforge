"""The worker loop. See docs/error-handling.md (Retries, Idempotent jobs).

It claims one job at a time and gives it to the handler for its kind. What happens next:

- The handler returns: the job is completed.
- `Retryable`, or a storage or database error that may pass (`StorageUnavailable`, a lost
  database connection): the job goes back to the queue, due again after 2 minutes times the
  attempt number. After 3 attempts it is dead instead. A transient error is stored as `INTERNAL`.
- `Fatal`, or any other error: the job is dead at once.
- `JobStopped` (a user stopped the job, or another worker took its lease): the job just ends.
  It is not retried, given up or completed, and `job_stopped` is logged.

An attempt that ends with no result counts too: the worker crashed, the lease ran out and the
job was claimed again. A job claimed after its 3 attempts are used is not run, it is dead.

While a handler runs, a thread renews the job's lease every 30 seconds (the lease is 2 minutes).
A slow model call is not claimed a second time, and a crashed worker's job is free after 2
minutes. Each attempt may hold its lease for at most 15 minutes, counted from when it starts: the
thread then stops renewing, the lease runs out and the next claim counts as a new attempt (past
the attempt limit, the job is given up). So with 3 attempts and the 2 + 4 minute waits a job's
running time is bounded, at about 51 minutes. Time spent waiting in the queue does not count.
The thread also stops when the lease is lost.

When a job is dead, the job's state and the handler's `give_up` (the report or template version
marked failed) are saved in one transaction, so a job is never dead with its subject still
waiting. That happens only if this worker still held the lease, so a worker that was too slow
cannot overwrite the result of the one that took over. If the transaction fails, both roll back:
the lease runs out and the next claim gives up again.

An error that escapes a single job (the database is down during a claim) does not end the loop:
it is logged and the worker waits, 2 seconds doubling to 60, before it tries again.

`stop()` is for the SIGTERM handler: the loop finishes the job it is running and then returns.
If the process is killed before that, the lease runs out and another claim picks the job up,
as a new attempt.
Every log line of a job carries its IDs (job, subject, correlation), bound while it runs.
For an unexpected error, only its type is logged.
"""

import contextvars
import logging
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self

from sqlalchemy.exc import InterfaceError, OperationalError

from reports_app.domain.entities import Job
from reports_app.domain.ports import JobQueue, UnitOfWork
from reports_app.jobs.handlers import Fatal, JobHandler, Retryable, WorkerContext
from reports_app.jobs.stop_check import JobStopped, StopCheck
from reports_app.observability.logging import bind_log_context, clear_log_context
from reports_app.storage.blob_store import StorageUnavailable

MAX_ATTEMPTS = 3
RETRY_STEP = timedelta(minutes=2)
ATTEMPT_DEADLINE = timedelta(minutes=15)
HEARTBEAT = timedelta(seconds=30)
MAX_ERROR_BACKOFF = 60.0
INTERNAL = "INTERNAL"

# Errors that may pass by themselves: the job is tried again instead of failing.
_TRANSIENT = (StorageUnavailable, OperationalError, InterfaceError)

# The log key for the job's subject, by kind.
SUBJECT_KEY = {"generate_report": "report_id", "analyze_template": "template_version_id"}

log = logging.getLogger(__name__)


class _Heartbeat:
    """Renews a job's lease from a thread for as long as the `with` block runs."""

    def __init__(
        self,
        queue: JobQueue,
        job: Job,
        worker_id: str,
        interval: float,
        deadline: datetime,
        now: Callable[[], datetime],
    ) -> None:
        self._queue, self._job, self._worker_id = queue, job, worker_id
        self._interval, self._deadline, self._now = interval, deadline, now
        self._done = threading.Event()
        # The thread logs with the job's IDs: it runs in a copy of the caller's log context.
        self._thread = threading.Thread(
            target=contextvars.copy_context().run, args=(self._run,), daemon=True
        )

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._done.set()
        self._thread.join()

    def _run(self) -> None:
        while not self._done.wait(self._interval):
            if self._now() >= self._deadline:
                return  # an attempt that overran is left to lose its lease
            try:
                held = self._queue.extend_lease(self._job.id, self._worker_id)
            except Exception as error:  # noqa: BLE001
                log.warning("job_heartbeat_error error_type=%s", type(error).__name__)
                continue  # the next beat may work, and the lease lasts for several beats
            if not held:
                log.warning("job_lease_lost", extra={"event": "job_lease_lost"})
                return


class Worker:
    def __init__(
        self,
        queue: JobQueue,
        handlers: Sequence[JobHandler],
        context: WorkerContext,
        new_uow: Callable[[], UnitOfWork],
        *,
        heartbeat: float = HEARTBEAT.total_seconds(),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        stop_check: StopCheck | None = None,
    ) -> None:
        self._queue = queue
        self._handlers = {handler.kind: handler for handler in handlers}
        self._context = context
        self._new_uow = new_uow
        self._heartbeat = heartbeat  # seconds; tests use milliseconds
        self._now = now
        self._stop_check = stop_check
        self._stopping = threading.Event()

    def stop(self) -> None:
        self._stopping.set()

    def run(self, idle_seconds: float = 2.0, error_backoff: float = 2.0) -> None:
        backoff = error_backoff
        while not self._stopping.is_set():
            try:
                worked = self.run_once()
            except Exception as error:  # noqa: BLE001
                # Such as the database being down. Only the type is logged: it may hold CV text.
                log.warning("worker_loop_error error_type=%s", type(error).__name__)
                self._stopping.wait(backoff)
                backoff = min(backoff * 2, MAX_ERROR_BACKOFF)
                continue
            backoff = error_backoff
            if not worked:
                self._stopping.wait(idle_seconds)

    def run_once(self) -> bool:
        """Runs one due job. False if there was none."""
        job = self._queue.claim(self._context.worker_id, list(self._handlers))
        if job is None:
            return False
        handler = self._handlers[job.kind]
        bind_log_context(
            correlation_id=job.correlation_id,
            job_id=str(job.id),
            **{SUBJECT_KEY[job.kind]: str(job.subject_id)},
        )
        try:
            self._handle(job, handler)
        finally:
            clear_log_context()
        return True

    def _handle(self, job: Job, handler: JobHandler) -> None:
        if job.attempts > MAX_ATTEMPTS:
            # Every earlier attempt ended with no result: the worker crashed and the lease ran out.
            self._give_up(job, handler, INTERNAL)
            return
        log.info("job_started", extra={"event": "job_started"})
        started = time.perf_counter()
        deadline = self._now() + ATTEMPT_DEADLINE
        watch: AbstractContextManager[None] = (
            nullcontext() if self._stop_check is None else self._stop_check.running(job)
        )
        try:
            with (
                _Heartbeat(
                    self._queue,
                    job,
                    self._context.worker_id,
                    self._heartbeat,
                    deadline,
                    self._now,
                ),
                watch,
            ):
                handler.handle(job, self._context)
        except JobStopped:
            # Stopped by a user (or taken over by another worker): nothing to retry, give up or
            # complete. The stop already saved the subject's state.
            log.info("job_stopped", extra={"event": "job_stopped"})
        except Retryable as error:
            self._retry_or_give_up(job, handler, error.code)
        except Fatal as error:
            self._give_up(job, handler, error.code)
        except _TRANSIENT as error:
            log.warning("job_transient_error error_type=%s", type(error).__name__)
            self._retry_or_give_up(job, handler, INTERNAL)
        except Exception as error:  # noqa: BLE001
            # Only the type is logged, never the message or a traceback: they may hold CV text.
            log.warning("job_error error_type=%s", type(error).__name__)
            self._give_up(job, handler, INTERNAL)
        else:
            self._queue.complete(job.id, self._context.worker_id)
            duration_ms = round((time.perf_counter() - started) * 1000)
            log.info("job_done", extra={"event": "job_done", "duration_ms": duration_ms})

    def _retry_or_give_up(self, job: Job, handler: JobHandler, code: str) -> None:
        delay = RETRY_STEP * job.attempts
        if job.attempts >= MAX_ATTEMPTS:
            self._give_up(job, handler, code)
            return
        if self._queue.retry_later(job.id, self._context.worker_id, delay, code):
            log.info("job_retry", extra={"event": "job_retry", "error_code": code})

    def _give_up(self, job: Job, handler: JobHandler, code: str) -> None:
        # One transaction: the job is dead only if its subject is failed too.
        with self._new_uow() as uow:
            if not uow.jobs.mark_dead(job.id, self._context.worker_id, code):
                return
            handler.give_up(uow, job, code)
            uow.commit()
        log.warning("job_dead", extra={"event": "job_dead", "error_code": code})
