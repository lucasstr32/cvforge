"""The interfaces services depend on. Services receive a unit of work and never see the ORM
session. Tests can pass a fake that implements the same protocols."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from types import TracebackType
from typing import Any, Protocol, Self
from uuid import UUID

from reports_app.domain.entities import (
    AccountToken,
    AuditEvent,
    Candidate,
    CvDocument,
    Job,
    Position,
    PositionSummary,
    Report,
    TemplateVersion,
    User,
)


class TemplateVersionRepository(Protocol):
    def add(self, version: TemplateVersion) -> None: ...
    def get(self, id: UUID) -> TemplateVersion | None: ...
    def get_active(self) -> TemplateVersion | None: ...
    def max_number(self) -> int: ...  # 0 when no version has a number yet
    def list_existing(self) -> list[TemplateVersion]:
        """Every version not deleted: the unfinished ones, newest first, then the confirmed ones
        by number, highest first."""
        ...

    def update(self, version: TemplateVersion) -> None:
        """Saves every field except the name and description (see `update_details`)."""
        ...

    def transition(self, id: UUID, from_statuses: Sequence[str], to: str, **values: Any) -> bool:
        """Compare-and-set: sets `to` and `values` (columns of the version) only while the
        status is one of `from_statuses`. False if it was not, or the version is missing. A
        later writer waits for the row lock and then misses, so the first change wins."""
        ...

    def discard(self, id: UUID) -> bool:
        """Marks the version `cancelled` and empties what was read from its file, unless it is in
        use. One write, so it can never remove a version that is put in use at the same time.
        False if it is in use, already cancelled or missing."""
        ...

    def update_details(self, id: UUID, name: str | None, description: str | None) -> bool:
        """Sets the name and the description, and nothing else, on a version that is not
        deleted. One write of these two columns, so it can never overwrite a confirm or a
        finished analysis. False if the version is deleted or missing."""
        ...

    def fail_without_live_job(self) -> int:
        """Fails each version stuck in `analyzing` with no pending or running
        `analyze_template` job, with that job's last error code as the note. Returns how many."""
        ...


class PositionRepository(Protocol):
    def add(self, position: Position) -> None: ...
    def get(self, id: UUID) -> Position | None: ...
    def list(self) -> list[PositionSummary]: ...
    def update(self, position: Position) -> None: ...
    def delete(self, id: UUID) -> bool:
        """Deletes the position with its candidates, CVs and reports. False if it is missing."""
        ...

    def reassign_creator(self, from_email: str, to_email: str) -> int:
        """Gives every position made by `from_email` to `to_email`. Returns how many."""
        ...


class CandidateRepository(Protocol):
    def add(self, candidate: Candidate) -> None: ...
    def get(self, id: UUID) -> Candidate | None: ...
    def list_for_position(self, position_id: UUID) -> list[Candidate]: ...
    def update(self, candidate: Candidate) -> None: ...
    def delete(self, id: UUID) -> bool:
        """Deletes the candidate with their CVs and reports. False if it is missing."""
        ...


class CvDocumentRepository(Protocol):
    def add(self, cv: CvDocument) -> None: ...
    def get(self, id: UUID) -> CvDocument | None: ...
    def get_current(self, candidate_id: UUID) -> CvDocument | None: ...
    def list_for_candidate(self, candidate_id: UUID) -> list[CvDocument]:
        """Every CV of the candidate, current or not."""
        ...

    def list_current_for_position(self, position_id: UUID) -> list[CvDocument]: ...
    def update(self, cv: CvDocument) -> None: ...


class ReportRepository(Protocol):
    def add(self, report: Report) -> None: ...
    def get(self, id: UUID) -> Report | None: ...
    def list_for_position(self, position_id: UUID) -> list[Report]: ...
    def list_for_candidate(self, candidate_id: UUID) -> list[Report]:
        """Oldest first."""
        ...

    def update(self, report: Report) -> None: ...
    def transition(
        self, id: UUID, from_statuses: Sequence[str], to: str, error_code: str | None
    ) -> bool:
        """Compare-and-set: sets `to` (and the error code) only while the status is one of
        `from_statuses`. False if it was not, or the report is missing."""
        ...

    def fail_without_live_job(self) -> int:
        """Fails each report that is not `ready` or `failed` and has no pending or running
        `generate_report` job, with that job's last error code (or INTERNAL). Returns how many."""
        ...


