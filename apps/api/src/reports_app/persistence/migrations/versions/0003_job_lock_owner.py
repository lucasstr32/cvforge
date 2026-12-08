"""Who holds a job's lease.

Revision ID: 0003
Revises: 0002

Additive only: one nullable column. The queue sets it on claim and checks it on every later
change, so a worker whose lease ran out cannot finish a job that another worker has claimed.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("locked_by", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "locked_by")
