import pytest

from reports_app.config import StorageSettings
from reports_app.storage.factory import make_blob_store
from reports_app.storage.local_blob_store import LocalBlobStore

AZURE = {
    "STORAGE_BACKEND": "azure",
    "AZURE_STORAGE_ACCOUNT_URL": "https://account.blob.core.windows.net",
}


@pytest.mark.parametrize("env_name", ["local", "test"])
def test_the_local_store_is_allowed_in_local_and_test(env_name: str) -> None:
    env = {"STORAGE_BACKEND": "local", "BLOB_LOCAL_DIR": "/data/blobs", "ENV": env_name}
    settings = StorageSettings.from_env(env)
    assert (settings.backend, settings.local_dir) == ("local", "/data/blobs")
    assert isinstance(make_blob_store(settings, None), LocalBlobStore)


@pytest.mark.parametrize("env_name", ["production", "staging", "", "Local"])
def test_the_local_store_is_refused_elsewhere(env_name: str) -> None:
    env = {"STORAGE_BACKEND": "local", "BLOB_LOCAL_DIR": "/data/blobs", "ENV": env_name}
    with pytest.raises(ValueError, match="local"):
        StorageSettings.from_env(env)


def test_the_local_store_needs_a_folder() -> None:
    with pytest.raises(ValueError, match="BLOB_LOCAL_DIR"):
        StorageSettings.from_env({"STORAGE_BACKEND": "local", "ENV": "local"})


def test_the_azure_store_needs_an_https_account_url() -> None:
    assert StorageSettings.from_env({**AZURE, "ENV": "production"}).backend == "azure"
    for url in ("", "http://account.blob.core.windows.net"):
        with pytest.raises(ValueError, match="AZURE_STORAGE_ACCOUNT_URL"):
            StorageSettings.from_env({**AZURE, "AZURE_STORAGE_ACCOUNT_URL": url})


@pytest.mark.parametrize("backend", ["", "s3", "AZURE"])
def test_a_missing_or_mistyped_backend_is_refused(backend: str) -> None:
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        StorageSettings.from_env({"STORAGE_BACKEND": backend})


def test_the_azure_store_needs_a_managed_identity() -> None:
    settings = StorageSettings.from_env(AZURE)
    with pytest.raises(ValueError, match="AZURE_CLIENT_ID"):
        make_blob_store(settings, None)
