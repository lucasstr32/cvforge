"""Manager account actions and the per-request account check, on in-memory rows.

Emails and passwords are made up. Links are read back from the recording mailer.
"""

import re
import time
from datetime import UTC, datetime, timedelta

import pytest
from fakes import TEST_TOKEN_SECRET, FakeStore, RecordingMailer, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.auth.passwords import hash_password
from reports_app.auth.tokens import TOKEN_SECRET_ENV, api_validator, issue_token
from reports_app.domain.entities import AccountToken, Position, User
from reports_app.errors import AppError, ErrorCode
from reports_app.services.accounts import (
    AccountService,
    AccountSettings,
    ActiveAccountValidator,
)

PASSWORD = "a long enough password"


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def mailer() -> RecordingMailer:
    return RecordingMailer()


@pytest.fixture
def service(db: FakeStore, mailer: RecordingMailer) -> AccountService:
    settings = AccountSettings(TEST_TOKEN_SECRET, "c" * 40, "https://reports.example.test")
    return AccountService(db.new_uow, mailer, settings)


def add_user(
    db: FakeStore, email: str, *, role: str = "Consultant", status: str = "active"
) -> User:
    user = User(email=email, role=role, status=status)
    if status != "invited":
        user.password_hash = hash_password(PASSWORD)
        user.credentials_changed_at = datetime.now(UTC) - timedelta(days=1)
    db.users[user.id] = user
    return user


def as_actor(user: User) -> CurrentUser:
    return CurrentUser(str(user.id), user.email, user.email, frozenset({Role(user.role)}))


def last_token(mailer: RecordingMailer) -> str:
    match = re.search(r"#token=(\S+)", mailer.sent[-1][2])
    assert match
    return match[1]


# --- invitations ---


