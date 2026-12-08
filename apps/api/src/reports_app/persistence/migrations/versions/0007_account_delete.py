"""Managers can delete accounts.

Revision ID: 0007
Revises: 0006

Not purely additive (approved): it drops a foreign key and grants DELETE on `users`.

`users.invited_by` loses its foreign key but keeps its values. ON DELETE SET NULL would be wrong:
a null `invited_by` means "setup link" in the account rules, so a deleted inviter would turn an
invited account into a setup account. RESTRICT would block deleting any Manager who invited
someone. A dangling id is harmless: nothing reads `invited_by` except that null check.

The runtime role gets DELETE on `users` only. The links in `account_tokens` go by the cascade,
which runs as the table owner, so no DELETE grant on `account_tokens` is needed.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

# The runtime role, as in 0001. It must use this name everywhere.
APP_ROLE = "reports_app"


def upgrade() -> None:
    op.execute(f"GRANT DELETE ON users TO {APP_ROLE}")
    op.drop_constraint("fk_users_invited_by", "users", type_="foreignkey")


def downgrade() -> None:
    op.execute(f"REVOKE DELETE ON users FROM {APP_ROLE}")
    # NOT VALID: deleted inviters leave ids that point at no row. New rows are still checked.
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT fk_users_invited_by "
        "FOREIGN KEY (invited_by) REFERENCES users(id) ON DELETE RESTRICT NOT VALID"
    )
