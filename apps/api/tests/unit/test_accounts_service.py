"""Account rules: setup, sign-in, reset and set-password, on in-memory rows.

Emails and passwords are made up. Links are read back from the fake mailer, as a user would
read them from the email.
"""

import copy
import hashlib
import re
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import jwt
import pytest
from fakes import FakeAccountTokens, FakeStore

from reports_app.auth.models import CurrentUser, Role
from reports_app.auth.passwords import hash_password
from reports_app.auth.tokens import TOKEN_SECRET_ENV, api_validator
from reports_app.domain.entities import AccountToken, User
from reports_app.errors import AppError, ErrorCode
from reports_app.mail.senders import EmailNotSent
from reports_app.services.accounts import AccountService, AccountSettings, normalize_email

SECRET = "s" * 40
SETUP_CODE = "c" * 40
PASSWORD = "a long enough password"
START = datetime(2026, 1, 1, 12, tzinfo=UTC)


class Mailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = False

    def send(self, to: str, subject: str, body: str) -> None:
        if self.fail:
            raise EmailNotSent
        self.sent.append((to, subject, body))

    def last_token(self) -> str:
        match = re.search(r"#token=(\S+)", self.sent[-1][2])
        assert match
        return match[1]


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def mailer() -> Mailer:
    return Mailer()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(db: FakeStore, mailer: Mailer, clock: Clock) -> AccountService:
    settings = AccountSettings(SECRET, SETUP_CODE, "https://reports.example.test")
    return AccountService(db.new_uow, mailer, settings, now=clock)


def add_user(
    db: FakeStore, email: str, *, role: str = "Consultant", status: str = "active"
) -> User:
    user = User(email=email, role=role, status=status, invited_by=None)
    if status != "invited":
        user.password_hash = hash_password(PASSWORD)
        user.credentials_changed_at = START - timedelta(days=1)
    db.users[user.id] = user
    return user


def error_code(excinfo: pytest.ExceptionInfo[AppError]) -> ErrorCode:
    return excinfo.value.code


# --- emails ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" Ana@Example.TEST ", "ana@example.test"),
        ("a.b+c@sub.example.test", "a.b+c@sub.example.test"),
    ],
)
def test_an_email_is_trimmed_and_lowercased(raw: str, expected: str) -> None:
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "ana",
        "ana@",
        "@example.test",
        "ana@example",
        "a na@example.test",
        "ana@@example.test",
        "ana@example.test\nBcc: x@example.test",
        "a" * 250 + "@example.test",
    ],
)
def test_a_bad_email_is_refused(raw: str) -> None:
    with pytest.raises(AppError) as excinfo:
        normalize_email(raw)
    assert error_code(excinfo) == ErrorCode.INVALID_EMAIL


# --- setup ---


def test_setup_is_open_until_a_manager_is_active(service: AccountService, db: FakeStore) -> None:
    assert service.setup_is_open()
    add_user(db, "boss@example.test", role="Manager")
    assert not service.setup_is_open()


