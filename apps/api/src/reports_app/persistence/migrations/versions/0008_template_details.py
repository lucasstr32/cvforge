"""A name and a description for each template version.

Revision ID: 0008
Revises: 0007

Additive only: two nullable text columns. The existing table grants of the runtime role cover
new columns. Older versions keep both empty and are shown by their number. The limits (80 and
200 characters) are applied by the app, not by the database.
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("template_versions", sa.Column("name", sa.Text, nullable=True))
    op.add_column("template_versions", sa.Column("description", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("template_versions", "description")
    op.drop_column("template_versions", "name")
