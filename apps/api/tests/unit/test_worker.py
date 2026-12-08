"""The worker loop: dispatch by kind, retry, give up, lease heartbeat, deadline and survival
of storage and database errors, and stop after the current job."""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Any, Self
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import InterfaceError, OperationalError

from reports_app.domain.entities import Job
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.jobs.worker import ATTEMPT_DEADLINE, Worker
from reports_app.storage.blob_store import StorageUnavailable

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
WAIT = 5  # seconds: only reached if a test is about to fail


class FakeQueue:
    """Hands out the jobs it was given, one per claim, and records what the worker did."""

    def __init__(self, jobs: list[Job], holds_lease: bool = True) -> None:
        self.waiting = list(jobs)
        self.holds_lease = holds_lease
        self.calls: list[tuple[str, ...]] = []
        self.claimed_kinds: list[str] = []
        self.claim_errors: list[Exception] = []  # raised by the next claims, one each
        self.extend_error: Exception | None = None
        self.extend_calls = 0
        self.extended = threading.Event()  # set by the first extension

    def claim(self, worker_id, kinds):
        self.claimed_kinds = list(kinds)
        if self.claim_errors:
            raise self.claim_errors.pop(0)
        return self.waiting.pop(0) if self.waiting else None

    def complete(self, job_id: UUID, worker_id: str) -> bool:
        self.calls.append(("complete",))
        return self.holds_lease

    def retry_later(self, job_id, worker_id, delay: timedelta, error_code: str) -> bool:
        self.calls.append(("retry_later", str(delay), error_code))
        return self.holds_lease

    def extend_lease(self, job_id: UUID, worker_id: str) -> bool:
        self.extend_calls += 1
        self.extended.set()
        if self.extend_error:
            raise self.extend_error
        return self.holds_lease


class FakeJobs:
    def __init__(self, db: "FakeDb") -> None:
        self._db = db

    def mark_dead(self, job_id: UUID, worker_id: str, error_code: str) -> bool:
        if self._db.holds_lease:
            self._db.staged.append(error_code)
        return self._db.holds_lease


class FakeDb:
    """What the unit of work saves: a dead job's code is kept only if the unit commits."""

    def __init__(self, holds_lease: bool = True) -> None:
        self.holds_lease = holds_lease
        self.staged: list[str] = []
        self.dead: list[str] = []  # the error codes of the jobs marked dead and committed

    def new_uow(self) -> "FakeUow":
        return FakeUow(self)


class FakeUow:
    def __init__(self, db: FakeDb) -> None:
        self._db = db
        self.jobs = FakeJobs(db)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._db.staged.clear()  # a rollback, or nothing left after a commit

    def commit(self) -> None:
        self._db.dead.extend(self._db.staged)


class FakeHandler:
    kind = "generate_report"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.give_up_error: Exception | None = None
        self.handled: list[UUID] = []
        self.gave_up: list[tuple[UUID, str]] = []

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        self.handled.append(job.id)
        if self.error:
            raise self.error

    def give_up(self, uow: Any, job: Job, error_code: str) -> None:
        if self.give_up_error:
            raise self.give_up_error
        self.gave_up.append((job.id, error_code))


def make_job(attempts: int = 1) -> Job:
    return Job(
        kind="generate_report",
        subject_id=uuid4(),
        idempotency_key=f"generate_report:{uuid4()}",
        state="running",
        attempts=attempts,
        created_at=NOW,
    )


def make_worker(
    queue: FakeQueue,
    handler: FakeHandler,
    db: FakeDb | None = None,
    *,
    heartbeat: float = 60,
    now: Any = lambda: NOW,
) -> Worker:
    db = db or FakeDb(queue.holds_lease)
    return Worker(
        queue, [handler], WorkerContext(worker_id="w1"), db.new_uow, heartbeat=heartbeat, now=now
    )


def run(queue: FakeQueue, handler: FakeHandler, **options: Any) -> FakeDb:
    """Runs one job with a database that holds the lease like the queue does."""
    db = FakeDb(queue.holds_lease)
    make_worker(queue, handler, db, **options).run_once()
    return db


def test_a_handled_job_is_completed() -> None:
    job, handler = make_job(), FakeHandler()
    queue = FakeQueue([job])

    assert make_worker(queue, handler).run_once() is True

    assert handler.handled == [job.id]
    assert queue.calls == [("complete",)]


def test_only_kinds_with_a_handler_are_claimed() -> None:
    queue = FakeQueue([])

    assert make_worker(queue, FakeHandler()).run_once() is False

    assert queue.claimed_kinds == ["generate_report"]


def test_a_retryable_error_requeues_with_a_delay_that_grows_with_the_attempt() -> None:
    handler = FakeHandler(Retryable("AI_BUSY"))
    queue = FakeQueue([make_job(attempts=2)])

    make_worker(queue, handler).run_once()

    assert queue.calls == [("retry_later", "0:04:00", "AI_BUSY")]
    assert handler.gave_up == []