def test_setup_invites_the_first_manager(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    service.set_up_first_manager(" Boss@Example.test ", SETUP_CODE)

    (user,) = db.users.values()
    assert (user.email, user.role, user.status, user.invited_by) == (
        "boss@example.test",
        "Manager",
        "invited",
        None,
    )
    (to, _, body) = mailer.sent[0]
    assert to == "boss@example.test"
    assert "https://reports.example.test/set-password#token=" in body
    (link,) = db.account_tokens.values()
    assert link.purpose == "invite"
    assert link.expires_at == START + timedelta(hours=48)
    # Only the hash is stored: the value in the email is nowhere in the row.
    assert link.token_hash == hashlib.sha256(mailer.last_token().encode()).digest()
    assert [e.action for e in db.audit_events] == ["account.setup"]


def test_setup_refuses_a_wrong_code_and_saves_nothing(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    with pytest.raises(AppError) as excinfo:
        service.set_up_first_manager("boss@example.test", "wrong")
    assert error_code(excinfo) == ErrorCode.SETUP_CODE_INVALID
    assert (db.users, mailer.sent) == ({}, [])


def test_setup_is_refused_once_a_manager_is_active(service: AccountService, db: FakeStore) -> None:
    add_user(db, "boss@example.test", role="Manager")
    with pytest.raises(AppError) as excinfo:
        service.set_up_first_manager("other@example.test", SETUP_CODE)
    assert error_code(excinfo) == ErrorCode.SETUP_CLOSED


def test_setup_again_sends_a_fresh_link_and_ends_the_old_one(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    service.set_up_first_manager("boss@example.test", SETUP_CODE)
    first = mailer.last_token()
    service.set_up_first_manager("boss@example.test", SETUP_CODE)

    assert len(db.users) == 1
    with pytest.raises(AppError) as excinfo:
        service.set_password(first, PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_LINK
    service.set_password(mailer.last_token(), PASSWORD)


def test_setup_refuses_an_email_that_has_another_account(
    service: AccountService, db: FakeStore
) -> None:
    add_user(db, "ana@example.test")  # an active Consultant
    with pytest.raises(AppError) as excinfo:
        service.set_up_first_manager("ana@example.test", SETUP_CODE)
    assert error_code(excinfo) == ErrorCode.ACCOUNT_EXISTS


def test_setup_saves_nothing_when_the_email_cannot_be_sent(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    mailer.fail = True
    with pytest.raises(AppError) as excinfo:
        service.set_up_first_manager("boss@example.test", SETUP_CODE)
    assert error_code(excinfo) == ErrorCode.EMAIL_NOT_SENT
    assert (db.users, db.account_tokens) == ({}, {})


def test_a_setup_link_is_refused_once_another_manager_is_active(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    # A leaked setup code used before the real first Manager finished: that link must die.
    service.set_up_first_manager("intruder@example.test", SETUP_CODE)
    add_user(db, "boss@example.test", role="Manager")

    with pytest.raises(AppError) as excinfo:
        service.set_password(mailer.last_token(), PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_LINK


# --- set password ---


def test_setting_the_password_activates_the_account(
    service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    service.set_up_first_manager("boss@example.test", SETUP_CODE)
    clock.now = START + timedelta(hours=47)
    service.set_password(mailer.last_token(), PASSWORD)

    (user,) = db.users.values()
    assert user.status == "active"
    assert user.credentials_changed_at == clock.now
    assert user.password_hash and PASSWORD not in user.password_hash
    assert [e.action for e in db.audit_events][-1] == "account.activated"


def test_a_link_works_once(service: AccountService, mailer: Mailer) -> None:
    service.set_up_first_manager("boss@example.test", SETUP_CODE)
    token = mailer.last_token()
    service.set_password(token, PASSWORD)
    with pytest.raises(AppError) as excinfo:
        service.set_password(token, PASSWORD + " again")
    assert error_code(excinfo) == ErrorCode.INVALID_LINK


def test_an_expired_link_is_refused(service: AccountService, mailer: Mailer, clock: Clock) -> None:
    service.set_up_first_manager("boss@example.test", SETUP_CODE)
    clock.now = START + timedelta(hours=48)
    with pytest.raises(AppError) as excinfo:
        service.set_password(mailer.last_token(), PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_LINK


@pytest.mark.parametrize("token", ["", "unknown", "x" * 500])
def test_an_unknown_link_is_refused(service: AccountService, token: str) -> None:
    with pytest.raises(AppError) as excinfo:
        service.set_password(token, PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_LINK


def test_a_blocked_user_cannot_use_a_link(service: AccountService, db: FakeStore) -> None:
    user = add_user(db, "ana@example.test", status="blocked")
    link = AccountToken(
        user_id=user.id,
        purpose="reset",
        token_hash=hashlib.sha256(b"value").digest(),
        expires_at=START + timedelta(hours=1),
    )
    db.account_tokens[link.id] = link
    with pytest.raises(AppError) as excinfo:
        service.set_password("value", PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_LINK


def test_a_weak_password_is_refused_and_the_link_still_works(
    service: AccountService, mailer: Mailer
) -> None:
    service.set_up_first_manager("boss@example.test", SETUP_CODE)
    with pytest.raises(AppError) as excinfo:
        service.set_password(mailer.last_token(), "short")
    assert error_code(excinfo) == ErrorCode.WEAK_PASSWORD
    service.set_password(mailer.last_token(), PASSWORD)


# --- sign-in ---


def test_sign_in_returns_a_token_for_the_user(
    service: AccountService, db: FakeStore, clock: Clock
) -> None:
    clock.now = datetime.now(UTC)  # the validator checks expiry against the real clock
    user = add_user(db, "ana@example.test")
    signed_in = service.sign_in(" ANA@example.test", PASSWORD)

    checked = api_validator({TOKEN_SECRET_ENV: SECRET}).validate(signed_in.access_token)
    assert checked.oid == str(user.id)
    assert (signed_in.email, signed_in.role) == ("ana@example.test", "Consultant")


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("ana@example.test", "the wrong password!!"),
        ("nobody@example.test", PASSWORD),
        ("ana@example.test", "x" * 10_000),
    ],
)
def test_a_wrong_password_and_an_unknown_email_get_the_same_answer(
    service: AccountService, db: FakeStore, email: str, password: str
) -> None:
    add_user(db, "ana@example.test")
    with pytest.raises(AppError) as excinfo:
        service.sign_in(email, password)
    assert (excinfo.value.code, excinfo.value.status_code) == (ErrorCode.INVALID_CREDENTIALS, 401)


def test_an_unknown_email_still_costs_one_password_check(
    service: AccountService,
) -> None:
    with (
        patch("reports_app.services.accounts.check_against_dummy") as dummy,
        pytest.raises(AppError),
    ):
        service.sign_in("nobody@example.test", PASSWORD)
    dummy.assert_called_once()


def test_an_invited_account_cannot_sign_in_yet(service: AccountService, db: FakeStore) -> None:
    add_user(db, "ana@example.test", status="invited")
    with pytest.raises(AppError) as excinfo:
        service.sign_in("ana@example.test", PASSWORD)
    assert error_code(excinfo) == ErrorCode.INVALID_CREDENTIALS


def test_a_blocked_account_is_told_only_after_the_right_password(
    service: AccountService, db: FakeStore
) -> None:
    add_user(db, "ana@example.test", status="blocked")
    with pytest.raises(AppError) as wrong:
        service.sign_in("ana@example.test", "the wrong password!!")
    assert error_code(wrong) == ErrorCode.INVALID_CREDENTIALS
    with pytest.raises(AppError) as right:
        service.sign_in("ana@example.test", PASSWORD)
    assert error_code(right) == ErrorCode.ACCOUNT_BLOCKED


# --- forgot password ---


def test_a_reset_link_goes_to_an_active_account(
    service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    user = add_user(db, "ana@example.test")
    service.send_reset_link("Ana@example.test")

    (link,) = db.account_tokens.values()
    assert (link.user_id, link.purpose, link.expires_at) == (
        user.id,
        "reset",
        START + timedelta(hours=1),
    )
    clock.now = START + timedelta(minutes=30)
    service.set_password(mailer.last_token(), "a brand new long password")
    assert db.users[user.id].credentials_changed_at == clock.now
    assert [e.action for e in db.audit_events] == ["account.password_reset"]


def test_a_reset_by_one_account_leaves_another_signed_in_account_alone(
    service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    # One browser: A is signed in, then B opens B's own reset link there.
    clock.now = datetime.now(UTC) - timedelta(seconds=10)  # the validator uses the real clock
    a = add_user(db, "a@example.test")
    b = add_user(db, "b@example.test")
    signed_in_a = service.sign_in("a@example.test", PASSWORD)
    signed_in_b = service.sign_in("b@example.test", PASSWORD)
    session_a = api_validator({TOKEN_SECRET_ENV: SECRET}).validate(signed_in_a.access_token)
    session_b = api_validator({TOKEN_SECRET_ENV: SECRET}).validate(signed_in_b.access_token)

    clock.now += timedelta(seconds=5)
    service.send_reset_link("b@example.test")
    service.set_password(mailer.last_token(), "a brand new long password")

    assert service.check_session(session_a).oid == str(a.id)
    with pytest.raises(AppError):
        service.check_session(session_b)
    assert db.users[b.id].credentials_changed_at == clock.now


@pytest.mark.parametrize("status", ["invited", "blocked"])
def test_no_reset_link_for_an_account_that_is_not_active(
    service: AccountService, db: FakeStore, mailer: Mailer, status: str
) -> None:
    add_user(db, "ana@example.test", status=status)
    service.send_reset_link("ana@example.test")
    assert (mailer.sent, db.account_tokens) == ([], {})


@pytest.mark.parametrize("email", ["nobody@example.test", "not an email"])
def test_a_reset_for_an_unknown_or_bad_email_does_nothing_and_raises_nothing(
    service: AccountService, mailer: Mailer, email: str
) -> None:
    service.send_reset_link(email)
    assert mailer.sent == []


def test_a_reset_that_cannot_be_emailed_saves_nothing_and_raises_nothing(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    add_user(db, "ana@example.test")
    mailer.fail = True
    service.send_reset_link("ana@example.test")  # runs after the answer: it must not raise
    assert db.account_tokens == {}


# --- a link is used once ---


def reset_link_for(
    service: AccountService, db: FakeStore, mailer: Mailer, email: str = "ana@example.test"
) -> tuple[User, AccountToken, str]:
    user = add_user(db, email)
    service.send_reset_link(email)
    (link,) = db.account_tokens.values()
    return user, link, mailer.last_token()


def test_a_second_use_of_a_link_saves_nothing(
    service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    user, _, token = reset_link_for(service, db, mailer)
    service.set_password(token, "the first new password")
    stored = (user.password_hash, user.credentials_changed_at, len(db.audit_events))

    clock.now = START + timedelta(minutes=5)
    with pytest.raises(AppError) as excinfo:
        service.set_password(token, "the second new password")

    assert error_code(excinfo) == ErrorCode.INVALID_LINK
    assert (user.password_hash, user.credentials_changed_at, len(db.audit_events)) == stored


def test_of_two_uses_in_a_row_only_the_first_takes_the_link(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    _, link, _ = reset_link_for(service, db, mailer)
    first_time = START + timedelta(minutes=1)

    with db.new_uow() as first:
        assert first.account_tokens.consume(link.id, first_time) is True
        first.commit()
    with db.new_uow() as second:
        assert second.account_tokens.consume(link.id, START + timedelta(minutes=2)) is False
        second.commit()

    assert db.account_tokens[link.id].used_at == first_time


def test_a_link_used_between_the_check_and_the_consume_is_refused_and_nothing_is_saved(
    service: AccountService, db: FakeStore, mailer: Mailer
) -> None:
    # The race: this request read the link as unused, and another request used it before the
    # consume. The first read is simulated with a stale copy.
    user, link, token = reset_link_for(service, db, mailer)
    service.set_password(token, "the first new password")
    stored = (user.password_hash, user.credentials_changed_at, len(db.audit_events))
    stale = copy.copy(link)
    stale.used_at = None

    with (
        patch.object(FakeAccountTokens, "get_by_hash", lambda self, token_hash: stale),
        pytest.raises(AppError) as excinfo,
    ):
        service.set_password(token, "the second new password")

    assert error_code(excinfo) == ErrorCode.INVALID_LINK
    assert (user.password_hash, user.credentials_changed_at, len(db.audit_events)) == stored


def test_an_expired_link_is_refused_by_the_consume_itself(
    service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    user, link, token = reset_link_for(service, db, mailer)
    stale = copy.copy(link)
    stale.expires_at = START + timedelta(days=1)  # what the first read saw
    before = user.password_hash
    clock.now = START + timedelta(hours=2)  # the saved link expired after one hour

    with (
        patch.object(FakeAccountTokens, "get_by_hash", lambda self, token_hash: stale),
        pytest.raises(AppError) as excinfo,
    ):
        service.set_password(token, "a brand new long password")

    assert error_code(excinfo) == ErrorCode.INVALID_LINK
    assert db.account_tokens[link.id].used_at is None
    assert user.password_hash == before


# --- a session from the same second as a change is refused ---

CHANGES = ["reset", "block", "logout"]


def change_credentials(
    kind: str, service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock, at: datetime
) -> tuple[User, str]:
    """Makes the change at `at` and returns the account and the password it now has."""
    clock.now = at
    ana = add_user(db, "ana@example.test")
    if kind == "reset":
        service.send_reset_link(ana.email)
        service.set_password(mailer.last_token(), "a brand new long password")
        return ana, "a brand new long password"
    if kind == "block":
        boss = add_user(db, "boss@example.test", role="Manager")
        manager = CurrentUser(str(boss.id), "", "", frozenset({Role.MANAGER}))
        service.block(manager, ana.id)
        service.unblock(manager, ana.id)  # active again, so only the time can refuse a session
        return ana, PASSWORD
    service.sign_out(CurrentUser(str(ana.id), "", "", frozenset({Role.CONSULTANT})))
    return ana, PASSWORD


def session_of(user: User, issued_at: int) -> CurrentUser:
    return CurrentUser(str(user.id), "", "", frozenset(), issued_at=issued_at)


@pytest.mark.parametrize("kind", CHANGES)
def test_a_session_from_the_same_second_as_the_change_is_refused(
    kind: str, service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    ana, _ = change_credentials(
        kind, service, db, mailer, clock, START + timedelta(milliseconds=400)
    )
    with pytest.raises(AppError) as excinfo:
        service.check_session(session_of(ana, int(START.timestamp())))
    assert error_code(excinfo) == ErrorCode.UNAUTHENTICATED


@pytest.mark.parametrize("kind", CHANGES)
def test_a_sign_in_right_after_the_change_works(
    kind: str, service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    ana, password = change_credentials(
        kind, service, db, mailer, clock, START + timedelta(milliseconds=400)
    )
    signed_in = service.sign_in(ana.email, password)

    claims = jwt.decode(signed_in.access_token, options={"verify_signature": False})
    assert claims["iat"] == int(START.timestamp()) + 1  # the next whole second
    service.check_session(session_of(ana, claims["iat"]))


@pytest.mark.parametrize("kind", CHANGES)
def test_the_token_library_accepts_an_issue_time_one_second_ahead(
    kind: str, service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    # On the real clock, so the library's own check of `iat` runs.
    now = datetime.now(UTC).replace(microsecond=400_000)
    ana, password = change_credentials(kind, service, db, mailer, clock, now)
    signed_in = service.sign_in(ana.email, password)

    checked = api_validator({TOKEN_SECRET_ENV: SECRET}).validate(signed_in.access_token)
    assert service.check_session(checked).oid == str(ana.id)


@pytest.mark.parametrize("kind", CHANGES)
def test_a_change_on_a_whole_second_does_not_refuse_that_second(
    kind: str, service: AccountService, db: FakeStore, mailer: Mailer, clock: Clock
) -> None:
    ana, _ = change_credentials(kind, service, db, mailer, clock, START)
    service.check_session(session_of(ana, int(START.timestamp())))
