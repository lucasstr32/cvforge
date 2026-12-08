"""The public sign-in and account routes, through the real app on in-memory rows.

Emails, passwords and codes are made up. Links are read back from the recording mailer.
"""

import io
import logging
import re
import time
from collections.abc import Iterator

import pytest
from fakes import (
    TEST_SETUP_CODE,
    TEST_TOKEN_SECRET,
    FakeStore,
    RecordingMailer,
    make_app,
)
from fastapi.testclient import TestClient
from test_route_guards import FakeValidator

from reports_app.auth.passwords import hash_password
from reports_app.auth.tokens import TOKEN_SECRET_ENV, api_validator, issue_token
from reports_app.domain.entities import User
from reports_app.observability.logging import clear_log_context, configure_logging
from reports_app.services.accounts import (
    AccountService,
    AccountSettings,
    ActiveAccountValidator,
)

PASSWORD = "a long enough password"
EMAIL = "ana@example.test"


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def mailer() -> RecordingMailer:
    return RecordingMailer()


@pytest.fixture
def client(db: FakeStore, mailer: RecordingMailer) -> TestClient:
    return TestClient(make_app(FakeValidator(), db, mailer=mailer))


def add_active_user(db: FakeStore, email: str = EMAIL, role: str = "Consultant") -> User:
    user = User(email=email, role=role, status="active", password_hash=hash_password(PASSWORD))
    db.users[user.id] = user
    return user


def last_token(mailer: RecordingMailer) -> str:
    match = re.search(r"#token=(\S+)", mailer.sent[-1][2])
    assert match
    return match[1]


def code_of(response: object) -> str:
    return response.json()["code"]  # type: ignore[attr-defined, no-any-return]


# --- the happy path, as the web app will call it ---


def test_setup_then_set_password_then_sign_in(client: TestClient, mailer: RecordingMailer) -> None:
    assert client.get("/auth/setup").json() == {"open": True}

    response = client.post("/auth/setup", json={"email": EMAIL, "code": TEST_SETUP_CODE})
    assert response.status_code == 202

    response = client.post(
        "/auth/set-password", json={"token": last_token(mailer), "password": PASSWORD}
    )
    assert response.status_code == 204
    assert client.get("/auth/setup").json() == {"open": False}

    response = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == 8 * 3600
    assert body["user"]["email"] == EMAIL
    assert body["user"]["role"] == "Manager"
    user = api_validator({TOKEN_SECRET_ENV: "t" * 40}).validate(body["access_token"])
    assert user.oid == body["user"]["id"]


def test_the_public_routes_need_no_token(client: TestClient) -> None:
    assert client.get("/auth/setup").status_code == 200
    response = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert code_of(response) == "INVALID_CREDENTIALS"


# --- answers that must not tell who has an account ---


