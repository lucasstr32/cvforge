"""Email and password accounts: users and their one-time links.

Revision ID: 0006
Revises: 0005

Additive only: two new tables. Accounts are blocked, never deleted, so the runtime role gets no
DELETE or TRUNCATE on either table. Its other rights come from the default privileges set when
the roles are created.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# The runtime role, as in 0001. It must use this name everywhere.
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
        "users",
        _id(),
        sa.Column("email", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="invited"),
        sa.Column("password_hash", sa.Text),
        sa.Column(
            "invited_by",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT", name="fk_users_invited_by"),
        ),
        sa.Column("credentials_changed_at", pg.TIMESTAMP(timezone=True)),
        _created_at(),
        # Names never mention the column, so no name contains "email" (see test_constraints).
        sa.UniqueConstraint("email", name="uq_users_sign_in"),
        sa.CheckConstraint("email = lower(btrim(email))", name="ck_users_sign_in_normalized"),
        sa.CheckConstraint("role IN ('Consultant', 'Manager')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('invited', 'active', 'blocked')", name="ck_users_status"),
    )

    op.create_table(
        "account_tokens",
        _id(),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_account_tokens_user_id"),
            nullable=False,
        ),
        sa.Column("purpose", sa.Text, nullable=False),
        sa.Column("token_hash", sa.LargeBinary, nullable=False),
        sa.Column("expires_at", pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("used_at", pg.TIMESTAMP(timezone=True)),
        _created_at(),
        sa.UniqueConstraint("token_hash", name="uq_account_tokens_token_hash"),
        sa.CheckConstraint("purpose IN ('invite', 'reset')", name="ck_account_tokens_purpose"),
    )
    op.create_index("ix_account_tokens_user_id", "account_tokens", ["user_id"])

    for table in ("users", "account_tokens"):
        op.execute(f"REVOKE DELETE, TRUNCATE ON {table} FROM {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("account_tokens")
    op.drop_table("users")
