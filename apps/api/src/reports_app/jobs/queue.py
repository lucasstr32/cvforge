"""The job queue on Postgres.

See docs/architecture.md (why Postgres) and docs/error-handling.md (idempotent jobs).

Jobs are added by the use case that needs them, inside its own unit of work
(`uow.jobs.add_if_new`), so a report and its job are saved together or not at all. This module
is what the worker does with them afterwards:

- `claim` takes one due job and leases it to the worker for two minutes. `FOR UPDATE SKIP
  LOCKED` lets two claimers run at the same time without taking the same job or waiting for each
  other. A job whose lease ran out (its worker crashed) is due again, and the claim counts as a
  new attempt. The worker checks the count: it does not run a job claimed more often than its
  attempt limit, it marks it dead (`jobs/worker.py`).
- `extend_lease` pushes the lease out by two minutes again. The worker calls it every 30
  seconds while a handler runs, so a long job keeps its lease and a crashed worker's job is
  free after two minutes, not after the longest job.
- `complete`, `retry_later` and `extend_lease` change a job only while the caller still holds
  the lease (`locked_by`). If another worker has reclaimed it, nothing changes and they return
  False. Marking a job dead is `JobRepository.mark_dead`, which has the same rule: it runs in
  the handler's unit of work, so the job and its report or template version fail together.

Every call is one short transaction, committed before it returns: a lease is visible to other
workers at once, and no row lock is held while a job runs. Times come from the database clock.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, and_, func, or_, select, update

from reports_app.domain.entities import Job
from reports_app.persistence.models import Job as JobRow

LEASE = timedelta(minutes=2)


class PostgresJobQueue:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def claim(self, worker_id: str, kinds: Sequence[str]) -> Job | None:
        """The next due job of one of `kinds`, now leased to `worker_id`; None if there is none."""
        if not kinds:
            return None
        now = func.now()
        due = (
            select(JobRow.id)
            .where(
                JobRow.kind.in_(kinds),
                or_(
                    and_(JobRow.state == "pending", JobRow.run_after <= now),
                    and_(JobRow.state == "running", JobRow.locked_until < now),  # lease ran out
                ),
            )
            .order_by(JobRow.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        statement = (
            update(JobRow)
            .where(JobRow.id == due)
            .values(
                state="running",
                attempts=JobRow.attempts + 1,
                locked_by=worker_id,
                locked_until=now + LEASE,
            )
            .returning(*JobRow.__table__.columns)
        )
        with self._engine.begin() as connection:
            row = connection.execute(statement).first()
        return None if row is None else Job(**row._mapping)

    def complete(self, job_id: UUID, worker_id: str) -> bool:
        return self._change_if_held(job_id, worker_id, state="done", locked_until=None)

    def retry_later(self, job_id: UUID, worker_id: str, delay: timedelta, error_code: str) -> bool:
        """Back to pending; claimable again once `delay` has passed."""
        return self._change_if_held(
            job_id,
            worker_id,
            state="pending",
            run_after=func.now() + delay,
            locked_by=None,
            locked_until=None,
            last_error_code=error_code,
        )

    def extend_lease(self, job_id: UUID, worker_id: str) -> bool:
        return self._change_if_held(job_id, worker_id, locked_until=func.now() + LEASE)

    def _change_if_held(self, job_id: UUID, worker_id: str, **values: Any) -> bool:
        statement = (
            update(JobRow)
            .where(JobRow.id == job_id, JobRow.state == "running", JobRow.locked_by == worker_id)
            .values(**values)
        )
        with self._engine.begin() as connection:
            return connection.execute(statement).rowcount == 1
