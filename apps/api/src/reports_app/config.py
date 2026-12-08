"""Database settings, read from the environment.

No password is ever held here: a settings object only names the variable that holds it, and
only persistence/engine.py reads that variable. A URL that carries a password is refused, so a
password cannot leak through a settings repr, a log line or a traceback.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

DbAuth = Literal["password", "entra"]

DRIVER_SCHEME = "postgresql+psycopg"


@dataclass(frozen=True)
class DbSettings:
    url: str
    auth: DbAuth
    # The name of the environment variable that holds the password (password auth only).
    password_env: str

    @classmethod
    def app(cls, env: Mapping[str, str] | None = None) -> "DbSettings":
        """The runtime role used by the API and the worker: data access only, no DDL."""
        return cls._from_env(env, url_env="DATABASE_URL", password_env="DB_PASSWORD")

    @classmethod
    def migrations(cls, env: Mapping[str, str] | None = None) -> "DbSettings":
        """The role that owns the schema. Used by Alembic only."""
        return cls._from_env(
            env, url_env="DATABASE_MIGRATIONS_URL", password_env="DB_MIGRATIONS_PASSWORD"
        )

    @classmethod
    def _from_env(
        cls, env: Mapping[str, str] | None, *, url_env: str, password_env: str
    ) -> "DbSettings":
        env = os.environ if env is None else env
        url = env.get(url_env) or ""
        check_url(url, url_env=url_env, password_env=password_env)
        return cls(
            url=url,
            auth=_parse_auth(env.get("DB_AUTH") or "password"),
            password_env=password_env,
        )


# "password": email and password accounts, the only sign-in when deployed.
# "dev": fake users signed by a local secret, for local work and tests only.
AuthMode = Literal["password", "dev"]

# Dev auth is allowed only in these environments. Anything else, including a typo, refuses.
LOCAL_ENVS = frozenset({"local", "test"})


@dataclass(frozen=True)
class AuthSettings:
    mode: AuthMode
    env: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AuthSettings":
        env = os.environ if env is None else env
        mode = _parse_auth_mode(env.get("AUTH_MODE") or "password")
        env_name = env.get("ENV") or ""
        if mode == "dev" and env_name not in LOCAL_ENVS:
            raise ValueError("AUTH_MODE=dev is allowed only when ENV is 'local' or 'test'")
        return cls(mode=mode, env=env_name)

    @property
    def docs_enabled(self) -> bool:
        """The interactive API docs are on only in local and test."""
        return self.env in LOCAL_ENVS


StorageBackend = Literal["local", "azure"]


@dataclass(frozen=True)
class StorageSettings:
    """Where the files go: a folder (local and test only) or an Azure storage account."""

    backend: StorageBackend
    local_dir: str  # local backend only
    account_url: str  # azure backend only; an address, not a secret

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "StorageSettings":
        env = os.environ if env is None else env
        backend = env.get("STORAGE_BACKEND") or ""
        local_dir = env.get("BLOB_LOCAL_DIR") or ""
        account_url = env.get("AZURE_STORAGE_ACCOUNT_URL") or ""
        if backend == "local":
            if env.get("ENV") not in LOCAL_ENVS:
                raise ValueError(
                    "STORAGE_BACKEND=local is allowed only when ENV is 'local' or 'test'"
                )
            if not local_dir:
                raise ValueError("BLOB_LOCAL_DIR is not set")
            return cls("local", local_dir, "")
        if backend == "azure":
            if not account_url.startswith("https://"):
                raise ValueError("AZURE_STORAGE_ACCOUNT_URL must be set and start with https://")
            return cls("azure", "", account_url)
        raise ValueError("STORAGE_BACKEND must be 'local' or 'azure'")


EmailMode = Literal["smtp", "outbox"]
DEFAULT_SMTP_PORT = 587  # message submission with STARTTLS


@dataclass(frozen=True)
class EmailSettings:
    """How invitation and reset emails are sent. No password is held here: the SMTP
    password is read by name, only when the sender is built (mail/senders.py)."""

    mode: EmailMode
    from_address: str
    app_base_url: str  # where the set-password links point, without a trailing slash
    smtp_host: str = ""  # smtp mode only
    smtp_port: int = DEFAULT_SMTP_PORT
    smtp_username: str = ""
    outbox_dir: str = ""  # outbox mode only: local and test

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "EmailSettings":
        env = os.environ if env is None else env
        local = env.get("ENV") in LOCAL_ENVS
        mode = env.get("EMAIL_MODE") or ""
        if mode not in ("smtp", "outbox"):
            raise ValueError("EMAIL_MODE must be 'smtp' or 'outbox'")
        if mode == "outbox" and not local:
            raise ValueError("EMAIL_MODE=outbox is allowed only when ENV is 'local' or 'test'")
        from_address = _required(env, "EMAIL_FROM")
        base_url = _required(env, "APP_BASE_URL").rstrip("/")
        if not (base_url.startswith("https://") or (local and base_url.startswith("http://"))):
            raise ValueError("APP_BASE_URL must start with https:// (http:// in local and test)")
        if mode == "outbox":
            return cls(
                "outbox", from_address, base_url, outbox_dir=_required(env, "EMAIL_OUTBOX_DIR")
            )
        return cls(
            "smtp",
            from_address,
            base_url,
            smtp_host=_required(env, "SMTP_HOST"),
            smtp_port=_port(env.get("SMTP_PORT")),
            smtp_username=_required(env, "SMTP_USERNAME"),
        )


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name) or ""
    if not value:
        raise ValueError(f"{name} is not set")
    return value


def _port(value: str | None) -> int:
    if not value:
        return DEFAULT_SMTP_PORT
    if not value.isdigit() or not 1 <= int(value) <= 65535:
        raise ValueError("SMTP_PORT must be a number from 1 to 65535")
    return int(value)


def _parse_auth_mode(value: str) -> AuthMode:
    if value == "password":
        return "password"
    if value == "dev":
        return "dev"
    raise ValueError("AUTH_MODE must be 'password' or 'dev'")


def check_url(url: str, *, url_env: str, password_env: str) -> None:
    """Raise if the URL is missing, uses another driver, or carries a password.
    The messages never repeat the URL, so a password typed into it is not echoed."""
    if not url:
        raise ValueError(f"{url_env} is not set")
    parts = urlsplit(url)
    if parts.scheme != DRIVER_SCHEME:
        raise ValueError(f"{url_env} must start with {DRIVER_SCHEME}://")
    if parts.password is not None:
        raise ValueError(f"{url_env} must not contain a password; put it in {password_env}")


def _parse_auth(value: str) -> DbAuth:
    if value == "password":
        return "password"
    if value == "entra":
        return "entra"
    raise ValueError("DB_AUTH must be 'password' or 'entra'")
