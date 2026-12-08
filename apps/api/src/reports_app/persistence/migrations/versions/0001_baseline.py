"""Baseline schema: every table of docs/architecture.md#data-model.

Revision ID: 0001
Revises:

Written by hand, with every constraint named. Later migrations are additive only
(expand/contract), see docs/deployment.md.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# The runtime role, created outside the migrations (docker/postgres/init-roles.sh locally, the
# platform setup in the cloud). It must use this name everywhere.
APP_ROLE = "reports_app"


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _created_at() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "created_at", pg.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "template_versions",
        _id(),
        sa.Column("number", sa.Integer),
        sa.Column("status", sa.Text, nullable=False, server_default="analyzing"),
        sa.Column("blob_key", sa.Text, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        sa.Column("template_map", pg.JSONB),
        sa.Column("extraction_schema", pg.JSONB),
        sa.Column("analysis_warnings", pg.JSONB),
        sa.Column("note", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("uploaded_by", sa.Text, nullable=False),
        sa.Column("confirmed_by", sa.Text),
        sa.Column("confirmed_at", pg.TIMESTAMP(timezone=True)),
        _created_at(),
        sa.UniqueConstraint("number", name="uq_template_versions_number"),
        sa.CheckConstraint(
            "status IN ('analyzing', 'pending_review', 'confirmed', 'cancelled', 'failed')",
            name="ck_template_versions_status",
        ),
        sa.CheckConstraint(
            "NOT is_active OR status = 'confirmed'",
            name="ck_template_versions_active_is_confirmed",
        ),
    )
    op.create_index(
        "one_active_template_version",
        "template_versions",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "positions",
        _id(),
        sa.Column("job_title", sa.Text, nullable=False),
        sa.Column("hiring_company", sa.Text, nullable=False),
        sa.Column("created_by_email", sa.Text, nullable=False),
        sa.Column("template_version_id", pg.UUID(as_uuid=True)),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["template_version_id"],
            ["template_versions.id"],
            name="fk_positions_template_version_id",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "candidates",
        _id(),
        sa.Column("position_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.Text),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["position_id"], ["positions.id"], name="fk_candidates_position_id", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_candidates_position_id", "candidates", ["position_id"])

    op.create_table(
        "cv_documents",
        _id(),
        sa.Column("candidate_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("blob_key", sa.Text, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("pages", sa.Integer, nullable=False),
        sa.Column("is_current", sa.Boolean, nullable=False, server_default="true"),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name="fk_cv_documents_candidate_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_cv_documents_candidate_id", "cv_documents", ["candidate_id"])
    op.create_index(
        "one_current_cv_per_candidate",
        "cv_documents",
        ["candidate_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )

    op.create_table(
        "reports",
        _id(),
        sa.Column("candidate_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("cv_document_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("template_version_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="queued"),
        sa.Column("error_code", sa.Text),
        sa.Column("is_outdated", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("extraction", pg.JSONB),
        sa.Column("blob_key", sa.Text),
        sa.Column("requested_by", sa.Text, nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["candidates.id"], name="fk_reports_candidate_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["cv_document_id"],
            ["cv_documents.id"],
            name="fk_reports_cv_document_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["template_version_id"],
            ["template_versions.id"],
            name="fk_reports_template_version_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'reading_cv', 'extracting', 'rendering', 'ready', 'failed')",
            name="ck_reports_status",
        ),
    )
    op.create_index("ix_reports_candidate_id", "reports", ["candidate_id"])
    op.create_index("ix_reports_cv_document_id", "reports", ["cv_document_id"])

    op.create_table(
        "jobs",
        _id(),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("subject_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("state", sa.Text, nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "run_after", pg.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("locked_until", pg.TIMESTAMP(timezone=True)),
        sa.Column("idempotency_key", sa.Text, nullable=False),
        sa.Column("last_error_code", sa.Text),
        _created_at(),
        sa.UniqueConstraint("idempotency_key", name="uq_jobs_idempotency_key"),
        sa.CheckConstraint("state IN ('pending', 'running', 'done', 'dead')", name="ck_jobs_state"),
    )
    op.create_index(
        "ix_jobs_due", "jobs", ["run_after"], postgresql_where=sa.text("state = 'pending'")
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("at", pg.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_oid", sa.Text, nullable=False),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("entity_type", sa.Text, nullable=False),
        sa.Column("entity_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("details", pg.JSONB, nullable=False, server_default="{}"),
    )
    # Append-only: the runtime role may add events and read them, never change or remove them.
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM {APP_ROLE}")


def downgrade() -> None:
    for table in (
        "audit_events",
        "jobs",
        "reports",
        "cv_documents",
        "candidates",
        "positions",
        "template_versions",
    ):
        op.drop_table(table)
