"""Builds the SQLAlchemy engine. The only module that reads a database password.

Hardening on every engine:
- the password goes to the driver directly, never into the URL, so the engine repr and the URL
  never show it;
- `hide_parameters` keeps bound values (which can be personal data) out of error messages;
- every session gets time limits, so a runaway query or a forgotten transaction cannot hold
  locks for long;
- a small pool with pre-ping, because the Burstable server allows few connections.
"""

import os
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from reports_app.config import DbSettings

# Milliseconds. Postgres applies these to every session opened by this engine.
SESSION_OPTIONS = (
    "-c statement_timeout=30000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=60000"
)
CONNECT_TIMEOUT_S = 10
POOL_SIZE = 5
MAX_OVERFLOW = 5
# Seconds. Below the lifetime of an Entra access token, so no pooled connection outlives it.
POOL_RECYCLE_S = 30 * 60


class TokenCredential(Protocol):
    """What an Azure credential (for example the managed identity) offers: `get_token(scope)`
    returns an object with a `.token` string. Injected, so this module needs no Azure SDK."""

    def get_token(self, *scopes: str) -> Any: ...


# The scope of an Entra access token for Azure Database for PostgreSQL.
POSTGRES_TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"


def make_engine(
    settings: DbSettings,
    env: Mapping[str, str] | None = None,
    credential: TokenCredential | None = None,
) -> Engine:
    """Password auth reads the password from the environment. Entra auth asks `credential` for
    a fresh token on every new connection and uses it as the password."""
    connect_args: dict[str, Any] = {
        "options": SESSION_OPTIONS,
        "connect_timeout": CONNECT_TIMEOUT_S,
    }
    if settings.auth == "password":
        env = os.environ if env is None else env
        password = env.get(settings.password_env)
        if not password:
            raise ValueError(f"{settings.password_env} is not set")
        connect_args["password"] = password
    else:
        if credential is None:
            raise ValueError("Entra auth needs a credential")
        # The token is the password, so the server's certificate and name must be checked.
        if make_url(settings.url).query.get("sslmode") != "verify-full":
            raise ValueError("Entra auth needs sslmode=verify-full in the URL")

    engine = create_engine(
        settings.url,
        connect_args=connect_args,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_recycle=POOL_RECYCLE_S,
    )
    if credential is not None and settings.auth == "entra":
        event.listen(engine, "do_connect", _token_as_password(credential))
    return engine


def _token_as_password(credential: TokenCredential) -> Callable[..., None]:
    def provide_token(dialect: Any, conn_rec: Any, cargs: Any, cparams: dict[str, Any]) -> None:
        cparams["password"] = credential.get_token(POSTGRES_TOKEN_SCOPE).token

    return provide_token
