"""The worker loop. See docs/error-handling.md (Retries, Idempotent jobs).

It claims one job at a time and gives it to the handler for its kind. What happens next:

- The handler returns: the job is completed.
- `Retryable`: the job goes back to the queue, due again after 2 minutes times the attempt
  number. After 3 attempts it is dead instead.
- `Fatal`, or any other error: the job is dead at once.

An attempt that ends with no result counts too: the worker crashed, the lease ran out and the
job was claimed again. A job claimed after its 3 attempts are used is not run, it is dead.

When a job is dead, the handler marks its subject (the report) as failed. That happens only if
this worker still held the lease, so a worker that was too slow cannot overwrite the result of
the one that took over.

`stop()` is for the SIGTERM handler: the loop finishes the job it is running and then returns.
If the process is killed before that, the lease runs out and another claim picks the job up,
as a new attempt.
Every log line of a job carries its IDs (job, subject, correlation), bound while it runs.
For an unexpected error, only its type is logged.
"""

import logging
import threading
import time
from collections.abc import Sequence
from datetime import timedelta

from reports_app.domain.entities import Job
from reports_app.domain.ports import JobQueue
from reports_app.jobs.handlers import Fatal, JobHandler, Retryable, WorkerContext
from reports_app.observability.logging import bind_log_context, clear_log_context

MAX_ATTEMPTS = 3
RETRY_STEP = timedelta(minutes=2)
INTERNAL = "INTERNAL"

# The log key for the job's subject, by kind.
SUBJECT_KEY = {"generate_report": "report_id", "analyze_template": "template_version_id"}

log = logging.getLogger(__name__)


class Worker:
    def __init__(
        self, queue: JobQueue, handlers: Sequence[JobHandler], context: WorkerContext
    ) -> None:
        self._queue = queue
        self._handlers = {handler.kind: handler for handler in handlers}
        self._context = context
        self._stopping = threading.Event()

    def stop(self) -> None:
        self._stopping.set()

    def run(self, idle_seconds: float = 2.0) -> None:
        while not self._stopping.is_set():
            if not self.run_once():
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
        try:
            handler.handle(job, self._context)
        except Retryable as error:
            self._retry_or_give_up(job, handler, error.code)
        except Fatal as error:
            self._give_up(job, handler, error.code)
        except Exception as error:  # noqa: BLE001
            # Only the type is logged, never the message or a traceback: they may hold CV text.
            log.warning("job_error error_type=%s", type(error).__name__)
            self._give_up(job, handler, INTERNAL)
        else:
            self._queue.complete(job.id, self._context.worker_id)
            duration_ms = round((time.perf_counter() - started) * 1000)
            log.info("job_done", extra={"event": "job_done", "duration_ms": duration_ms})

    def _retry_or_give_up(self, job: Job, handler: JobHandler, code: str) -> None:
        if job.attempts >= MAX_ATTEMPTS:
            self._give_up(job, handler, code)
            return
        delay = RETRY_STEP * job.attempts
        if self._queue.retry_later(job.id, self._context.worker_id, delay, code):
            log.info("job_retry", extra={"event": "job_retry", "error_code": code})

    def _give_up(self, job: Job, handler: JobHandler, code: str) -> None:
        if self._queue.mark_dead(job.id, self._context.worker_id, code):
            handler.give_up(job, code)
            log.warning("job_dead", extra={"event": "job_dead", "error_code": code})
