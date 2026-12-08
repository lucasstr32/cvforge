import pytest
from azure.identity import ManagedIdentityCredential

from reports_app.config import DbSettings
from reports_app.persistence.credential import credential_for

URL = "postgresql+psycopg://reports_app@db.example.test:5432/reports?sslmode=verify-full"


def settings(auth: str) -> DbSettings:
    return DbSettings(url=URL, auth=auth, password_env="DB_PASSWORD")  # type: ignore[arg-type]


def test_password_auth_needs_no_credential() -> None:
    assert credential_for(settings("password"), {}) is None


def test_entra_auth_uses_the_managed_identity_named_by_azure_client_id() -> None:
    credential = credential_for(settings("entra"), {"AZURE_CLIENT_ID": "client-1"})
    assert isinstance(credential, ManagedIdentityCredential)


def test_entra_auth_without_azure_client_id_is_refused() -> None:
    # Without it the platform would pick an identity on its own; the app names its own.
    with pytest.raises(ValueError, match="AZURE_CLIENT_ID"):
        credential_for(settings("entra"), {})
