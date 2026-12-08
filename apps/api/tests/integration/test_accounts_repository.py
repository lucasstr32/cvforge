"""Users and account links, against a real Postgres.

Every test starts from empty account tables and commits for real. Emails are synthetic.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from reports_app.domain.entities import AccountToken, User
from reports_app.persistence.uow import SqlUnitOfWork

pytestmark = pytest.mark.integration

NewUow = Callable[[], SqlUnitOfWork]
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def new_uow(migrated_schema: Engine, app_engine: Engine) -> NewUow:
    with migrated_schema.begin() as connection:
        connection.execute(text("TRUNCATE users, account_tokens CASCADE"))
    return lambda: SqlUnitOfWork(app_engine)


def add_user(
    new_uow: NewUow, email: str, *, role: str = "Consultant", status: str = "invited"
) -> User:
    user = User(email=email, role=role, status=status)
    with new_uow() as uow:
        uow.users.add(user)
        uow.commit()
    return user


def add_link(new_uow: NewUow, user: User, *, used: bool = False) -> AccountToken:
    link = AccountToken(
        user_id=user.id,
        purpose="invite",
        token_hash=uuid4().bytes,
        expires_at=NOW + timedelta(hours=48),
        used_at=NOW if used else None,
    )
    with new_uow() as uow:
        uow.account_tokens.add(link)
        uow.commit()
    return link


def test_a_user_can_be_added_found_by_email_and_changed(new_uow: NewUow) -> None:
    user = add_user(new_uow, "ana@example.test")

    with new_uow() as uow:
        loaded = uow.users.get_by_email("ana@example.test")
        assert loaded is not None
        assert loaded.id == user.id
        assert loaded.status == "invited"
        assert loaded.created_at is not None

        loaded.status = "active"
        loaded.password_hash = "scrypt$1$1$1$a$b"
        loaded.credentials_changed_at = NOW
        uow.users.update(loaded)
        uow.commit()

    with new_uow() as uow:
        changed = uow.users.get(user.id)
        assert changed is not None
        assert changed.status == "active"
        assert changed.credentials_changed_at == NOW
        assert uow.users.get_by_email("nobody@example.test") is None


def test_an_email_is_used_by_one_account_only(new_uow: NewUow) -> None:
    add_user(new_uow, "ana@example.test")

    with pytest.raises(IntegrityError, match="uq_users_sign_in"), new_uow() as uow:
        uow.users.add(User(email="ana@example.test", role="Manager"))


@pytest.mark.parametrize("email", ["Ana@example.test", " ana@example.test"])
def test_an_email_must_be_stored_trimmed_and_lowercase(new_uow: NewUow, email: str) -> None:
    with pytest.raises(IntegrityError, match="ck_users_sign_in_normalized"), new_uow() as uow:
        uow.users.add(User(email=email, role="Consultant"))


@pytest.mark.parametrize(
    ("role", "status", "constraint"),
    [("Admin", "invited", "ck_users_role"), ("Consultant", "deleted", "ck_users_status")],
)
def test_a_role_or_status_outside_the_list_is_refused(
    new_uow: NewUow, role: str, status: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint), new_uow() as uow:
        uow.users.add(User(email="ana@example.test", role=role, status=status))


def test_setup_is_open_until_a_manager_is_active(new_uow: NewUow) -> None:
    add_user(new_uow, "consultant@example.test", status="active")
    add_user(new_uow, "invited@example.test", role="Manager")
    add_user(new_uow, "blocked@example.test", role="Manager", status="blocked")
    with new_uow() as uow:
        assert uow.users.has_active_manager() is False

    add_user(new_uow, "manager@example.test", role="Manager", status="active")
    with new_uow() as uow:
        assert uow.users.has_active_manager() is True


def test_users_are_listed_oldest_first(new_uow: NewUow) -> None:
    first = add_user(new_uow, "first@example.test")
    second = add_user(new_uow, "second@example.test")

    with new_uow() as uow:
        assert [u.id for u in uow.users.list_all()] == [first.id, second.id]


def test_a_link_is_found_by_its_hash_only(new_uow: NewUow) -> None:
    user = add_user(new_uow, "ana@example.test")
    link = add_link(new_uow, user)

    with new_uow() as uow:
        found = uow.account_tokens.get_by_hash(link.token_hash)
        assert found is not None
        assert found.id == link.id
        assert found.expires_at == link.expires_at
        assert uow.account_tokens.get_by_hash(b"other") is None


def test_a_link_hash_is_unique(new_uow: NewUow) -> None:
    user = add_user(new_uow, "ana@example.test")
    link = add_link(new_uow, user)

    with pytest.raises(IntegrityError, match="uq_account_tokens_token_hash"), new_uow() as uow:
        uow.account_tokens.add(
            AccountToken(
                user_id=user.id, purpose="reset", token_hash=link.token_hash, expires_at=NOW
            )
        )


def test_ending_open_links_leaves_used_links_and_other_users_alone(new_uow: NewUow) -> None:
    ana = add_user(new_uow, "ana@example.test")
    ben = add_user(new_uow, "ben@example.test")
    open_link = add_link(new_uow, ana)
    used_link = add_link(new_uow, ana, used=True)
    other_link = add_link(new_uow, ben)
    later = NOW + timedelta(hours=1)

    with new_uow() as uow:
        assert uow.account_tokens.end_open_links(ana.id, later) == 1
        uow.commit()

    with new_uow() as uow:
        ended = uow.account_tokens.get_by_hash(open_link.token_hash)
        used = uow.account_tokens.get_by_hash(used_link.token_hash)
        other = uow.account_tokens.get_by_hash(other_link.token_hash)
        assert ended is not None and ended.used_at == later
        assert used is not None and used.used_at == NOW
        assert other is not None and other.used_at is None


def test_a_link_is_consumed_once(new_uow: NewUow) -> None:
    link = add_link(new_uow, add_user(new_uow, "ana@example.test"))
    later = NOW + timedelta(hours=1)

    with new_uow() as uow:
        assert uow.account_tokens.consume(link.id, NOW) is True
        uow.commit()
    with new_uow() as uow:
        assert uow.account_tokens.consume(link.id, later) is False
        stored = uow.account_tokens.get_by_hash(link.token_hash)
        assert stored is not None and stored.used_at == NOW


def test_an_expired_or_used_link_is_not_consumed(new_uow: NewUow) -> None:
    ana = add_user(new_uow, "ana@example.test")
    open_link = add_link(new_uow, ana)
    used_link = add_link(new_uow, ana, used=True)

    with new_uow() as uow:
        assert uow.account_tokens.consume(open_link.id, open_link.expires_at) is False
        assert uow.account_tokens.consume(used_link.id, NOW + timedelta(hours=1)) is False
        uow.commit()
    with new_uow() as uow:
        expired = uow.account_tokens.get_by_hash(open_link.token_hash)
        used = uow.account_tokens.get_by_hash(used_link.token_hash)
        assert expired is not None and expired.used_at is None
        assert used is not None and used.used_at == NOW


def test_the_app_role_cannot_delete_accounts_or_links(new_uow: NewUow, app_engine: Engine) -> None:
    user = add_user(new_uow, "ana@example.test")
    add_link(new_uow, user)

    for statement in (
        "DELETE FROM account_tokens WHERE user_id = :id",
        "DELETE FROM users WHERE id = :id",
    ):
        with (
            pytest.raises((ProgrammingError, DBAPIError), match="permission denied"),
            app_engine.begin() as connection,
        ):
            connection.execute(text(statement), {"id": str(user.id)})
