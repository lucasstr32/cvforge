"""The Postgres job queue against a real database: claims, leases, retries and the lease fence.

Every test starts from an empty jobs table. Times are moved with SQL on the database clock,
never with sleeps, so the tests are fast and do not depend on the test machine's clock.
"""

import threading
from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from reports_app.domain.entities import Job
from reports_app.jobs.queue import PostgresJobQueue
from reports_app.persistence.uow import SqlUnitOfWork

pytestmark = pytest.mark.integration

KIND = "generate_report"


@pytest.fixture
def queue(migrated_schema: Engine, app_engine: Engine) -> PostgresJobQueue:
    with migrated_schema.begin() as connection:
        connection.execute(text("TRUNCATE jobs"))
    return PostgresJobQueue(app_engine)


@pytest.fixture
def add_job(app_engine: Engine) -> Callable[..., UUID]:
    def add(kind: str = KIND) -> UUID:
        subject = uuid4()
        job = Job(kind=kind, subject_id=subject, idempotency_key=f"{kind}:{subject}")
        with SqlUnitOfWork(app_engine) as uow:
            uow.jobs.add_if_new(job)
            uow.commit()
        return job.id

    return add


def move_into_past(engine: Engine, job_id: UUID, column: str) -> None:
    """Sets `run_after` or `locked_until` just before the database's now."""
    assert column in ("run_after", "locked_until")
    with engine.begin() as connection:
        connection.execute(
            text(f"UPDATE jobs SET {column} = now() - interval '1 second' WHERE id = :id"),
            {"id": job_id},
        )


def get_job(engine: Engine, job_id: UUID) -> Job:
    with SqlUnitOfWork(engine) as uow:
        job = uow.jobs.get(job_id)
    assert job is not None
    return job