def test_a_retryable_error_on_the_last_attempt_is_final() -> None:
    job, handler = make_job(attempts=3), FakeHandler(Retryable("AI_BUSY"))
    queue = FakeQueue([job])

    db = run(queue, handler)

    assert queue.calls == []
    assert db.dead == ["AI_BUSY"]
    assert handler.gave_up == [(job.id, "AI_BUSY")]


def test_a_job_claimed_past_the_last_attempt_is_not_run_and_its_subject_fails() -> None:
    # Three attempts ended with no result (the worker crashed each time), so this is claim four.
    job, handler = make_job(attempts=4), FakeHandler()
    queue = FakeQueue([job])

    db = run(queue, handler)

    assert handler.handled == []
    assert db.dead == ["INTERNAL"]
    assert handler.gave_up == [(job.id, "INTERNAL")]


def test_the_last_attempt_still_runs() -> None:
    job, handler = make_job(attempts=3), FakeHandler()
    queue = FakeQueue([job])

    make_worker(queue, handler).run_once()

    assert handler.handled == [job.id]
    assert queue.calls == [("complete",)]


def test_a_fatal_error_marks_the_job_dead_and_the_subject_failed() -> None:
    job, handler = make_job(), FakeHandler(Fatal("NOT_A_CV"))

    db = run(FakeQueue([job]), handler)

    assert db.dead == ["NOT_A_CV"]
    assert handler.gave_up == [(job.id, "NOT_A_CV")]


def test_an_unexpected_error_is_final_with_the_internal_code() -> None:
    job, handler = make_job(), FakeHandler(RuntimeError("secret detail"))

    db = run(FakeQueue([job]), handler)

    assert db.dead == ["INTERNAL"]
    assert handler.gave_up == [(job.id, "INTERNAL")]


def test_an_unexpected_error_logs_its_type_and_never_its_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    job, handler = make_job(), FakeHandler(KeyError("secret detail"))

    with caplog.at_level(logging.WARNING):
        make_worker(FakeQueue([job]), handler).run_once()

    assert "error_type=KeyError" in caplog.text
    assert "secret detail" not in caplog.text


def test_a_lost_lease_leaves_the_subject_alone() -> None:
    handler = FakeHandler(Fatal("NOT_A_CV"))
    queue = FakeQueue([make_job()], holds_lease=False)

    db = run(queue, handler)

    assert handler.gave_up == []
    assert db.dead == []


def test_stop_finishes_the_current_job_and_claims_no_more() -> None:
    handler = FakeHandler()
    queue = FakeQueue([make_job(), make_job()])
    worker = make_worker(queue, handler)
    handle = handler.handle

    def handle_then_stop(job: Job, ctx: WorkerContext) -> None:
        handle(job, ctx)
        worker.stop()

    handler.handle = handle_then_stop  # type: ignore[method-assign]

    worker.run(idle_seconds=0)

    assert len(handler.handled) == 1
    assert queue.calls == [("complete",)]
    assert len(queue.waiting) == 1


# The lease heartbeat.


def test_a_long_job_has_its_lease_extended_while_it_runs_and_not_after() -> None:
    queue = FakeQueue([make_job()])
    handler = FakeHandler()

    def slow(job: Job, ctx: WorkerContext) -> None:
        assert queue.extended.wait(WAIT)  # the job runs until the lease was extended

    handler.handle = slow  # type: ignore[method-assign]

    make_worker(queue, handler, heartbeat=0.01).run_once()

    assert queue.extend_calls >= 1
    assert queue.calls == [("complete",)]
    after = queue.extend_calls
    time.sleep(0.1)  # ten heartbeats, if the thread were still running
    assert queue.extend_calls == after


def test_a_job_that_ends_before_the_first_heartbeat_extends_nothing() -> None:
    queue = FakeQueue([make_job()])

    make_worker(queue, FakeHandler(), heartbeat=60).run_once()

    assert queue.extend_calls == 0


def test_a_lost_lease_is_logged_and_extension_stops(caplog: pytest.LogCaptureFixture) -> None:
    queue = FakeQueue([make_job()], holds_lease=False)
    handler = FakeHandler()

    def slow(job: Job, ctx: WorkerContext) -> None:
        assert queue.extended.wait(WAIT)
        time.sleep(0.1)  # ten more heartbeats, if it did not stop

    handler.handle = slow  # type: ignore[method-assign]

    with caplog.at_level(logging.INFO):
        make_worker(queue, handler, heartbeat=0.01).run_once()

    assert queue.extend_calls == 1
    assert "job_lease_lost" in caplog.text


def test_an_error_while_extending_is_logged_by_type_and_the_heartbeat_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    queue = FakeQueue([make_job()])
    queue.extend_error = OperationalError("secret detail", None, Exception("secret detail"))
    handler = FakeHandler()

    def slow(job: Job, ctx: WorkerContext) -> None:
        deadline = time.monotonic() + WAIT
        while queue.extend_calls < 3 and time.monotonic() < deadline:
            time.sleep(0.005)

    handler.handle = slow  # type: ignore[method-assign]

    with caplog.at_level(logging.WARNING):
        make_worker(queue, handler, heartbeat=0.01).run_once()

    assert queue.extend_calls >= 3
    assert queue.calls == [("complete",)]  # the job itself was not affected
    assert "error_type=OperationalError" in caplog.text
    assert "secret detail" not in caplog.text


