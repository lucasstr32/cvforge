import pytest

from reports_app.config import DbSettings

APP_URL = "postgresql+psycopg://reports_app@localhost:5432/reports"
MIGRATIONS_URL = "postgresql+psycopg://reports_migrator@localhost:5432/reports"


def test_app_settings_read_the_app_url_and_default_to_password_auth() -> None:
    settings = DbSettings.app({"DATABASE_URL": APP_URL})

    assert settings.url == APP_URL
    assert settings.auth == "password"
    assert settings.password_env == "DB_PASSWORD"


def test_migration_settings_use_their_own_url_and_password_variable() -> None:
    settings = DbSettings.migrations({"DATABASE_MIGRATIONS_URL": MIGRATIONS_URL})

    assert settings.url == MIGRATIONS_URL
    assert settings.password_env == "DB_MIGRATIONS_PASSWORD"


def test_entra_auth_is_accepted() -> None:
    settings = DbSettings.app({"DATABASE_URL": APP_URL, "DB_AUTH": "entra"})

    assert settings.auth == "entra"


def test_a_missing_url_names_the_variable() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        DbSettings.app({})


def test_an_unknown_auth_mode_is_an_error() -> None:
    with pytest.raises(ValueError, match="DB_AUTH"):
        DbSettings.app({"DATABASE_URL": APP_URL, "DB_AUTH": "trust"})


def test_only_the_psycopg_driver_is_accepted() -> None:
    with pytest.raises(ValueError, match="postgresql\\+psycopg"):
        DbSettings.app({"DATABASE_URL": "sqlite:///reports.db"})


def test_a_password_inside_the_url_is_refused_without_echoing_it() -> None:
    url_with_password = "postgresql+psycopg://reports_app:hunter2@localhost:5432/reports"

    with pytest.raises(ValueError, match="DB_PASSWORD") as error:
        DbSettings.app({"DATABASE_URL": url_with_password})

    assert "hunter2" not in str(error.value)
