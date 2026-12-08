"""Users and account links, against a real Postgres.

Every test starts from empty account tables and commits for real. Emails are synthetic.
"""

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from reports_app.domain.entities import AccountToken, Position, User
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


def test_the_app_role_can_delete_an_account_and_its_links_go_with_it(
    new_uow: NewUow, app_engine: Engine
) -> None:
    user = add_user(new_uow, "ana@example.test")
    add_link(new_uow, user)

    with new_uow() as uow:
        assert uow.users.delete(user.id) is True
        assert uow.users.delete(user.id) is False
        uow.commit()

    with app_engine.begin() as connection:
        users = connection.execute(text("SELECT count(*) FROM users")).scalar()
        links = connection.execute(text("SELECT count(*) FROM account_tokens")).scalar()
    assert (users, links) == (0, 0)


def test_the_app_role_still_cannot_delete_links_directly(
    new_uow: NewUow, app_engine: Engine
) -> None:
    user = add_user(new_uow, "ana@example.test")
    add_link(new_uow, user)
    with (
        pytest.raises((ProgrammingError, DBAPIError), match="permission denied"),
        app_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM account_tokens WHERE user_id = :id"), {"id": user.id})


def test_an_account_that_invited_someone_can_be_deleted_and_the_invitee_keeps_the_value(
    new_uow: NewUow,
) -> None:
    boss = add_user(new_uow, "boss@example.test", role="Manager", status="active")
    ana = User(email="ana@example.test", role="Consultant", invited_by=boss.id)
    with new_uow() as uow:
        uow.users.add(ana)
        uow.commit()

    with new_uow() as uow:
        assert uow.users.delete(boss.id) is True
        uow.commit()

    with new_uow() as uow:
        kept = uow.users.get(ana.id)
        assert kept is not None
        assert kept.invited_by == boss.id


def test_active_managers_stay_locked_until_the_other_transaction_ends(new_uow: NewUow) -> None:
    one = add_user(new_uow, "one@example.test", role="Manager", status="active")
    two = add_user(new_uow, "two@example.test", role="Manager", status="active")
    add_user(new_uow, "ana@example.test", status="active")
    add_user(new_uow, "blocked@example.test", role="Manager", status="blocked")
    second_result: list[list[UUID]] = []

    def second_transaction() -> None:
        with new_uow() as uow:
            # So a broken lock fails the test instead of hanging it.
            uow.users._session.execute(text("SET LOCAL lock_timeout = '10s'"))  # noqa: SLF001
            second_result.append(uow.users.lock_active_managers())

    with new_uow() as first:
        assert sorted(first.users.lock_active_managers()) == sorted([one.id, two.id])
        thread = threading.Thread(target=second_transaction)
        thread.start()
        thread.join(timeout=1.0)
        assert thread.is_alive()  # still waiting for the lock
        assert second_result == []

        blocked = first.users.get(one.id)
        assert blocked is not None
        blocked.status = "blocked"
        first.users.update(blocked)
        first.commit()

    thread.join(timeout=15.0)
    assert not thread.is_alive()
    assert second_result == [[two.id]]  # it saw the committed block, not the old rows


def test_reassign_creator_changes_only_the_matching_positions(
    new_uow: NewUow, migrated_schema: Engine
) -> None:
    with migrated_schema.begin() as connection:
        connection.execute(text("TRUNCATE positions CASCADE"))
    with new_uow() as uow:
        for email in ("ana@example.test", "ana@example.test", "ben@example.test"):
            uow.positions.add(
                Position(job_title="Engineer", hiring_company="Acme", created_by_email=email)
            )
        uow.commit()

    with new_uow() as uow:
        assert uow.positions.reassign_creator("ana@example.test", "boss@example.test") == 2
        assert uow.positions.reassign_creator("nobody@example.test", "boss@example.test") == 0
        uow.commit()

    with migrated_schema.begin() as connection:
        rows = connection.execute(
            text("SELECT created_by_email, count(*) FROM positions GROUP BY 1 ORDER BY 1")
        ).all()
    assert [tuple(r) for r in rows] == [("ben@example.test", 1), ("boss@example.test", 2)]
