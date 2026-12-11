"""Domain types: what services work with. Plain dataclasses, no SQLAlchemy.

Field names match the table columns, which is what lets the repositories map between the two.
Ids are created here, so an id is known before the row is saved. `None` for a timestamp or a
default means "let the database fill it in".
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4


@dataclass
class TemplateVersion:
    uploaded_by: str
    blob_key: str
    sha256: str
    id: UUID = field(default_factory=uuid4)
    number: int | None = None  # null until confirmed
    status: str = "analyzing"  # analyzing|pending_review|confirmed|cancelled|failed
    template_map: dict[str, Any] | None = None
    extraction_schema: dict[str, Any] | None = None
    analysis_warnings: list[Any] | None = None
    note: str | None = None
    name: str | None = None  # set by the Manager, or from the file name at upload
    description: str | None = None
    is_active: bool = False
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
    created_at: datetime | None = None


@dataclass
class Position:
    job_title: str
    hiring_company: str
    created_by_email: str
    id: UUID = field(default_factory=uuid4)
    template_version_id: UUID | None = None  # null until the first report
    created_at: datetime | None = None


@dataclass
class PositionSummary:
    id: UUID
    job_title: str
    hiring_company: str
    created_at: datetime


@dataclass
class Candidate:
    position_id: UUID
    id: UUID = field(default_factory=uuid4)
    display_name: str | None = None  # null until extracted
    created_at: datetime | None = None


@dataclass
class CvDocument:
    candidate_id: UUID
    blob_key: str
    sha256: str
    size_bytes: int
    file_name: str = "cv.pdf"  # display name until extraction finishes
    pages: int | None = None  # set by the worker when it reads the PDF
    id: UUID = field(default_factory=uuid4)
    is_current: bool = True
    created_at: datetime | None = None


REPORT_IN_PROGRESS = ("queued", "reading_cv", "extracting", "rendering")


@dataclass
class Report:
    candidate_id: UUID
    cv_document_id: UUID
    requested_by: str
    template_version_id: UUID | None = None  # pinned by the worker
    id: UUID = field(default_factory=uuid4)
    status: str = "queued"  # queued|reading_cv|extracting|rendering|ready|failed
    error_code: str | None = None
    is_outdated: bool = False
    extraction: dict[str, Any] | None = None  # personal data
    blob_key: str | None = None
    superseded_at: datetime | None = None  # set when a newer report is ready
    created_at: datetime | None = None


@dataclass
class Job:
    kind: str
    subject_id: UUID
    idempotency_key: str
    id: UUID = field(default_factory=uuid4)
    state: str = "pending"  # pending|running|done|dead
    attempts: int = 0
    run_after: datetime | None = None
    locked_until: datetime | None = None
    locked_by: str | None = None  # the worker holding the lease
    last_error_code: str | None = None
    correlation_id: str | None = None  # the request that queued it, so the worker can log it
    created_at: datetime | None = None


@dataclass
class AuditEvent:
    """`details` must never contain personal data."""

    actor_oid: str
    action: str
    entity_type: str
    entity_id: UUID
    details: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    at: datetime | None = None


@dataclass
class User:
    """A person who can sign in. `email` is stored trimmed and lowercased."""

    email: str
    role: str  # Consultant|Manager
    id: UUID = field(default_factory=uuid4)
    status: str = "invited"  # invited|active|blocked
    password_hash: str | None = None  # null until the person sets a password
    invited_by: UUID | None = None  # null for the first Manager, created with the setup code
    credentials_changed_at: datetime | None = None  # sessions started before it are refused
    created_at: datetime | None = None


@dataclass
class AccountToken:
    """A one-time link to set a password. Only the SHA-256 of the link's value is kept."""

    user_id: UUID
    purpose: str  # invite|reset
    token_hash: bytes
    expires_at: datetime
    id: UUID = field(default_factory=uuid4)
    used_at: datetime | None = None
    created_at: datetime | None = None
