"""Superseded reports and one report in progress per candidate.

Revision ID: 0004
Revises: 0003

Additive only: one nullable column and one partial unique index. The index is the last guard
against two requests that both pass the service check at the same time.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("superseded_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.create_index(
        "one_working_report_per_candidate",
        "reports",
        ["candidate_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'reading_cv', 'extracting', 'rendering')"),
    )


def downgrade() -> None:
    op.drop_index("one_working_report_per_candidate", table_name="reports")
    op.drop_column("reports", "superseded_at")
