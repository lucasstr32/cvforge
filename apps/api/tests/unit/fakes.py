"""In-memory stand-ins for the unit of work, so API and service tests need no database.

Only what the tests use is here. Like the real unit of work, nothing is stored unless
`commit()` is called, and an exception inside the block stores nothing.
"""

import io
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, BinaryIO, Self
from uuid import UUID

from fastapi import FastAPI

from reports_app.auth.guard import TokenValidator
from reports_app.domain.entities import (
    AccountToken,
    AuditEvent,
    Job,
    Position,
    PositionSummary,
    TemplateVersion,
    User,
)
from reports_app.main import create_app
from reports_app.services.accounts import AccountService, AccountSettings

IN_PROGRESS = ("queued", "reading_cv", "extracting", "rendering")


class FakeRepository:
    """Rows by id. `add` waits for the commit."""

    def __init__(self, saved: dict[UUID, Any]) -> None:
        self._saved = saved
        self.pending: list[Any] = []

    def add(self, row: Any) -> None:
        self.pending.append(row)

    def get(self, id: UUID) -> Any:
        return self._saved.get(id)

    def update(self, row: Any) -> None:
        self.pending.append(row)  # saved at commit, like `add`

    def commit(self) -> None:
        for row in self.pending:
            self._saved[row.id] = row
        self.pending.clear()


def live_job_exists(jobs: dict[UUID, Job], kind: str, subject_id: UUID) -> bool:
    return any(
        j.kind == kind and j.subject_id == subject_id and j.state in ("pending", "running")
        for j in jobs.values()
    )


def newest_error_code(jobs: dict[UUID, Job], kind: str, subject_id: UUID) -> str:
    """The last error code of the newest job of the subject (the last one saved), or INTERNAL."""
    mine = [j for j in jobs.values() if j.kind == kind and j.subject_id == subject_id]
    return (mine[-1].last_error_code if mine else None) or "INTERNAL"


class FakeTemplateVersions(FakeRepository):
    def __init__(self, saved: dict[UUID, Any], jobs: dict[UUID, Job] | None = None) -> None:
        super().__init__(saved)
        self._jobs = jobs if jobs is not None else {}

    def fail_without_live_job(self) -> int:
        stuck = [
            v
            for v in self._saved.values()
            if v.status == "analyzing" and not live_job_exists(self._jobs, "analyze_template", v.id)
        ]
        for version in stuck:
            version.status = "failed"
            version.note = newest_error_code(self._jobs, "analyze_template", version.id)
        return len(stuck)

    def get_active(self) -> TemplateVersion | None:
        return next((v for v in self._saved.values() if v.is_active), None)

    def max_number(self) -> int:
        return max((v.number for v in self._saved.values() if v.number is not None), default=0)

    def list_existing(self) -> list[TemplateVersion]:
        existing = [v for v in self._saved.values() if v.status != "cancelled"]
        oldest = datetime.min.replace(tzinfo=UTC)
        existing.sort(key=lambda v: v.created_at or oldest, reverse=True)
        return sorted(
            existing, key=lambda v: float("inf") if v.number is None else v.number, reverse=True
        )

    def discard(self, id: UUID) -> bool:
        version = self._saved.get(id)
        if version is None or version.status == "cancelled" or version.is_active:
            return False
        version.status = "cancelled"
        version.template_map = version.extraction_schema = version.analysis_warnings = None
        version.name = version.description = None
        return True

    def update_details(self, id: UUID, name: str | None, description: str | None) -> bool:
        version = self._saved.get(id)
        if version is None or version.status == "cancelled":
            return False
        version.name, version.description = name, description
        return True

    def transition(self, id: UUID, from_statuses: Any, to: str, **values: Any) -> bool:
        version = self._saved.get(id)
        if version is None or version.status not in from_statuses:
            return False
        version.status = to
        for name, value in values.items():
            setattr(version, name, value)
        return True


