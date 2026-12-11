"""SQL repositories. They map between domain dataclasses and ORM rows and nothing else: no
business rules, no commits (the unit of work commits).

Mapping rule: a dataclass and its table share field names. On insert, a `None` field is left
out so the column default applies (server timestamps, status defaults). On update every field
is written as loaded, except those in `not_updated`. So where another user can change a row at
the same time, take its lock first (`transition`) and load it after.
"""

from collections.abc import Sequence
from dataclasses import asdict, fields, is_dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, exists, func, null, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from reports_app.domain import entities
from reports_app.persistence import models


def _live_job(kind: str, subject: Any) -> Any:
    """A pending or running job of `kind` for `subject` (a table's id column)."""
    return exists().where(
        models.Job.kind == kind,
        models.Job.subject_id == subject,
        models.Job.state.in_(("pending", "running")),
    )


def _last_error_code(kind: str, subject: Any) -> Any:
    """The error code of the newest job of `kind` for `subject`, or INTERNAL if it has none."""
    newest = (
        select(models.Job.last_error_code)
        .where(models.Job.kind == kind, models.Job.subject_id == subject)
        .order_by(models.Job.created_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    return func.coalesce(newest, "INTERNAL")


def _to_entity[E](entity_cls: type[E], row: Any) -> E:
    return entity_cls(**{f.name: getattr(row, f.name) for f in fields(entity_cls)})  # type: ignore[arg-type]


def _insert_values(entity: Any) -> dict[str, Any]:
    # Not asdict(): it would copy the nested JSON values for nothing.
    assert is_dataclass(entity)
    values = {f.name: getattr(entity, f.name) for f in fields(entity)}
    return {name: value for name, value in values.items() if value is not None}


class _SqlRepository[E]:
    """The mechanics every repository shares. Each subclass exposes only its own methods."""

    row_cls: type[Any]
    entity_cls: type[E]
    not_updated: frozenset[str] = frozenset({"id", "created_at"})

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, entity: E) -> None:
        self._session.add(self.row_cls(**_insert_values(entity)))
        self._session.flush()

    def get(self, id: UUID) -> E | None:
        row = self._session.get(self.row_cls, id)
        return None if row is None else _to_entity(self.entity_cls, row)

    def update(self, entity: E) -> None:
        row = self._session.get(self.row_cls, getattr(entity, "id"))  # noqa: B009
        if row is None:
            raise LookupError(f"{self.row_cls.__name__} to update was not found")
        for name, value in asdict(entity).items():  # type: ignore[call-overload]
            if name not in self.not_updated:
                setattr(row, name, value)
        self._session.flush()


class SqlTemplateVersionRepository(_SqlRepository[entities.TemplateVersion]):
    row_cls = models.TemplateVersion
    entity_cls = entities.TemplateVersion
    # Only `update_details` writes the name and description, so a confirm or a switch that
    # loaded the version earlier cannot undo a rename.
    not_updated = _SqlRepository.not_updated | {"name", "description"}

    def get_active(self) -> entities.TemplateVersion | None:
        row = self._session.scalars(
            select(models.TemplateVersion).filter_by(is_active=True)
        ).first()
        return None if row is None else _to_entity(self.entity_cls, row)

    def max_number(self) -> int:
        highest = self._session.scalar(select(func.max(models.TemplateVersion.number)))
        return highest or 0

    def list_existing(self) -> list[entities.TemplateVersion]:
        version = models.TemplateVersion
        rows = self._session.scalars(
            select(version)
            .where(version.status != "cancelled")
            .order_by(version.number.desc().nulls_first(), version.created_at.desc())
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def transition(self, id: UUID, from_statuses: Sequence[str], to: str, **values: Any) -> bool:
        # One statement checks and writes. A second writer waits for the row lock, re-checks the
        # WHERE on the new row and changes nothing.
        result = self._session.execute(
            update(models.TemplateVersion)
            .where(
                models.TemplateVersion.id == id,
                models.TemplateVersion.status.in_(from_statuses),
            )
            .values(status=to, **values)
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    def discard(self, id: UUID) -> bool:
        version = models.TemplateVersion
        result = self._session.execute(
            update(version)
            .where(version.id == id, version.status != "cancelled", ~version.is_active)
            # null() is SQL NULL: None would be saved as a JSON null.
            .values(
                status="cancelled",
                template_map=null(),
                extraction_schema=null(),
                analysis_warnings=null(),
                name=null(),
                description=null(),
            )
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    def update_details(self, id: UUID, name: str | None, description: str | None) -> bool:
        version = models.TemplateVersion
        result = self._session.execute(
            update(version)
            .where(version.id == id, version.status != "cancelled")
            # null() is SQL NULL, as in `discard`.
            .values(
                name=null() if name is None else name,
                description=null() if description is None else description,
            )
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    def fail_without_live_job(self) -> int:
        version = models.TemplateVersion
        result = self._session.execute(
            update(version)
            .where(version.status == "analyzing", ~_live_job("analyze_template", version.id))
            .values(status="failed", note=_last_error_code("analyze_template", version.id))
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]


class SqlPositionRepository(_SqlRepository[entities.Position]):
    row_cls = models.Position
    entity_cls = entities.Position

    def list(self) -> list[entities.PositionSummary]:
        rows = self._session.scalars(
            select(models.Position).order_by(models.Position.created_at.desc())
        )
        return [_to_entity(entities.PositionSummary, row) for row in rows]

    def delete(self, id: UUID) -> bool:
        # A SQL DELETE, so the database cascades to candidates, CVs and reports.
        result = self._session.execute(delete(models.Position).where(models.Position.id == id))
        return result.rowcount == 1  # type: ignore[attr-defined, no-any-return]

    def reassign_creator(self, from_email: str, to_email: str) -> int:
        result = self._session.execute(
            update(models.Position)
            .where(models.Position.created_by_email == from_email)
            .values(created_by_email=to_email)
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]


class SqlCandidateRepository(_SqlRepository[entities.Candidate]):
    row_cls = models.Candidate
    entity_cls = entities.Candidate

    def list_for_position(self, position_id: UUID) -> list[entities.Candidate]:
        rows = self._session.scalars(
            select(models.Candidate)
            .where(models.Candidate.position_id == position_id)
            .order_by(models.Candidate.created_at)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def delete(self, id: UUID) -> bool:
        # A SQL DELETE, so the database cascades to CVs and reports.
        result = self._session.execute(delete(models.Candidate).where(models.Candidate.id == id))
        return result.rowcount == 1  # type: ignore[attr-defined, no-any-return]


class SqlCvDocumentRepository(_SqlRepository[entities.CvDocument]):
    row_cls = models.CvDocument
    entity_cls = entities.CvDocument

    def get_current(self, candidate_id: UUID) -> entities.CvDocument | None:
        row = self._session.scalars(
            select(models.CvDocument).filter_by(candidate_id=candidate_id, is_current=True)
        ).first()
        return None if row is None else _to_entity(self.entity_cls, row)

    def list_for_candidate(self, candidate_id: UUID) -> list[entities.CvDocument]:
        rows = self._session.scalars(
            select(models.CvDocument).where(models.CvDocument.candidate_id == candidate_id)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def list_current_for_position(self, position_id: UUID) -> list[entities.CvDocument]:
        rows = self._session.scalars(
            select(models.CvDocument)
            .join(models.Candidate, models.CvDocument.candidate_id == models.Candidate.id)
            .where(models.Candidate.position_id == position_id, models.CvDocument.is_current)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]


class SqlReportRepository(_SqlRepository[entities.Report]):
    row_cls = models.Report
    entity_cls = entities.Report

    def list_for_position(self, position_id: UUID) -> list[entities.Report]:
        rows = self._session.scalars(
            select(models.Report)
            .join(models.Candidate, models.Report.candidate_id == models.Candidate.id)
            .where(models.Candidate.position_id == position_id)
            .order_by(models.Report.created_at)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def list_for_candidate(self, candidate_id: UUID) -> list[entities.Report]:
        rows = self._session.scalars(
            select(models.Report)
            .where(models.Report.candidate_id == candidate_id)
            .order_by(models.Report.created_at)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def transition(
        self, id: UUID, from_statuses: Sequence[str], to: str, error_code: str | None
    ) -> bool:
        result = self._session.execute(
            update(models.Report)
            .where(models.Report.id == id, models.Report.status.in_(from_statuses))
            .values(status=to, error_code=error_code)
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    def fail_without_live_job(self) -> int:
        report = models.Report
        result = self._session.execute(
            update(report)
            .where(
                report.status.not_in(("ready", "failed")), ~_live_job("generate_report", report.id)
            )
            .values(status="failed", error_code=_last_error_code("generate_report", report.id))
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]


MAX_LISTED_USERS = 500  # a small firm: no paging


class SqlUserRepository(_SqlRepository[entities.User]):
    row_cls = models.User
    entity_cls = entities.User

    def get_by_email(self, email: str) -> entities.User | None:
        row = self._session.scalars(select(models.User).filter_by(email=email)).first()
        return None if row is None else _to_entity(self.entity_cls, row)

    def list_all(self) -> list[entities.User]:
        rows = self._session.scalars(
            select(models.User)
            .order_by(models.User.created_at, models.User.id)
            .limit(MAX_LISTED_USERS)
        )
        return [_to_entity(self.entity_cls, row) for row in rows]

    def has_active_manager(self) -> bool:
        query = select(models.User.id).filter_by(role="Manager", status="active").limit(1)
        return self._session.scalar(query) is not None

    def lock_active_managers(self) -> list[UUID]:
        # In id order, so two transactions lock the rows in the same order.
        query = (
            select(models.User.id)
            .where(models.User.role == "Manager", models.User.status == "active")
            .order_by(models.User.id)
            .with_for_update()
        )
        return list(self._session.scalars(query))

    def delete(self, id: UUID) -> bool:
        # A SQL DELETE, so the database cascades to the account's links.
        result = self._session.execute(delete(models.User).where(models.User.id == id))
        return result.rowcount == 1  # type: ignore[attr-defined, no-any-return]


class SqlAccountTokenRepository(_SqlRepository[entities.AccountToken]):
    row_cls = models.AccountToken
    entity_cls = entities.AccountToken

    def get_by_hash(self, token_hash: bytes) -> entities.AccountToken | None:
        row = self._session.scalars(
            select(models.AccountToken).filter_by(token_hash=token_hash)
        ).first()
        return None if row is None else _to_entity(self.entity_cls, row)

    def end_open_links(self, user_id: UUID, at: datetime) -> int:
        result = self._session.execute(
            update(models.AccountToken)
            .where(models.AccountToken.user_id == user_id, models.AccountToken.used_at.is_(None))
            .values(used_at=at)
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def consume(self, id: UUID, at: datetime) -> bool:
        # One statement checks and marks the link. If another transaction used it first, this
        # one waits for that row lock, re-checks the WHERE on the new row and changes nothing.
        result = self._session.execute(
            update(models.AccountToken)
            .where(
                models.AccountToken.id == id,
                models.AccountToken.used_at.is_(None),
                models.AccountToken.expires_at > at,
            )
            .values(used_at=at)
        )
        return result.rowcount == 1  # type: ignore[attr-defined, no-any-return]


class SqlJobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_if_new(self, job: entities.Job) -> bool:
        statement = (
            pg_insert(models.Job)
            .values(**_insert_values(job))
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(models.Job.id)
        )
        # A row comes back only if the insert happened, not when the key already existed.
        return self._session.execute(statement).first() is not None

    def get(self, id: UUID) -> entities.Job | None:
        row = self._session.get(models.Job, id)
        return None if row is None else _to_entity(entities.Job, row)

    def mark_dead(self, job_id: UUID, worker_id: str, error_code: str) -> bool:
        result = self._session.execute(
            update(models.Job)
            .where(
                models.Job.id == job_id,
                models.Job.state == "running",
                models.Job.locked_by == worker_id,
            )
            .values(state="dead", locked_until=None, last_error_code=error_code)
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    def stop(self, kind: str, subject_id: UUID) -> bool:
        result = self._session.execute(
            update(models.Job)
            .where(
                models.Job.kind == kind,
                models.Job.subject_id == subject_id,
                models.Job.state.in_(("pending", "running")),
            )
            .values(state="dead", locked_by=None, locked_until=None, last_error_code="STOPPED")
        )
        return bool(result.rowcount > 0)  # type: ignore[attr-defined]

    def is_held(self, job_id: UUID, worker_id: str) -> bool:
        return self._session.scalar(self._held(job_id, worker_id)) is not None

    def lock_held(self, job_id: UUID, worker_id: str) -> bool:
        # FOR UPDATE: after waiting for a stop that is committing, the row is checked again and
        # no longer matches.
        return self._session.scalar(self._held(job_id, worker_id).with_for_update()) is not None

    @staticmethod
    def _held(job_id: UUID, worker_id: str) -> Any:
        return select(models.Job.id).where(
            models.Job.id == job_id,
            models.Job.state == "running",
            models.Job.locked_by == worker_id,
        )


class SqlAuditRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, event: entities.AuditEvent) -> None:
        self._session.add(models.AuditEvent(**_insert_values(event)))
        self._session.flush()