def test_a_claim_takes_a_due_job_and_leases_it(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()

    claimed = queue.claim("worker-1", [KIND])

    assert claimed is not None
    assert claimed.id == job_id
    assert claimed.state == "running"
    assert claimed.attempts == 1
    assert claimed.locked_by == "worker-1"
    assert claimed.locked_until is not None
    assert claimed.run_after is not None
    # The lease is about two minutes from the database's now.
    assert timedelta(minutes=1) < claimed.locked_until - claimed.run_after
    assert claimed.locked_until - claimed.run_after < timedelta(minutes=3)
    assert queue.claim("worker-2", [KIND]) is None


def test_an_empty_queue_and_an_empty_kind_list_claim_nothing(
    queue: PostgresJobQueue, add_job: Callable[..., UUID]
) -> None:
    assert queue.claim("worker-1", [KIND]) is None
    add_job()
    assert queue.claim("worker-1", []) is None


def test_only_the_requested_kinds_are_claimed(
    queue: PostgresJobQueue, add_job: Callable[..., UUID]
) -> None:
    template_job = add_job("analyze_template")

    assert queue.claim("worker-1", [KIND]) is None
    claimed = queue.claim("worker-1", ["analyze_template"])
    assert claimed is not None
    assert claimed.id == template_job


def test_a_row_locked_by_another_transaction_is_skipped_not_waited_for(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    first, second = add_job(), add_job()
    move_into_past(app_engine, first, "run_after")

    with app_engine.connect() as other:
        # Another claimer is half-way through taking the first job.
        other.execute(text("SELECT id FROM jobs WHERE id = :id FOR UPDATE"), {"id": first})
        claimed = queue.claim("worker-1", [KIND])
        other.rollback()

    assert claimed is not None
    assert claimed.id == second


def test_two_workers_claiming_at_once_never_get_the_same_job(
    queue: PostgresJobQueue, add_job: Callable[..., UUID]
) -> None:
    job_ids = {add_job() for _ in range(20)}
    claimed: dict[str, list[UUID]] = {"worker-1": [], "worker-2": []}
    start = threading.Barrier(2)

    def drain(worker_id: str) -> None:
        start.wait()
        while (job := queue.claim(worker_id, [KIND])) is not None:
            claimed[worker_id].append(job.id)

    threads = [threading.Thread(target=drain, args=(w,)) for w in claimed]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    everything = claimed["worker-1"] + claimed["worker-2"]
    assert len(everything) == len(set(everything))  # no job twice
    assert set(everything) == job_ids  # and none left behind


def test_an_expired_lease_is_reclaimed_and_counts_as_an_attempt(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None
    assert queue.claim("worker-2", [KIND]) is None  # the lease still holds

    # worker-1 crashed: its lease runs out.
    move_into_past(app_engine, job_id, "locked_until")
    reclaimed = queue.claim("worker-2", [KIND])

    assert reclaimed is not None
    assert reclaimed.id == job_id
    assert reclaimed.attempts == 2
    assert reclaimed.locked_by == "worker-2"


def test_a_worker_that_lost_its_lease_cannot_finish_the_job(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None
    move_into_past(app_engine, job_id, "locked_until")
    assert queue.claim("worker-2", [KIND]) is not None

    assert queue.complete(job_id, "worker-1") is False
    assert queue.retry_later(job_id, "worker-1", timedelta(seconds=30), "AI_BUSY") is False
    assert queue.extend_lease(job_id, "worker-1") is False
    job = get_job(app_engine, job_id)
    assert job.state == "running"
    assert job.locked_by == "worker-2"


def test_complete_finishes_the_job(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None

    assert queue.complete(job_id, "worker-1") is True

    job = get_job(app_engine, job_id)
    assert job.state == "done"
    assert job.locked_until is None
    assert queue.complete(job_id, "worker-1") is False  # only once
    assert queue.claim("worker-1", [KIND]) is None


def test_retry_later_waits_until_run_after(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None

    assert queue.retry_later(job_id, "worker-1", timedelta(minutes=10), "AI_BUSY") is True

    job = get_job(app_engine, job_id)
    assert job.state == "pending"
    assert job.locked_by is None
    assert job.locked_until is None
    assert job.last_error_code == "AI_BUSY"
    assert queue.claim("worker-1", [KIND]) is None  # not due yet

    move_into_past(app_engine, job_id, "run_after")
    again = queue.claim("worker-1", [KIND])
    assert again is not None
    assert again.attempts == 2


def test_the_holder_extends_the_lease_and_nobody_else_can(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    claimed = queue.claim("worker-1", [KIND])
    assert claimed is not None and claimed.locked_until is not None
    with app_engine.begin() as connection:  # the lease is nearly over
        connection.execute(
            text("UPDATE jobs SET locked_until = now() + interval '5 seconds' WHERE id = :id"),
            {"id": job_id},
        )

    assert queue.extend_lease(job_id, "worker-2") is False
    assert get_job(app_engine, job_id).locked_until < claimed.locked_until  # type: ignore[operator]
    assert queue.extend_lease(job_id, "worker-1") is True

    extended = get_job(app_engine, job_id)
    assert extended.locked_until is not None
    assert extended.locked_until > claimed.locked_until - timedelta(seconds=5)
    assert extended.state == "running"
    assert queue.claim("worker-2", [KIND]) is None  # still leased


def test_an_extended_lease_keeps_the_job_from_being_reclaimed(
    queue: PostgresJobQueue, add_job: Callable[..., UUID], app_engine: Engine
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None
    move_into_past(app_engine, job_id, "locked_until")  # the lease ran out...

    assert queue.extend_lease(job_id, "worker-1") is True  # ...but its holder renewed in time
    assert queue.claim("worker-2", [KIND]) is None


def test_a_finished_job_cannot_be_extended(
    queue: PostgresJobQueue, add_job: Callable[..., UUID]
) -> None:
    job_id = add_job()
    assert queue.claim("worker-1", [KIND]) is not None
    assert queue.complete(job_id, "worker-1") is True

    assert queue.extend_lease(job_id, "worker-1") is False