def test_login_gives_one_answer_for_an_unknown_email_and_a_wrong_password(
    client: TestClient, db: FakeStore
) -> None:
    add_active_user(db)
    unknown = client.post(
        "/auth/login", json={"email": "nobody@example.test", "password": PASSWORD}
    )
    wrong = client.post("/auth/login", json={"email": EMAIL, "password": "the wrong password!!"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["message"] == wrong.json()["message"]


def test_forgot_password_answers_the_same_for_any_email(
    client: TestClient, db: FakeStore, mailer: RecordingMailer
) -> None:
    add_active_user(db)
    known = client.post("/auth/forgot-password", json={"email": EMAIL})
    unknown = client.post("/auth/forgot-password", json={"email": "nobody@example.test"})
    bad = client.post("/auth/forgot-password", json={"email": "not an email"})

    assert known.status_code == unknown.status_code == bad.status_code == 202
    assert known.content == unknown.content == bad.content
    assert [to for to, _, _ in mailer.sent] == [EMAIL]  # sent after the answer


def test_a_bad_link_gets_invalid_link(client: TestClient) -> None:
    response = client.post("/auth/set-password", json={"token": "guess", "password": PASSWORD})
    assert (response.status_code, code_of(response)) == (400, "INVALID_LINK")


def test_a_missing_field_is_invalid_input(client: TestClient) -> None:
    response = client.post("/auth/login", json={"email": EMAIL})
    assert (response.status_code, code_of(response)) == (400, "INVALID_INPUT")


# --- rate limits ---


def test_login_is_limited_per_email(client: TestClient) -> None:
    attempt = {"email": EMAIL, "password": "the wrong password!!"}
    codes = [client.post("/auth/login", json=attempt).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    # Another email is not affected.
    other = client.post("/auth/login", json={**attempt, "email": "ben@example.test"})
    assert other.status_code == 401


def test_setup_is_limited_overall(client: TestClient) -> None:
    attempt = {"email": EMAIL, "code": "wrong"}
    codes = [client.post("/auth/setup", json=attempt).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]


def test_forgot_password_is_limited_per_email(client: TestClient) -> None:
    codes = [
        client.post("/auth/forgot-password", json={"email": EMAIL}).status_code for _ in range(4)
    ]
    assert codes == [202] * 3 + [429]


def test_set_password_is_limited_per_link(client: TestClient) -> None:
    attempt = {"token": "guess", "password": PASSWORD}
    codes = [client.post("/auth/set-password", json=attempt).status_code for _ in range(11)]
    assert codes == [400] * 10 + [429]


def test_junk_posts_do_not_block_a_real_link(client: TestClient, mailer: RecordingMailer) -> None:
    client.post("/auth/setup", json={"email": EMAIL, "code": TEST_SETUP_CODE})
    real_link = last_token(mailer)

    codes = [
        client.post(
            "/auth/set-password", json={"token": f"junk-{n}", "password": PASSWORD}
        ).status_code
        for n in range(30)
    ]

    assert codes == [400] * 30
    response = client.post("/auth/set-password", json={"token": real_link, "password": PASSWORD})
    assert response.status_code == 204


def test_set_password_has_an_overall_cap(client: TestClient) -> None:
    from reports_app.api.auth import SET_PASSWORD_OVERALL_PER_MINUTE

    def junk(n: int) -> int:
        return client.post(
            "/auth/set-password", json={"token": f"junk-{n}", "password": PASSWORD}
        ).status_code

    codes = [junk(n) for n in range(SET_PASSWORD_OVERALL_PER_MINUTE + 1)]
    assert codes == [400] * SET_PASSWORD_OVERALL_PER_MINUTE + [429]


# --- nothing personal or secret in the logs ---


@pytest.fixture
def logs() -> Iterator[io.StringIO]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    configure_logging(stream=stream, service="api")
    yield stream
    root.handlers, root.level = saved_handlers, saved_level
    clear_log_context()


def test_no_email_password_code_or_link_reaches_the_logs(
    client: TestClient, db: FakeStore, mailer: RecordingMailer, logs: io.StringIO
) -> None:
    client.post("/auth/setup", json={"email": EMAIL, "code": TEST_SETUP_CODE})
    token = last_token(mailer)
    client.post("/auth/set-password", json={"token": token, "password": PASSWORD})
    client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    client.post("/auth/login", json={"email": EMAIL, "password": "the wrong password!!"})
    client.post("/auth/forgot-password", json={"email": EMAIL})
    client.post("/auth/set-password", json={"token": last_token(mailer), "password": "short"})

    written = logs.getvalue()
    assert written  # the request lines are there
    for secret in (EMAIL, PASSWORD, "the wrong password!!", TEST_SETUP_CODE, token):
        assert secret not in written


# --- sign-out (it ends every session of the account, on every device) ---


@pytest.fixture
def signed_in_client(db: FakeStore, mailer: RecordingMailer) -> TestClient:
    """The real token and account check on every request, as in password mode."""
    settings = AccountSettings(TEST_TOKEN_SECRET, TEST_SETUP_CODE, "https://reports.example.test")
    service = AccountService(db.new_uow, mailer, settings)
    validator = ActiveAccountValidator(
        api_validator({TOKEN_SECRET_ENV: TEST_TOKEN_SECRET}), service
    )
    return TestClient(make_app(validator, db, mailer=mailer))


def bearer_for(user: User, issued: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(TEST_TOKEN_SECRET, user, issued)}"}


def a_second_ago() -> int:
    # A token from the same second as the sign-out is refused too (tested in the service
    # tests). These tests use an older one, so they do not depend on the clock's second.
    return int(time.time()) - 1


def test_logout_ends_the_session(signed_in_client: TestClient, db: FakeStore) -> None:
    headers = bearer_for(add_active_user(db), a_second_ago())
    assert signed_in_client.get("/me", headers=headers).status_code == 200

    assert signed_in_client.post("/auth/logout", headers=headers).status_code == 204

    response = signed_in_client.get("/me", headers=headers)
    assert (response.status_code, code_of(response)) == (401, "UNAUTHENTICATED")


def test_logout_ends_every_session_of_the_account_and_no_other(
    signed_in_client: TestClient, db: FakeStore
) -> None:
    ana = add_active_user(db)
    bob = add_active_user(db, "bob@example.test")
    laptop = bearer_for(ana, a_second_ago())
    phone = bearer_for(ana, a_second_ago() - 60)
    bobs = bearer_for(bob, a_second_ago())

    signed_in_client.post("/auth/logout", headers=laptop)

    assert signed_in_client.get("/me", headers=laptop).status_code == 401
    assert signed_in_client.get("/me", headers=phone).status_code == 401
    assert signed_in_client.get("/me", headers=bobs).status_code == 200


def test_signing_in_again_after_logout_works(signed_in_client: TestClient, db: FakeStore) -> None:
    signed_in_client.post("/auth/logout", headers=bearer_for(add_active_user(db), a_second_ago()))

    response = signed_in_client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert signed_in_client.get("/me", headers=headers).status_code == 200


def test_logout_without_a_token_is_refused(signed_in_client: TestClient, db: FakeStore) -> None:
    user = add_active_user(db)

    response = signed_in_client.post("/auth/logout")

    assert (response.status_code, code_of(response)) == (401, "UNAUTHENTICATED")
    assert user.credentials_changed_at is None
    assert db.audit_events == []


def test_logout_with_an_ended_session_is_refused(
    signed_in_client: TestClient, db: FakeStore
) -> None:
    headers = bearer_for(add_active_user(db), a_second_ago())
    signed_in_client.post("/auth/logout", headers=headers)

    response = signed_in_client.post("/auth/logout", headers=headers)

    assert (response.status_code, code_of(response)) == (401, "UNAUTHENTICATED")
    assert len(db.audit_events) == 1


def test_logout_saves_an_audit_event_with_ids_only(
    signed_in_client: TestClient, db: FakeStore
) -> None:
    user = add_active_user(db)
    signed_in_client.post("/auth/logout", headers=bearer_for(user, a_second_ago()))

    [event] = db.audit_events
    assert (event.action, event.actor_oid, event.entity_type, event.entity_id, event.details) == (
        "account.signed_out",
        str(user.id),
        "user",
        user.id,
        {},
    )


def test_logout_puts_no_email_or_token_in_the_logs(
    signed_in_client: TestClient, db: FakeStore, logs: io.StringIO
) -> None:
    headers = bearer_for(add_active_user(db), a_second_ago())
    signed_in_client.post("/auth/logout", headers=headers)

    written = logs.getvalue()
    assert "/auth/logout" in written  # the request line is there
    access_token = headers["Authorization"].removeprefix("Bearer ")
    for secret in (EMAIL, access_token):
        assert secret not in written
