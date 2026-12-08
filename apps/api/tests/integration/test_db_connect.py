import pytest
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration


def test_the_app_role_reaches_the_test_database(app_engine: Engine) -> None:
    with app_engine.connect() as connection:
        database = connection.execute(text("SELECT current_database()")).scalar_one()

    assert database.endswith("_test")


def test_the_app_role_has_no_elevated_rights(app_engine: Engine) -> None:
    query = text(
        "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls"
        " FROM pg_roles WHERE rolname = current_user"
    )
    with app_engine.connect() as connection:
        rights = connection.execute(query).one()

    assert tuple(rights) == (False, False, False, False)


def test_every_session_gets_the_time_limits(app_engine: Engine) -> None:
    with app_engine.connect() as connection:
        statement = connection.execute(text("SHOW statement_timeout")).scalar_one()
        lock = connection.execute(text("SHOW lock_timeout")).scalar_one()
        idle = connection.execute(text("SHOW idle_in_transaction_session_timeout")).scalar_one()

    assert (statement, lock, idle) == ("30s", "5s", "1min")