class FakeCandidates(FakeRepository):
    def __init__(self, saved: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self.deleted: list[UUID] = []  # applied, with the cascade, at commit

    def delete(self, id: UUID) -> bool:
        if id not in self._saved:
            return False
        self.deleted.append(id)
        return True

    def list_for_position(self, position_id: UUID) -> list[Any]:
        return [c for c in self._saved.values() if c.position_id == position_id]


class FakeCvDocuments(FakeRepository):
    def __init__(self, saved: dict[UUID, Any], candidates: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self._candidates = candidates

    def list_for_candidate(self, candidate_id: UUID) -> list[Any]:
        return [c for c in self._saved.values() if c.candidate_id == candidate_id]

    def get_current(self, candidate_id: UUID) -> Any:
        return next(
            (c for c in self._saved.values() if c.candidate_id == candidate_id and c.is_current),
            None,
        )

    def list_current_for_position(self, position_id: UUID) -> list[Any]:
        return [
            cv
            for cv in self._saved.values()
            if cv.is_current and self._candidates[cv.candidate_id].position_id == position_id
        ]


class FakeReports(FakeRepository):
    def __init__(
        self,
        saved: dict[UUID, Any],
        candidates: dict[UUID, Any],
        jobs: dict[UUID, Job] | None = None,
    ) -> None:
        super().__init__(saved)
        self._candidates = candidates
        self._jobs = jobs if jobs is not None else {}

    def fail_without_live_job(self) -> int:
        stuck = [
            r
            for r in self._saved.values()
            if r.status not in ("ready", "failed")
            and not live_job_exists(self._jobs, "generate_report", r.id)
        ]
        for report in stuck:
            report.status = "failed"
            report.error_code = newest_error_code(self._jobs, "generate_report", report.id)
        return len(stuck)

    def list_for_position(self, position_id: UUID) -> list[Any]:
        return [  # in the order they were saved, like the real one orders by creation time
            r
            for r in self._saved.values()
            if self._candidates[r.candidate_id].position_id == position_id
        ]

    def list_for_candidate(self, candidate_id: UUID) -> list[Any]:
        return [r for r in self._saved.values() if r.candidate_id == candidate_id]

    def commit(self) -> None:
        # Like the database index `one_working_report_per_candidate`.
        working = {r.candidate_id for r in self._saved.values() if r.status in IN_PROGRESS}
        for report in self.pending:
            if report.status in IN_PROGRESS and report.id not in self._saved:
                if report.candidate_id in working:
                    self.pending.clear()
                    raise RuntimeError("one_working_report_per_candidate")
                working.add(report.candidate_id)
        super().commit()

    def transition(self, id: UUID, from_statuses: Any, to: str, error_code: str | None) -> bool:
        report = self._saved.get(id)
        if report is None or report.status not in from_statuses:
            return False
        report.status, report.error_code = to, error_code
        return True


class FakePositions(FakeRepository):
    def __init__(self, saved: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self.deleted: list[UUID] = []  # applied, with the cascade, at commit
        self.reassigned: list[tuple[str, str]] = []  # applied at commit

    def delete(self, id: UUID) -> bool:
        if id not in self._saved:
            return False
        self.deleted.append(id)
        return True

    def reassign_creator(self, from_email: str, to_email: str) -> int:
        count = sum(1 for p in self._saved.values() if p.created_by_email == from_email)
        self.reassigned.append((from_email, to_email))
        return count

    def commit(self) -> None:
        for from_email, to_email in self.reassigned:
            for position in self._saved.values():
                if position.created_by_email == from_email:
                    position.created_by_email = to_email
        self.reassigned.clear()
        super().commit()

    def list(self) -> list[PositionSummary]:
        return [
            PositionSummary(p.id, p.job_title, p.hiring_company, datetime.now(UTC))
            for p in self._saved.values()
        ]


class FakeJobs(FakeRepository):
    def __init__(self, saved: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self.stops: list[tuple[str, UUID]] = []  # applied at commit, like the other writes

    def stop(self, kind: str, subject_id: UUID) -> bool:
        self.stops.append((kind, subject_id))
        return live_job_exists(self._saved, kind, subject_id)

    def is_held(self, job_id: UUID, worker_id: str) -> bool:
        job = self._saved.get(job_id)
        return job is not None and job.state == "running" and job.locked_by == worker_id

    def lock_held(self, job_id: UUID, worker_id: str) -> bool:
        return self.is_held(job_id, worker_id)

    def commit(self) -> None:
        for kind, subject_id in self.stops:
            for job in self._saved.values():
                live = job.state in ("pending", "running")
                if live and job.kind == kind and job.subject_id == subject_id:
                    job.state, job.locked_by, job.last_error_code = "dead", None, "STOPPED"
        self.stops.clear()
        super().commit()

    def add_if_new(self, job: Job) -> bool:
        if any(j.idempotency_key == job.idempotency_key for j in self._saved.values()):
            return False
        self.add(job)
        return True


class FakeUsers(FakeRepository):
    def __init__(self, saved: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self.deleted: list[UUID] = []  # applied, with the links, at commit

    def lock_active_managers(self) -> list[UUID]:
        return [u.id for u in self._saved.values() if u.role == "Manager" and u.status == "active"]

    def delete(self, id: UUID) -> bool:
        if id not in self._saved:
            return False
        self.deleted.append(id)
        return True

    def get_by_email(self, email: str) -> User | None:
        return next((u for u in self._saved.values() if u.email == email), None)

    def list_all(self) -> list[User]:
        return list(self._saved.values())  # insertion order stands in for created_at

    def has_active_manager(self) -> bool:
        return any(u.role == "Manager" and u.status == "active" for u in self._saved.values())


class FakeAccountTokens(FakeRepository):
    def __init__(self, saved: dict[UUID, Any]) -> None:
        super().__init__(saved)
        self.ended: list[tuple[UUID, datetime]] = []  # applied at commit, like the rows
        self.consumed: list[tuple[UUID, datetime]] = []

    def get_by_hash(self, token_hash: bytes) -> AccountToken | None:
        return next((t for t in self._saved.values() if t.token_hash == token_hash), None)

    def end_open_links(self, user_id: UUID, at: datetime) -> int:
        self.ended.append((user_id, at))
        return sum(1 for t in self._saved.values() if t.user_id == user_id and t.used_at is None)

    def consume(self, id: UUID, at: datetime) -> bool:
        # Reads the saved rows, which is what the database shows once another request has
        # committed. Nothing is applied until the commit.
        row = self._saved.get(id)
        if row is None or row.used_at is not None or row.expires_at <= at:
            return False
        if any(consumed_id == id for consumed_id, _ in self.consumed):
            return False
        self.consumed.append((id, at))
        return True

    def commit(self) -> None:
        for id, at in self.consumed:
            self._saved[id].used_at = at
        self.consumed.clear()
        for user_id, at in self.ended:
            for token in self._saved.values():
                if token.user_id == user_id and token.used_at is None:
                    token.used_at = at
        self.ended.clear()
        super().commit()


def add_active_template(store: "FakeStore") -> TemplateVersion:
    """A confirmed template in use, so uploads are accepted."""
    version = TemplateVersion(
        uploaded_by="m", blob_key="templates/t.docx", sha256="s", status="confirmed", is_active=True
    )
    store.template_versions[version.id] = version
    return version


class FakeAudit:
    """The audit log: events are kept only after the commit."""

    def __init__(self, saved: list[AuditEvent]) -> None:
        self._saved = saved
        self.pending: list[AuditEvent] = []

    def add(self, event: AuditEvent) -> None:
        self.pending.append(event)

    def commit(self) -> None:
        self._saved.extend(self.pending)
        self.pending.clear()


class FakeStore:
    """One shared set of saved rows. `new_uow` is what the app receives."""

    def __init__(self) -> None:
        self.template_versions: dict[UUID, TemplateVersion] = {}
        self.positions: dict[UUID, Position] = {}
        self.candidates: dict[UUID, Any] = {}
        self.cv_documents: dict[UUID, Any] = {}
        self.reports: dict[UUID, Any] = {}
        self.jobs: dict[UUID, Job] = {}
        self.audit_events: list[AuditEvent] = []
        self.users: dict[UUID, User] = {}
        self.account_tokens: dict[UUID, AccountToken] = {}
        self.fail_commit = False  # a test sets this to simulate a database failure

    def new_uow(self) -> "FakeUnitOfWork":
        return FakeUnitOfWork(self)


class FakeUnitOfWork:
    def __init__(self, store: FakeStore) -> None:
        self._store = store
        self.template_versions = FakeTemplateVersions(store.template_versions, store.jobs)
        self.positions = FakePositions(store.positions)
        self.candidates = FakeCandidates(store.candidates)
        self.cv_documents = FakeCvDocuments(store.cv_documents, store.candidates)
        self.reports = FakeReports(store.reports, store.candidates, store.jobs)
        self.jobs = FakeJobs(store.jobs)
        self.audit = FakeAudit(store.audit_events)
        self.users = FakeUsers(store.users)
        self.account_tokens = FakeAccountTokens(store.account_tokens)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        if self._store.fail_commit:
            raise RuntimeError("database down")
        for repository in (
            self.template_versions,
            self.positions,
            self.candidates,
            self.cv_documents,
            self.reports,
            self.users,
            self.account_tokens,
        ):
            repository.commit()
        self.jobs.commit()
        self.audit.commit()
        self._cascade_deletes()

    def _cascade_deletes(self) -> None:
        """What the database does when a candidate, a position or an account is deleted."""
        gone = set(self.candidates.deleted)
        self.candidates.deleted.clear()
        for position_id in self.positions.deleted:
            gone |= {c.id for c in self._store.candidates.values() if c.position_id == position_id}
            self._store.positions.pop(position_id, None)
        self.positions.deleted.clear()
        for user_id in self.users.deleted:  # the links go with the account
            self._store.users.pop(user_id, None)
            for token_id in [
                i for i, t in self._store.account_tokens.items() if t.user_id == user_id
            ]:
                del self._store.account_tokens[token_id]
        self.users.deleted.clear()
        for id in gone:
            self._store.candidates.pop(id, None)
        for rows in (self._store.cv_documents, self._store.reports):
            for id in [i for i, row in rows.items() if row.candidate_id in gone]:
                del rows[id]


class InMemoryBlobStore:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}

    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        self.blobs[key] = data.read()

    def open(self, key: str) -> io.BytesIO:
        return io.BytesIO(self.blobs[key])

    def delete(self, key: str) -> None:
        self.blobs.pop(key, None)


TEST_TOKEN_SECRET = "t" * 40
TEST_SETUP_CODE = "c" * 40


class RecordingMailer:
    """Keeps every email instead of sending it."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


def make_app(
    validator: TokenValidator,
    db: FakeStore | None = None,
    blobs: InMemoryBlobStore | None = None,
    *,
    enable_docs: bool = True,
    mailer: RecordingMailer | None = None,
) -> FastAPI:
    """The real app, on in-memory rows and blobs, with emails kept in `mailer`."""
    db = db or FakeStore()
    settings = AccountSettings(TEST_TOKEN_SECRET, TEST_SETUP_CODE, "https://reports.example.test")
    return create_app(
        validator,
        new_uow=db.new_uow,
        store=blobs or InMemoryBlobStore(),
        enable_docs=enable_docs,
        accounts=AccountService(db.new_uow, mailer or RecordingMailer(), settings),
    )
