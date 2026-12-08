"""The worker loop: dispatch by kind, retry, give up, and stop after the current job."""

import logging
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from reports_app.domain.entities import Job
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.jobs.worker import Worker


class FakeQueue:
    """Hands out the jobs it was given, one per claim, and records what the worker did."""

    def __init__(self, jobs: list[Job], holds_lease: bool = True) -> None:
        self.waiting = list(jobs)
        self.holds_lease = holds_lease
        self.calls: list[tuple[str, ...]] = []
        self.claimed_kinds: list[str] = []

    def claim(self, worker_id, kinds):
        self.claimed_kinds = list(kinds)
        return self.waiting.pop(0) if self.waiting else None

    def complete(self, job_id: UUID, worker_id: str) -> bool:
        self.calls.append(("complete",))
        return self.holds_lease

    def retry_later(self, job_id, worker_id, delay: timedelta, error_code: str) -> bool:
        self.calls.append(("retry_later", str(delay), error_code))
        return self.holds_lease

    def mark_dead(self, job_id: UUID, worker_id: str, error_code: str) -> bool:
        self.calls.append(("mark_dead", error_code))
        return self.holds_lease


class FakeHandler:
    kind = "generate_report"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.handled: list[UUID] = []
        self.gave_up: list[tuple[UUID, str]] = []

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        self.handled.append(job.id)
        if self.error:
            raise self.error

    def give_up(self, job: Job, error_code: str) -> None:
        self.gave_up.append((job.id, error_code))


def make_job(attempts: int = 1) -> Job:
    return Job(
        kind="generate_report",
        subject_id=uuid4(),
        idempotency_key=f"generate_report:{uuid4()}",
        state="running",
        attempts=attempts,
    )


def make_worker(queue: FakeQueue, handler: FakeHandler) -> Worker:
    return Worker(queue, [handler], WorkerContext(worker_id="w1"))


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

    make_worker(queue, handler).run_once()

    assert queue.calls == [("mark_dead", "AI_BUSY")]
    assert handler.gave_up == [(job.id, "AI_BUSY")]


def test_a_job_claimed_past_the_last_attempt_is_not_run_and_its_subject_fails() -> None:
    # Three attempts ended with no result (the worker crashed each time), so this is claim four.
    job, handler = make_job(attempts=4), FakeHandler()
    queue = FakeQueue([job])

    assert make_worker(queue, handler).run_once() is True

    assert handler.handled == []
    assert queue.calls == [("mark_dead", "INTERNAL")]
    assert handler.gave_up == [(job.id, "INTERNAL")]


def test_the_last_attempt_still_runs() -> None:
    job, handler = make_job(attempts=3), FakeHandler()
    queue = FakeQueue([job])

    make_worker(queue, handler).run_once()

    assert handler.handled == [job.id]
    assert queue.calls == [("complete",)]


def test_a_fatal_error_marks_the_job_dead_and_the_subject_failed() -> None:
    job, handler = make_job(), FakeHandler(Fatal("NOT_A_CV"))
    queue = FakeQueue([job])

    make_worker(queue, handler).run_once()

    assert queue.calls == [("mark_dead", "NOT_A_CV")]
    assert handler.gave_up == [(job.id, "NOT_A_CV")]


def test_an_unexpected_error_is_final_with_the_internal_code() -> None:
    job, handler = make_job(), FakeHandler(RuntimeError("secret detail"))
    queue = FakeQueue([job])

    make_worker(queue, handler).run_once()

    assert queue.calls == [("mark_dead", "INTERNAL")]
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

    make_worker(queue, handler).run_once()

    assert handler.gave_up == []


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
