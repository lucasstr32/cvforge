"""Uploads before extraction: a display file name, and no page count or template yet.

Revision ID: 0002
Revises: 0001

Additive only: one new column with a default, and two constraints relaxed. The worker fills
`cv_documents.pages` and `reports.template_version_id` later.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cv_documents",
        sa.Column("file_name", sa.Text, nullable=False, server_default="cv.pdf"),
    )
    op.alter_column("cv_documents", "pages", existing_type=sa.Integer, nullable=True)
    op.alter_column("reports", "template_version_id", existing_type=pg.UUID, nullable=True)


def downgrade() -> None:
    # The two columns stay nullable: tightening them would fail on rows that already have nulls.
    op.drop_column("cv_documents", "file_name")
