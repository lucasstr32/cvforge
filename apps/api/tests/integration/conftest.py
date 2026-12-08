"""Fixtures for tests that need Postgres.

They read TEST_DATABASE_URL (runtime role) and TEST_DATABASE_MIGRATIONS_URL (schema owner),
never DATABASE_URL, so a test can never reach the app database. The guard refuses any database
whose name does not end in `_test`. If a variable is unset the tests are skipped, except in CI,
where they fail; if it is set but the database cannot be reached, they fail.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from reports_app.config import DbSettings, check_url
from reports_app.persistence.engine import make_engine

TEST_URL_ENV = "TEST_DATABASE_URL"
TEST_MIGRATIONS_URL_ENV = "TEST_DATABASE_MIGRATIONS_URL"
ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def require_test_database(url: str, url_env: str) -> None:
    name = urlsplit(url).path.lstrip("/")
    if not name.endswith("_test"):
        pytest.fail(f"{url_env} must name a database ending in _test", pytrace=False)


def _test_engine(url_env: str, password_env: str) -> Iterator[Engine]:
    url = os.environ.get(url_env)
    if not url:
        if os.environ.get("CI"):
            pytest.fail(f"{url_env} is not set: CI must not skip these tests", pytrace=False)
        pytest.skip(f"{url_env} is not set: start the compose database first")
    check_url(url, url_env=url_env, password_env=password_env)
    require_test_database(url, url_env)
    engine = make_engine(DbSettings(url=url, auth="password", password_env=password_env))
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.fail(f"cannot reach the database in {url_env}; is compose up?", pytrace=False)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine() -> Iterator[Engine]:
    """An engine for the runtime role on the test database."""
    yield from _test_engine(TEST_URL_ENV, "DB_PASSWORD")


@pytest.fixture(scope="session")
def migrator_engine() -> Iterator[Engine]:
    """An engine for the schema owner on the test database."""
    yield from _test_engine(TEST_MIGRATIONS_URL_ENV, "DB_MIGRATIONS_PASSWORD")


@pytest.fixture(scope="session")
def migrated_schema(migrator_engine: Engine) -> Iterator[Engine]:
    """The test database at the latest migration, rebuilt from scratch for the session."""
    config = Config(str(ALEMBIC_INI))
    with migrator_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    yield migrator_engine
