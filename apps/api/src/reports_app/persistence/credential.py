"""The Azure credential for Entra database sign-in. Only this module imports Azure."""

import os
from collections.abc import Mapping

from azure.identity import ManagedIdentityCredential

from reports_app.config import DbSettings
from reports_app.persistence.engine import TokenCredential


def credential_for(
    settings: DbSettings, env: Mapping[str, str] | None = None
) -> TokenCredential | None:
    """None for password auth. For Entra auth, the managed identity named by AZURE_CLIENT_ID."""
    if settings.auth == "password":
        return None
    env = os.environ if env is None else env
    client_id = env.get("AZURE_CLIENT_ID")
    if not client_id:
        raise ValueError("Entra auth needs AZURE_CLIENT_ID")
    return ManagedIdentityCredential(client_id=client_id)