def test_the_lease_is_not_extended_past_the_deadline() -> None:
    clock = [NOW]
    queue = FakeQueue([make_job()])
    handler = FakeHandler()

    def slow(job: Job, ctx: WorkerContext) -> None:
        clock[0] = (
            NOW + ATTEMPT_DEADLINE + timedelta(seconds=1)
        )  # the attempt is now past its deadline
        time.sleep(0.15)  # many heartbeats, if they were not stopped

    handler.handle = slow  # type: ignore[method-assign]

    make_worker(queue, handler, heartbeat=0.02, now=lambda: clock[0]).run_once()

    assert queue.extend_calls == 0


# Giving up in one transaction.


def test_a_give_up_that_fails_leaves_the_job_alive_and_the_next_claim_gives_it_up() -> None:
    job, handler = make_job(attempts=4), FakeHandler()
    handler.give_up_error = OperationalError("x", None, Exception("x"))
    queue = FakeQueue([job, job])
    db = FakeDb()
    worker = make_worker(queue, handler, db)

    with pytest.raises(OperationalError):
        worker.run_once()

    assert db.dead == []  # the job did not become dead without its report failing
    handler.give_up_error = None
    worker.run_once()  # claimed again once its lease ran out
    assert db.dead == ["INTERNAL"]
    assert handler.gave_up == [(job.id, "INTERNAL")]


# Surviving database errors.


def test_a_claim_that_fails_does_not_end_the_loop(caplog: pytest.LogCaptureFixture) -> None:
    job, handler = make_job(), FakeHandler()
    queue = FakeQueue([job])
    queue.claim_errors = [OperationalError("secret detail", None, Exception("secret detail"))]
    worker = make_worker(queue, handler)
    handle = handler.handle

    def handle_then_stop(job: Job, ctx: WorkerContext) -> None:
        handle(job, ctx)
        worker.stop()

    handler.handle = handle_then_stop  # type: ignore[method-assign]

    with caplog.at_level(logging.WARNING):
        worker.run(idle_seconds=0, error_backoff=0)

    assert handler.handled == [job.id]
    assert "worker_loop_error error_type=OperationalError" in caplog.text
    assert "secret detail" not in caplog.text


def test_stop_ends_the_wait_after_an_error_at_once() -> None:
    queue = FakeQueue([])
    queue.claim_errors = [InterfaceError("x", None, Exception("x"))] * 100
    worker = make_worker(queue, FakeHandler())
    thread = threading.Thread(target=worker.run, kwargs={"error_backoff": 60})
    thread.start()
    deadline = time.monotonic() + WAIT
    while len(queue.claim_errors) == 100 and time.monotonic() < deadline:
        time.sleep(0.005)  # until the first claim failed: the worker now waits 60 s

    worker.stop()
    thread.join(WAIT)

    assert not thread.is_alive()


# Transient storage and database errors.

TRANSIENT = [
    StorageUnavailable(),
    OperationalError("x", None, Exception("x")),
    InterfaceError("x", None, Exception("x")),
]


@pytest.mark.parametrize("error", TRANSIENT, ids=lambda e: type(e).__name__)
def test_a_transient_error_is_retried_later_not_failed(error: Exception) -> None:
    handler = FakeHandler(error)
    queue = FakeQueue([make_job(attempts=1)])

    db = run(queue, handler)

    assert queue.calls == [("retry_later", "0:02:00", "INTERNAL")]
    assert db.dead == []
    assert handler.gave_up == []


@pytest.mark.parametrize("error", TRANSIENT, ids=lambda e: type(e).__name__)
def test_a_transient_error_on_the_last_attempt_is_final_with_internal(error: Exception) -> None:
    job, handler = make_job(attempts=3), FakeHandler(error)

    db = run(FakeQueue([job]), handler)

    assert db.dead == ["INTERNAL"]
    assert handler.gave_up == [(job.id, "INTERNAL")]


def test_a_transient_error_logs_its_type_and_never_its_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    handler = FakeHandler(OperationalError("secret detail", None, Exception("secret detail")))

    with caplog.at_level(logging.INFO):
        make_worker(FakeQueue([make_job()]), handler).run_once()

    assert "error_type=OperationalError" in caplog.text
    assert "secret detail" not in caplog.text


# Time in the queue does not count.


def test_a_job_that_waited_long_in_the_queue_still_runs() -> None:
    job, handler = make_job(), FakeHandler()
    job.created_at = NOW - timedelta(days=2)
    queue = FakeQueue([job])

    run(queue, handler)

    assert handler.handled == [job.id]
    assert queue.calls == [("complete",)]


def test_a_retry_is_kept_however_old_the_job_is() -> None:
    job, handler = make_job(attempts=2), FakeHandler(Retryable("AI_BUSY"))
    job.created_at = NOW - timedelta(days=2)
    queue = FakeQueue([job])

    db = run(queue, handler)

    assert queue.calls == [("retry_later", "0:04:00", "AI_BUSY")]
    assert db.dead == []
