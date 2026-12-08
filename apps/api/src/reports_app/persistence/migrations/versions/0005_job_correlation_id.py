"""The request that queued a job.

Revision ID: 0005
Revises: 0004

Additive only: one nullable column. The worker logs it with the job's IDs, so a failed report
can be followed from the web request to the job.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("correlation_id", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "correlation_id")
