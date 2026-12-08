"""Alembic environment. Runs as the schema-owner role, never the runtime role.

Tests hand in an open connection through `config.attributes["connection"]`. Otherwise the
engine is built from the migrations settings, like the app engine.
"""

from alembic import context

from reports_app.config import DbSettings
from reports_app.persistence.credential import credential_for
from reports_app.persistence.engine import make_engine
from reports_app.persistence.models import Base

target_metadata = Base.metadata


def run_migrations() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _migrate(connection)
        return
    settings = DbSettings.migrations()
    engine = make_engine(settings, credential=credential_for(settings))
    try:
        with engine.begin() as connection:
            _migrate(connection)
    finally:
        engine.dispose()


def _migrate(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


run_migrations()
