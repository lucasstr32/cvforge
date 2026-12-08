"""The engine is built without connecting, so these tests need no database."""

from types import SimpleNamespace

import pytest
from sqlalchemy import Engine

from reports_app.config import DbSettings
from reports_app.persistence.engine import POSTGRES_TOKEN_SCOPE, SESSION_OPTIONS, make_engine

SETTINGS = DbSettings(
    url="postgresql+psycopg://reports_app@localhost:5432/reports",
    auth="password",
    password_env="DB_PASSWORD",
)
FAKE_PASSWORD = "not-a-real-password"


def test_a_missing_password_names_the_variable() -> None:
    with pytest.raises(ValueError, match="DB_PASSWORD"):
        make_engine(SETTINGS, env={})


def test_the_password_stays_out_of_the_url_and_its_repr() -> None:
    engine = make_engine(SETTINGS, env={"DB_PASSWORD": FAKE_PASSWORD})

    assert engine.url.password is None
    assert FAKE_PASSWORD not in repr(engine)
    assert FAKE_PASSWORD not in str(engine.url)


def test_bound_values_are_hidden_from_errors_and_logs() -> None:
    engine = make_engine(SETTINGS, env={"DB_PASSWORD": FAKE_PASSWORD})

    assert engine.hide_parameters is True
    assert not engine.echo


ENTRA_URL = "postgresql+psycopg://reports-app@db.example.test:5432/reports?sslmode=verify-full"
ENTRA_SETTINGS = DbSettings(url=ENTRA_URL, auth="entra", password_env="DB_PASSWORD")


class FakeCredential:
    """Hands out a new token on every call, like a real credential after expiry."""

    def __init__(self) -> None:
        self.scopes: list[tuple[str, ...]] = []

    def get_token(self, *scopes: str) -> SimpleNamespace:
        self.scopes.append(scopes)
        return SimpleNamespace(token=f"fake-token-{len(self.scopes)}")


def connect_params(engine: Engine) -> dict[str, str]:
    """The parameters the engine would hand to the driver for one new connection."""
    params: dict[str, str] = {}
    engine.dialect.dispatch.do_connect(engine.dialect, None, [], params)
    return params


def test_entra_auth_uses_the_token_as_the_password() -> None:
    credential = FakeCredential()
    engine = make_engine(ENTRA_SETTINGS, credential=credential)

    assert connect_params(engine)["password"] == "fake-token-1"
    assert credential.scopes == [(POSTGRES_TOKEN_SCOPE,)]


def test_every_new_connection_asks_for_a_fresh_token() -> None:
    engine = make_engine(ENTRA_SETTINGS, credential=FakeCredential())

    assert connect_params(engine)["password"] == "fake-token-1"
    assert connect_params(engine)["password"] == "fake-token-2"


def test_the_token_stays_out_of_the_url_and_its_repr() -> None:
    engine = make_engine(ENTRA_SETTINGS, credential=FakeCredential())
    connect_params(engine)

    assert engine.url.password is None
    assert "fake-token" not in repr(engine)


def test_entra_auth_without_a_credential_is_an_error() -> None:
    with pytest.raises(ValueError, match="credential"):
        make_engine(ENTRA_SETTINGS)


def test_entra_auth_refuses_a_connection_without_tls() -> None:
    no_tls = DbSettings(
        url="postgresql+psycopg://reports-app@db.example.test:5432/reports",
        auth="entra",
        password_env="DB_PASSWORD",
    )

    with pytest.raises(ValueError, match="sslmode"):
        make_engine(no_tls, credential=FakeCredential())


@pytest.mark.parametrize("mode", ["disable", "allow", "prefer", "require", "verify-ca"])
def test_entra_auth_refuses_a_mode_that_does_not_check_the_server_name(mode: str) -> None:
    weak = DbSettings(
        url=f"postgresql+psycopg://reports-app@db.example.test:5432/reports?sslmode={mode}",
        auth="entra",
        password_env="DB_PASSWORD",
    )

    with pytest.raises(ValueError, match="verify-full"):
        make_engine(weak, credential=FakeCredential())


def test_every_session_gets_time_limits() -> None:
    for setting in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
        assert f"-c {setting}=" in SESSION_OPTIONS
