"""The correlation ID of a request is stored on the job it queues, and the worker logs it."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fakes import FakeStore, add_active_template

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Job, Position
from reports_app.jobs.handlers import WorkerContext
from reports_app.jobs.worker import Worker
from reports_app.observability.logging import (
    bind_log_context,
    clear_log_context,
    configure_logging,
)
from reports_app.services.candidates import CandidateService, CvUpload
from reports_app.storage.local_blob_store import LocalBlobStore

CORRELATION = "6f1c2b8e-1d2a-4c3b-9e8f-0a1b2c3d4e5f"
ACTOR = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))


@pytest.fixture(autouse=True)
def clean_context() -> Iterator[None]:
    yield
    clear_log_context()


def test_an_upload_stores_the_request_id_on_its_job(tmp_path: Path) -> None:
    db = FakeStore()
    add_active_template(db)
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    db.positions[position.id] = position
    bind_log_context(correlation_id=CORRELATION)

    CandidateService(db.new_uow, LocalBlobStore(tmp_path)).add_from_uploads(
        position.id, [CvUpload(io.BytesIO(b"%PDF-1.7 synthetic"), "cv.pdf")], ACTOR
    )

    [job] = db.jobs.values()
    assert job.correlation_id == CORRELATION


def test_a_job_without_a_request_id_has_none() -> None:
    assert Job(kind="k", subject_id=uuid4(), idempotency_key="k").correlation_id is None


class OneJobQueue:
    def __init__(self, job: Job) -> None:
        self.waiting = [job]

    def claim(self, worker_id: str, kinds: object) -> Job | None:
        return self.waiting.pop(0) if self.waiting else None

    def complete(self, job_id: object, worker_id: str) -> bool:
        return True


class LoggingHandler:
    kind = "generate_report"

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        logging.getLogger("a.handler").info("inside the handler")

    def give_up(self, uow: object, job: Job, error_code: str) -> None:
        pass


def run_worker(job: Job) -> list[dict[str, object]]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    configure_logging(stream=stream, service="worker")
    try:
        Worker(
            OneJobQueue(job), [LoggingHandler()], WorkerContext(worker_id="w1"), FakeStore().new_uow
        ).run_once()
    finally:
        root.handlers, root.level = saved_handlers, saved_level
    return [json.loads(text) for text in stream.getvalue().splitlines()]


def test_every_worker_line_of_a_job_carries_its_ids() -> None:
    job = Job(kind="generate_report", subject_id=uuid4(), idempotency_key="k")
    job.correlation_id = CORRELATION

    lines = run_worker(job)

    assert [line["event"] for line in lines] == ["job_started", "inside the handler", "job_done"]
    for line in lines:
        assert line["correlation_id"] == CORRELATION
        assert line["job_id"] == str(job.id)
        assert line["report_id"] == str(job.subject_id)
    assert lines[-1]["duration_ms"] >= 0


def test_a_template_job_logs_the_template_version_id() -> None:
    job = Job(kind="analyze_template", subject_id=uuid4(), idempotency_key="k")
    job.correlation_id = CORRELATION
    handler = LoggingHandler()
    handler.kind = "analyze_template"
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    configure_logging(stream=stream, service="worker")
    try:
        Worker(
            OneJobQueue(job), [handler], WorkerContext(worker_id="w1"), FakeStore().new_uow
        ).run_once()
    finally:
        root.handlers, root.level = saved_handlers, saved_level

    assert json.loads(stream.getvalue().splitlines()[0])["template_version_id"] == str(
        job.subject_id
    )


def test_the_worker_clears_the_context_after_a_job() -> None:
    job = Job(kind="generate_report", subject_id=uuid4(), idempotency_key="k")
    job.correlation_id = CORRELATION
    run_worker(job)

    another = Job(kind="generate_report", subject_id=uuid4(), idempotency_key="k2")
    lines = run_worker(another)
    assert all(line.get("correlation_id") is None for line in lines)
