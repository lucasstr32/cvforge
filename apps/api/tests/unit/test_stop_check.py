"""Stopping running work: StopCheck, the worker's quiet end, and stops during model calls."""

import logging
from typing import Any
from uuid import uuid4

import pytest
from fakes import FakeStore
from test_worker import FakeDb, FakeHandler, FakeQueue

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Job, TemplateVersion
from reports_app.jobs.handlers import WorkerContext
from reports_app.jobs.stop_check import JobStopped, StopCheck
from reports_app.jobs.worker import Worker
from reports_app.services.templates import TemplateService
from reports_core.llm.errors import LlmError
from reports_core.llm.gateway import ResilientGateway
from reports_core.llm.retry import RetryPolicy
from reports_core.llm.token_budget import TokenBudget
from reports_core.llm.types import LlmResult, TextPart, Usage

MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))
RESULT = LlmResult(data={}, usage=Usage(1, 1, 2), request_id="r")
REQUEST: dict[str, Any] = {
    "instructions": "x",
    "inputs": [TextPart("y")],
    "schema": {},
    "schema_name": "s",
    "max_output_tokens": 10,
}


def running_job(db: FakeStore, subject: Any = None, worker: str = "w1") -> Job:
    job = Job("analyze_template", subject or uuid4(), f"k{uuid4()}")
    job.state, job.locked_by = "running", worker
    db.jobs[job.id] = job
    return job


def test_the_check_passes_while_this_worker_holds_the_lease() -> None:
    db = FakeStore()
    check = StopCheck(db.new_uow, "w1")

    with check.running(running_job(db)):
        check.check()  # no error


def test_the_check_raises_once_the_job_was_stopped() -> None:
    db = FakeStore()
    version = TemplateVersion("oid-m", "templates/t.docx", "s")
    db.template_versions[version.id] = version
    job = running_job(db, version.id)
    check = StopCheck(db.new_uow, "w1")

    TemplateService(db.new_uow, None).stop(version.id, MANAGER)  # type: ignore[arg-type]

    with check.running(job), pytest.raises(JobStopped):
        check.check()


def test_the_check_raises_when_another_worker_holds_the_lease() -> None:
    db = FakeStore()
    job = running_job(db, worker="w2")  # reclaimed by another worker: ending quietly is right

    check = StopCheck(db.new_uow, "w1")
    with check.running(job), pytest.raises(JobStopped):
        check.check()


def test_outside_a_job_the_check_does_nothing() -> None:
    db = FakeStore()
    check = StopCheck(db.new_uow, "w1")
    job = running_job(db, worker="w2")

    check.check()  # no current job
    with check.running(job):
        pass
    check.check()  # the job is cleared after the block


def test_the_current_job_is_cleared_even_when_the_block_fails() -> None:
    db = FakeStore()
    check = StopCheck(db.new_uow, "w1")
    job = running_job(db, worker="w2")

    with pytest.raises(RuntimeError), check.running(job):
        raise RuntimeError

    check.check()  # would raise JobStopped if the job were still set


# The worker.


def stopping_worker(error: Exception) -> tuple[Worker, FakeQueue, FakeHandler, FakeDb]:
    handler = FakeHandler(error)
    job = Job("generate_report", uuid4(), "k", state="running", attempts=1)
    queue, db = FakeQueue([job]), FakeDb()
    worker = Worker(queue, [handler], WorkerContext(worker_id="w1"), db.new_uow, stop_check=None)
    return worker, queue, handler, db


def test_a_stopped_job_ends_with_no_retry_no_give_up_and_no_completion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    worker, queue, handler, db = stopping_worker(JobStopped())

    with caplog.at_level(logging.INFO):
        assert worker.run_once() is True

    assert queue.calls == []  # not completed, not retried
    assert handler.gave_up == [] and db.dead == []
    assert "job_stopped" in caplog.text
    assert "job_done" not in caplog.text and "job_dead" not in caplog.text


def test_the_worker_sets_the_current_job_around_the_handler_and_clears_it() -> None:
    store = FakeStore()
    job = running_job(store)
    seen: list[bool] = []
    check = StopCheck(store.new_uow, "w1")
    handler = FakeHandler()
    handler.kind = "analyze_template"

    def handle(job: Job, ctx: WorkerContext) -> None:
        check.check()  # held: passes
        store.jobs[job.id].locked_by = "w2"  # the lease is taken over mid-job
        try:
            check.check()
        except JobStopped:
            seen.append(True)
            raise

    handler.handle = handle  # type: ignore[method-assign]
    queue, db = FakeQueue([job]), FakeDb()
    worker = Worker(queue, [handler], WorkerContext(worker_id="w1"), db.new_uow, stop_check=check)

    worker.run_once()

    assert seen == [True] and queue.calls == []
    check.check()  # cleared after the job: nothing to raise


# Stopping while the model is busy.


def test_stop_during_a_retry_wait_makes_no_further_model_call() -> None:
    db = FakeStore()
    version = TemplateVersion("oid-m", "templates/t.docx", "s")
    db.template_versions[version.id] = version
    job = running_job(db, version.id)
    check = StopCheck(db.new_uow, "w1")
    service = TemplateService(db.new_uow, None)  # type: ignore[arg-type]

    class Busy:
        calls = 0

        def structured(self, **_: Any) -> LlmResult:
            self.calls += 1
            raise LlmError("AI_BUSY", status=429, retry_after=1.0)

    model = Busy()
    gateway = ResilientGateway(
        model,  # type: ignore[arg-type]
        TokenBudget(1_000),
        RetryPolicy(),
        sleep=lambda _: service.stop(version.id, MANAGER),  # the user clicks Stop during the wait
        before_call=check.check,
    )

    with check.running(job), pytest.raises(JobStopped):
        gateway.structured(**REQUEST)

    assert model.calls == 1  # the call before the wait; none after it
    assert (version.status, version.note) == ("failed", "STOPPED")