def test_a_manager_invites_a_consultant(
    service: AccountService, db: FakeStore, mailer: RecordingMailer
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    invited = service.invite(as_actor(boss), " Ana@Example.test", "Consultant")

    user = db.users[invited]
    assert (user.email, user.role, user.status, user.invited_by) == (
        "ana@example.test",
        "Consultant",
        "invited",
        boss.id,
    )
    (to, _, body) = mailer.sent[0]
    assert to == "ana@example.test"
    assert "Consultant" in body
    service.set_password(last_token(mailer), PASSWORD)
    assert db.users[invited].status == "active"
    assert [e.action for e in db.audit_events] == ["account.invited", "account.activated"]
    assert db.audit_events[0].actor_oid == str(boss.id)


def test_inviting_an_invited_email_again_sends_a_fresh_link_with_the_new_role(
    service: AccountService, db: FakeStore, mailer: RecordingMailer
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    first_id = service.invite(as_actor(boss), "ana@example.test", "Consultant")
    first = last_token(mailer)
    second_id = service.invite(as_actor(boss), "ana@example.test", "Manager")

    assert first_id == second_id
    assert db.users[first_id].role == "Manager"
    with pytest.raises(AppError) as excinfo:
        service.set_password(first, PASSWORD)
    assert excinfo.value.code == ErrorCode.INVALID_LINK
    service.set_password(last_token(mailer), PASSWORD)


@pytest.mark.parametrize("status", ["active", "blocked"])
def test_an_email_with_an_account_cannot_be_invited(
    service: AccountService, db: FakeStore, status: str
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    add_user(db, "ana@example.test", status=status)
    with pytest.raises(AppError) as excinfo:
        service.invite(as_actor(boss), "ana@example.test", "Consultant")
    assert excinfo.value.code == ErrorCode.ACCOUNT_EXISTS


def test_an_invitation_that_cannot_be_emailed_saves_nothing(
    db: FakeStore,
) -> None:
    class BrokenMailer:
        def send(self, to: str, subject: str, body: str) -> None:
            from reports_app.mail.senders import EmailNotSent

            raise EmailNotSent

    settings = AccountSettings(TEST_TOKEN_SECRET, "c" * 40, "https://reports.example.test")
    service = AccountService(db.new_uow, BrokenMailer(), settings)
    boss = add_user(db, "boss@example.test", role="Manager")
    with pytest.raises(AppError) as excinfo:
        service.invite(as_actor(boss), "ana@example.test", "Consultant")
    assert excinfo.value.code == ErrorCode.EMAIL_NOT_SENT
    assert list(db.users) == [boss.id]


# --- block and unblock ---


def test_blocking_ends_open_links_and_old_sessions(
    service: AccountService, db: FakeStore, mailer: RecordingMailer
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    invited = service.invite(as_actor(boss), "ana@example.test", "Consultant")
    service.block(as_actor(boss), invited)

    assert db.users[invited].status == "blocked"
    with pytest.raises(AppError) as excinfo:
        service.set_password(last_token(mailer), PASSWORD)
    assert excinfo.value.code == ErrorCode.INVALID_LINK
    assert [e.action for e in db.audit_events][-1] == "account.blocked"


def test_unblocking_restores_the_status_the_account_had(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    active = add_user(db, "ana@example.test")
    invited = add_user(db, "ben@example.test", status="invited")
    for user in (active, invited):
        service.block(as_actor(boss), user.id)
        service.unblock(as_actor(boss), user.id)

    # An invited account goes back to invited: its old links stay ended, so it needs a new
    # invitation.
    assert (db.users[active.id].status, db.users[invited.id].status) == ("active", "invited")
    assert [e.action for e in db.audit_events][-1] == "account.unblocked"


def test_a_manager_can_block_another_manager(service: AccountService, db: FakeStore) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    other = add_user(db, "other@example.test", role="Manager")
    service.block(as_actor(boss), other.id)
    assert db.users[other.id].status == "blocked"


@pytest.mark.parametrize("action", ["block", "unblock"])
def test_a_manager_cannot_change_their_own_account(
    service: AccountService, db: FakeStore, action: str
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    with pytest.raises(AppError) as excinfo:
        getattr(service, action)(as_actor(boss), boss.id)
    assert excinfo.value.code == ErrorCode.OWN_ACCOUNT
    assert db.users[boss.id].status == "active"


def test_an_unknown_account_is_not_found(service: AccountService, db: FakeStore) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    with pytest.raises(AppError) as excinfo:
        service.block(as_actor(boss), User(email="x@example.test", role="Consultant").id)
    assert excinfo.value.code == ErrorCode.ACCOUNT_NOT_FOUND


def test_accounts_are_listed(service: AccountService, db: FakeStore) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    assert [u.id for u in service.list_accounts()] == [boss.id, ana.id]


# --- delete and change role ---


def add_position(db: FakeStore, created_by: str) -> Position:
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email=created_by)
    db.positions[position.id] = position
    return position


def test_deleting_an_account_removes_it_and_its_links(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    link = AccountToken(
        user_id=ana.id, purpose="reset", token_hash=b"h", expires_at=datetime.now(UTC)
    )
    db.account_tokens[link.id] = link

    service.delete(as_actor(boss), ana.id)

    assert ana.id not in db.users
    assert boss.id in db.users
    assert db.account_tokens == {}


def test_deleting_an_account_gives_its_positions_to_the_actor(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    add_user(db, "ben@example.test")
    mine = [add_position(db, "ana@example.test"), add_position(db, "ana@example.test")]
    bens = add_position(db, "ben@example.test")

    moved = service.delete(as_actor(boss), ana.id)

    assert moved == 2
    assert [p.created_by_email for p in mine] == ["boss@example.test"] * 2
    assert bens.created_by_email == "ben@example.test"
    [event] = db.audit_events
    assert event.action == "account.deleted"
    assert event.actor_oid == str(boss.id)
    assert event.details == {"positions_reassigned": 2}


def test_a_deleted_accounts_session_is_refused(service: AccountService, db: FakeStore) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    token = token_for(ana)
    make_validator(service).validate(token)

    service.delete(as_actor(boss), ana.id)

    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(token)
    assert excinfo.value.code == ErrorCode.UNAUTHENTICATED


@pytest.mark.parametrize("action", ["delete", "change_role"])
def test_a_manager_cannot_delete_or_change_their_own_account(
    service: AccountService, db: FakeStore, action: str
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    args = ("Consultant",) if action == "change_role" else ()
    with pytest.raises(AppError) as excinfo:
        getattr(service, action)(as_actor(boss), boss.id, *args)
    assert excinfo.value.code == ErrorCode.OWN_ACCOUNT
    assert (db.users[boss.id].role, db.audit_events) == ("Manager", [])


@pytest.mark.parametrize("action", ["delete", "change_role"])
def test_deleting_or_changing_an_unknown_account_is_not_found(
    service: AccountService, db: FakeStore, action: str
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    args = ("Manager",) if action == "change_role" else ()
    with pytest.raises(AppError) as excinfo:
        getattr(service, action)(
            as_actor(boss), User(email="x@example.test", role="Manager").id, *args
        )
    assert excinfo.value.code == ErrorCode.ACCOUNT_NOT_FOUND


def test_a_manager_can_delete_another_manager_while_one_stays(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    other = add_user(db, "other@example.test", role="Manager")
    service.delete(as_actor(boss), other.id)
    assert other.id not in db.users


def stale_actor_with_one_manager_left(db: FakeStore) -> tuple[CurrentUser, User]:
    """The race: the actor was blocked by another Manager after their request was accepted, so
    the target is the only active Manager, though the actor's token was valid a moment ago."""
    actor = add_user(db, "boss@example.test", role="Manager")
    target = add_user(db, "other@example.test", role="Manager")
    stale = as_actor(actor)
    actor.status = "blocked"
    return stale, target


@pytest.mark.parametrize("action", ["block", "delete", "demote"])
def test_the_last_active_manager_cannot_be_removed(
    service: AccountService, db: FakeStore, action: str
) -> None:
    actor, target = stale_actor_with_one_manager_left(db)
    calls = {
        "block": lambda: service.block(actor, target.id),
        "delete": lambda: service.delete(actor, target.id),
        "demote": lambda: service.change_role(actor, target.id, "Consultant"),
    }
    with pytest.raises(AppError) as excinfo:
        calls[action]()
    assert (excinfo.value.code, excinfo.value.status_code) == (ErrorCode.LAST_MANAGER, 409)
    assert (db.users[target.id].status, db.users[target.id].role) == ("active", "Manager")
    assert db.audit_events == []


def test_a_manager_can_be_demoted_while_another_is_active(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    other = add_user(db, "other@example.test", role="Manager")
    service.change_role(as_actor(boss), other.id, "Consultant")
    assert db.users[other.id].role == "Consultant"


def test_a_promoted_consultant_is_a_manager_on_the_next_request(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    token = token_for(ana)
    assert make_validator(service).validate(token).roles == frozenset({Role.CONSULTANT})

    service.change_role(as_actor(boss), ana.id, "Manager")

    assert make_validator(service).validate(token).roles == frozenset({Role.MANAGER})
    [event] = db.audit_events
    assert (event.action, event.details) == ("account.role_changed", {"as_manager": True})


def test_an_unchanged_role_writes_no_audit_event(service: AccountService, db: FakeStore) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    service.change_role(as_actor(boss), ana.id, "Consultant")
    assert db.audit_events == []


# --- the account check on every request ---


def make_validator(service: AccountService) -> ActiveAccountValidator:
    return ActiveAccountValidator(api_validator({TOKEN_SECRET_ENV: TEST_TOKEN_SECRET}), service)


def token_for(user: User, issued: int | None = None) -> str:
    return issue_token(TEST_TOKEN_SECRET, user, issued or int(time.time()))


def test_an_active_account_passes_with_its_stored_role(
    service: AccountService, db: FakeStore
) -> None:
    user = add_user(db, "ana@example.test")
    checked = make_validator(service).validate(token_for(user))
    assert (checked.oid, checked.email, checked.roles) == (
        str(user.id),
        "ana@example.test",
        frozenset({Role.CONSULTANT}),
    )


def test_a_blocked_account_is_refused_on_its_next_request(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    user = add_user(db, "ana@example.test")
    token = token_for(user)
    make_validator(service).validate(token)

    service.block(as_actor(boss), user.id)
    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(token)
    assert (excinfo.value.code, excinfo.value.status_code) == (ErrorCode.ACCOUNT_BLOCKED, 401)


def test_a_session_from_before_a_block_stays_ended_after_unblock(
    service: AccountService, db: FakeStore
) -> None:
    boss = add_user(db, "boss@example.test", role="Manager")
    user = add_user(db, "ana@example.test")
    old_token = token_for(user, int(time.time()) - 60)
    service.block(as_actor(boss), user.id)
    service.unblock(as_actor(boss), user.id)

    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(old_token)
    assert excinfo.value.code == ErrorCode.UNAUTHENTICATED
    # A new sign-in works: sign_in dates it the next second if the block was in this second.
    make_validator(service).validate(token_for(user, int(time.time()) + 1))


def test_a_session_from_before_a_password_change_is_refused(
    service: AccountService, db: FakeStore
) -> None:
    user = add_user(db, "ana@example.test")
    old_token = token_for(user, int(time.time()) - 60)
    user.credentials_changed_at = datetime.now(UTC)
    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(old_token)
    assert excinfo.value.code == ErrorCode.UNAUTHENTICATED


def test_a_session_from_the_same_second_as_the_change_is_refused(
    service: AccountService, db: FakeStore
) -> None:
    user = add_user(db, "ana@example.test")
    now = datetime.now(UTC).replace(microsecond=900_000)
    user.credentials_changed_at = now
    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(token_for(user, int(now.timestamp())))
    assert excinfo.value.code == ErrorCode.UNAUTHENTICATED
    make_validator(service).validate(token_for(user, int(now.timestamp()) + 1))


def test_a_token_for_an_account_that_does_not_exist_is_refused(service: AccountService) -> None:
    ghost = User(email="ghost@example.test", role="Manager", status="active")
    with pytest.raises(AppError) as excinfo:
        make_validator(service).validate(token_for(ghost))
    assert excinfo.value.code == ErrorCode.UNAUTHENTICATED


# --- the routes ---


@pytest.fixture
def client_and_users(db: FakeStore, mailer: RecordingMailer) -> tuple[TestClient, User, User]:
    settings = AccountSettings(TEST_TOKEN_SECRET, "c" * 40, "https://reports.example.test")
    service = AccountService(db.new_uow, mailer, settings)
    app = make_app(make_validator(service), db, mailer=mailer)
    boss = add_user(db, "boss@example.test", role="Manager")
    ana = add_user(db, "ana@example.test")
    return TestClient(app), boss, ana


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(user)}"}


def test_a_manager_lists_invites_and_blocks_through_the_api(
    client_and_users: tuple[TestClient, User, User], mailer: RecordingMailer
) -> None:
    client, boss, ana = client_and_users

    listed = client.get("/accounts", headers=auth(boss)).json()
    assert [(a["email"], a["role"], a["status"]) for a in listed] == [
        ("boss@example.test", "Manager", "active"),
        ("ana@example.test", "Consultant", "active"),
    ]
    assert "password_hash" not in listed[0]

    response = client.post(
        "/accounts/invitations",
        json={"email": "ben@example.test", "role": "Manager"},
        headers=auth(boss),
    )
    assert response.status_code == 202
    assert mailer.sent[-1][0] == "ben@example.test"

    ana_token = auth(ana)
    assert client.get("/positions", headers=ana_token).status_code == 200
    assert client.post(f"/accounts/{ana.id}/block", headers=auth(boss)).status_code == 204
    blocked = client.get("/positions", headers=ana_token)
    assert (blocked.status_code, blocked.json()["code"]) == (401, "ACCOUNT_BLOCKED")
    assert client.post(f"/accounts/{ana.id}/unblock", headers=auth(boss)).status_code == 204


def test_blocking_yourself_through_the_api_is_refused(
    client_and_users: tuple[TestClient, User, User],
) -> None:
    client, boss, _ = client_and_users
    response = client.post(f"/accounts/{boss.id}/block", headers=auth(boss))
    assert (response.status_code, response.json()["code"]) == (409, "OWN_ACCOUNT")


def test_a_manager_deletes_and_changes_roles_through_the_api(
    client_and_users: tuple[TestClient, User, User], db: FakeStore
) -> None:
    client, boss, ana = client_and_users
    add_position(db, "ana@example.test")

    changed = client.post(f"/accounts/{ana.id}/role", json={"role": "Manager"}, headers=auth(boss))
    assert changed.status_code == 204
    assert db.users[ana.id].role == "Manager"
    bad = client.post(f"/accounts/{ana.id}/role", json={"role": "Boss"}, headers=auth(boss))
    assert (bad.status_code, bad.json()["code"]) == (400, "INVALID_INPUT")

    deleted = client.delete(f"/accounts/{ana.id}", headers=auth(boss))
    assert (deleted.status_code, deleted.json()) == (200, {"positions_reassigned": 1})
    assert ana.id not in db.users


def test_deleting_yourself_through_the_api_is_refused(
    client_and_users: tuple[TestClient, User, User],
) -> None:
    client, boss, _ = client_and_users
    response = client.delete(f"/accounts/{boss.id}", headers=auth(boss))
    assert (response.status_code, response.json()["code"]) == (409, "OWN_ACCOUNT")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/accounts"),
        ("delete", "/accounts/00000000-0000-0000-0000-000000000001"),
        ("post", "/accounts/00000000-0000-0000-0000-000000000001/role"),
        ("post", "/accounts/invitations"),
        ("post", "/accounts/00000000-0000-0000-0000-000000000001/block"),
        ("post", "/accounts/00000000-0000-0000-0000-000000000001/unblock"),
    ],
)
def test_a_consultant_gets_403_on_every_account_route(
    client_and_users: tuple[TestClient, User, User], method: str, path: str
) -> None:
    client, _, ana = client_and_users
    body = {"email": "ben@example.test", "role": "Consultant"}
    response = getattr(client, method)(
        path, headers=auth(ana), **({"json": body} if method == "post" else {})
    )
    assert response.status_code == 403


def test_invitations_are_limited_per_manager(
    client_and_users: tuple[TestClient, User, User],
) -> None:
    client, boss, _ = client_and_users
    headers = auth(boss)
    codes = [
        client.post(
            "/accounts/invitations",
            json={"email": f"user{i}@example.test", "role": "Consultant"},
            headers=headers,
        ).status_code
        for i in range(31)
    ]
    assert codes == [202] * 30 + [429]
