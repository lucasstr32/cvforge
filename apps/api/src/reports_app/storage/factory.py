"""Builds the blob store the settings ask for. The Azure parts are imported only when used."""

from pathlib import Path

from reports_app.config import StorageSettings
from reports_app.storage.blob_store import BlobStore
from reports_app.storage.local_blob_store import LocalBlobStore


def make_blob_store(settings: StorageSettings, azure_client_id: str | None) -> BlobStore:
    if settings.backend == "local":
        return LocalBlobStore(Path(settings.local_dir))
    if not azure_client_id:
        raise ValueError("The Azure store needs AZURE_CLIENT_ID")
    from azure.identity import ManagedIdentityCredential  # noqa: PLC0415

    from reports_app.storage.azure_blob_store import AzureBlobStore  # noqa: PLC0415

    credential = ManagedIdentityCredential(client_id=azure_client_id)
    return AzureBlobStore.from_account_url(settings.account_url, credential)