class JobRepository(Protocol):
    def add_if_new(self, job: Job) -> bool:
        """False, and nothing is added, if a job with the same idempotency key exists."""
        ...

    def get(self, id: UUID) -> Job | None: ...

    def mark_dead(self, job_id: UUID, worker_id: str, error_code: str) -> bool:
        """Final: a dead job is never claimed again. Like the queue's changes, it needs the
        lease and returns False, changing nothing, without it. It is here, not in the queue,
        so it can share a transaction with the handler's `give_up`."""
        ...

    def stop(self, kind: str, subject_id: UUID) -> bool:
        """Marks the pending or running jobs of `kind` for the subject dead with the code
        `STOPPED` and clears the lease, so the worker that holds it is no longer the holder.
        False if there was none: the subject may still be waiting, with no live job."""
        ...

    def is_held(self, job_id: UUID, worker_id: str) -> bool:
        """Is the job still running under this worker's lease?"""
        ...

    def lock_held(self, job_id: UUID, worker_id: str) -> bool:
        """Like `is_held`, and the job row stays locked until the transaction ends. A handler
        calls it before saving a result: a stop that comes later waits, and one that came
        earlier makes this False."""
        ...


class JobQueue(Protocol):
    """What the worker does with jobs. Adding a job is `JobRepository.add_if_new`, inside the
    use case's own unit of work. Every change after a claim needs the lease: it returns False,
    and changes nothing, once another worker has reclaimed the job."""

    def claim(self, worker_id: str, kinds: Sequence[str]) -> Job | None: ...
    def complete(self, job_id: UUID, worker_id: str) -> bool: ...
    def retry_later(
        self, job_id: UUID, worker_id: str, delay: timedelta, error_code: str
    ) -> bool: ...
    def extend_lease(self, job_id: UUID, worker_id: str) -> bool:
        """Pushes the lease out again while a long job runs. False once the lease is lost."""
        ...


class AuditRepository(Protocol):
    """Append-only: there is no read, update or delete."""

    def add(self, event: AuditEvent) -> None: ...


class UserRepository(Protocol):
    def add(self, user: User) -> None: ...
    def get(self, id: UUID) -> User | None: ...
    def get_by_email(self, email: str) -> User | None: ...  # `email` already normalised
    def list_all(self) -> list[User]: ...  # oldest first, at most 500
    def has_active_manager(self) -> bool: ...
    def update(self, user: User) -> None: ...
    def lock_active_managers(self) -> list[UUID]:
        """Ids of the active Managers, locked until the transaction ends, so two Managers
        cannot remove each other at once."""
        ...

    def delete(self, id: UUID) -> bool:
        """Deletes the account; its links go with it. False if it is missing."""
        ...


class AccountTokenRepository(Protocol):
    def add(self, token: AccountToken) -> None: ...
    def get_by_hash(self, token_hash: bytes) -> AccountToken | None: ...
    def update(self, token: AccountToken) -> None: ...
    def end_open_links(self, user_id: UUID, at: datetime) -> int:
        """Marks every unused link of the user as used at `at`. Returns how many."""
        ...

    def consume(self, id: UUID, at: datetime) -> bool:
        """Marks the link used at `at` if it is still unused and not expired. True if it was."""
        ...


class UnitOfWork(Protocol):
    """One transaction per use case. Nothing is saved unless `commit()` is called."""

    # Read-only properties, so an implementation may expose a more specific repository type.
    @property
    def template_versions(self) -> TemplateVersionRepository: ...
    @property
    def positions(self) -> PositionRepository: ...
    @property
    def candidates(self) -> CandidateRepository: ...
    @property
    def cv_documents(self) -> CvDocumentRepository: ...
    @property
    def reports(self) -> ReportRepository: ...
    @property
    def jobs(self) -> JobRepository: ...
    @property
    def audit(self) -> AuditRepository: ...
    @property
    def users(self) -> UserRepository: ...
    @property
    def account_tokens(self) -> AccountTokenRepository: ...

    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    def commit(self) -> None: ...
