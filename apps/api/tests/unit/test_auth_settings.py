"""AUTH_MODE and ENV are read once at startup. Dev mode is refused outside local and test."""

import pytest

from reports_app.config import AuthSettings


@pytest.mark.parametrize("env_name", ["local", "test"])
def test_dev_mode_starts_in_local_and_test(env_name: str) -> None:
    settings = AuthSettings.from_env({"AUTH_MODE": "dev", "ENV": env_name})
    assert settings.mode == "dev"


@pytest.mark.parametrize("env_name", ["production", "prod", "Local", "locall", "staging", ""])
def test_dev_mode_is_refused_outside_local_and_test(env_name: str) -> None:
    with pytest.raises(ValueError, match="AUTH_MODE=dev"):
        AuthSettings.from_env({"AUTH_MODE": "dev", "ENV": env_name})


def test_dev_mode_is_refused_when_env_is_missing() -> None:
    with pytest.raises(ValueError, match="AUTH_MODE=dev"):
        AuthSettings.from_env({"AUTH_MODE": "dev"})


def test_mode_defaults_to_password_in_any_env() -> None:
    assert AuthSettings.from_env({"ENV": "production"}).mode == "password"
    assert AuthSettings.from_env({"AUTH_MODE": "password", "ENV": "local"}).mode == "password"


@pytest.mark.parametrize("value", ["entra", "Password", "pasword"])
def test_a_removed_or_mistyped_mode_is_refused(value: str) -> None:
    # The Entra sign-in is gone: a deployment still set to one fails at
    # startup instead of running with a sign-in nobody can use.
    with pytest.raises(ValueError, match="AUTH_MODE must be"):
        AuthSettings.from_env({"AUTH_MODE": value, "ENV": "production"})


def test_docs_are_on_only_in_local_and_test() -> None:
    assert AuthSettings.from_env({"AUTH_MODE": "dev", "ENV": "local"}).docs_enabled
    assert AuthSettings.from_env({"ENV": "test"}).docs_enabled
    assert not AuthSettings.from_env({"ENV": "production"}).docs_enabled
    assert not AuthSettings.from_env({}).docs_enabled
