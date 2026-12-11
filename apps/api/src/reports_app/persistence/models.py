"""ORM models: the shape of every table. See docs/architecture.md#data-model.

Rules that hold here:
- Statuses are plain text with a CHECK, not Postgres enums, so a later migration can add a
  value without rewriting a type.
- Index and constraint names describe the rule and never contain data.
- Personal data lives in `reports.extraction`, `candidates.display_name` and
  `positions.created_by_email`. Deleting a position removes all of it by cascade.
  `users.email` is the sign-in name of an app user.
- The baseline migration is written by hand. Changing a model here does not change the schema:
  add a migration.
"""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TEMPLATE_STATUSES = ("analyzing", "pending_review", "confirmed", "cancelled", "failed")
REPORT_STATUSES = ("queued", "reading_cv", "extracting", "rendering", "ready", "failed")
JOB_STATES = ("pending", "running", "done", "dead")
USER_ROLES = ("Consultant", "Manager")
USER_STATUSES = ("invited", "active", "blocked")
ACCOUNT_TOKEN_PURPOSES = ("invite", "reset")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    """A CHECK expression. The values are constants from this file, never user input."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    # Fixed names, so migrations and error messages are stable and readable.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


def _id() -> Mapped[UUID]:
    return mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)


class TemplateVersion(Base):
    __tablename__ = "template_versions"

    id: Mapped[UUID] = _id()
    number: Mapped[int | None] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="analyzing")
    blob_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    template_map: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    analysis_warnings: Mapped[list[Any] | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    uploaded_by: Mapped[str] = mapped_column(Text, nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(_in_list("status", TEMPLATE_STATUSES), name="status"),
        CheckConstraint("NOT is_active OR status = 'confirmed'", name="active_is_confirmed"),
        # At most one row can have is_active = true.
        Index(
            "one_active_template_version",
            "is_active",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[UUID] = _id()
    job_title: Mapped[str] = mapped_column(Text, nullable=False)
    hiring_company: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_email: Mapped[str] = mapped_column(Text, nullable=False)
    # Null until the first report is generated. A version in use cannot be deleted.
    template_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("template_versions.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = _created_at()


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[UUID] = _id()
    position_id: Mapped[UUID] = mapped_column(
        ForeignKey("positions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    display_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class CvDocument(Base):
    __tablename__ = "cv_documents"

    id: Mapped[UUID] = _id()
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    blob_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False, server_default="cv.pdf")
    pages: Mapped[int | None] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # Only the current CV of a candidate is kept as current.
        Index(
            "one_current_cv_per_candidate",
            "candidate_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[UUID] = _id()
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cv_document_id: Mapped[UUID] = mapped_column(
        ForeignKey("cv_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    template_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("template_versions.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    error_code: Mapped[str | None] = mapped_column(Text)
    is_outdated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # personal data
    blob_key: Mapped[str | None] = mapped_column(Text)
    superseded_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    requested_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(_in_list("status", REPORT_STATUSES), name="status"),
        # A candidate has at most one report in progress.
        Index(
            "one_working_report_per_candidate",
            "candidate_id",
            unique=True,
            postgresql_where=text(_in_list("status", REPORT_STATUSES[:4])),
        ),
    )


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = _id()
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    # The report or template version the job works on. No FK: the kind decides the table.
    subject_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    run_after: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    # The worker holding the lease. Changes after a claim only apply while it still does.
    locked_by: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    last_error_code: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(_in_list("state", JOB_STATES), name="state"),
        UniqueConstraint("idempotency_key"),
        # The worker looks for due, pending jobs.
        Index("ix_jobs_due", "run_after", postgresql_where=text("state = 'pending'")),
    )


class AuditEvent(Base):
    """Append-only: the runtime role has no UPDATE or DELETE on this table (see the migration).
    `details` must never hold personal data."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    actor_oid: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class User(Base):
    """A person who can sign in. Accounts are blocked, never deleted: the runtime role
    has no DELETE on this table (see migration 0006)."""

    __tablename__ = "users"

    id: Mapped[UUID] = _id()
    email: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="invited")
    password_hash: Mapped[str | None] = mapped_column(Text)
    # No foreign key: a deleted inviter leaves its id here (null means a setup link).
    invited_by: Mapped[UUID | None] = mapped_column()
    credentials_changed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_sign_in"),
        # One spelling per address, so the unique email cannot be bypassed by case or spaces.
        CheckConstraint("email = lower(btrim(email))", name="sign_in_normalized"),
        CheckConstraint(_in_list("role", USER_ROLES), name="role"),
        CheckConstraint(_in_list("status", USER_STATUSES), name="status"),
    )


class AccountToken(Base):
    """A one-time link to set a password. Only the SHA-256 of the link's value is stored, so
    a copy of this table gives no usable link."""

    __tablename__ = "account_tokens"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("token_hash"),
        CheckConstraint(_in_list("purpose", ACCOUNT_TOKEN_PURPOSES), name="purpose"),
    )
