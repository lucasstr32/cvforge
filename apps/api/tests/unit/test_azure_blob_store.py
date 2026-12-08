import io
from typing import Any
from uuid import uuid4

import pytest
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)

from reports_app.storage.azure_blob_store import AzureBlobStore
from reports_app.storage.blob_store import (
    BlobNotFoundError,
    InvalidBlobKeyError,
    StorageUnavailable,
)


class FakeDownloader:
    def __init__(self, data: bytes, failure: Exception | None = None) -> None:
        self._buffer = io.BytesIO(data)
        self.failure = failure

    def read(self, size: int = -1) -> bytes:
        if self.failure:
            raise self.failure
        return self._buffer.read(size)


class FakeContainer:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}
        self.content_types: dict[str, str | None] = {}
        self.overwrite: list[bool] = []
        self.failure: Exception | None = None  # raised by every call, like an outage
        self.read_failure: Exception | None = None  # raised while reading a download

    def upload_blob(self, name: str, data: Any, **kwargs: Any) -> None:
        if self.failure:
            raise self.failure
        self.blobs[name] = data.read()
        self.content_types[name] = kwargs["content_settings"].content_type
        self.overwrite.append(kwargs["overwrite"])

    def download_blob(self, name: str) -> FakeDownloader:
        if self.failure:
            raise self.failure
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        return FakeDownloader(self.blobs[name], self.read_failure)

    def delete_blob(self, name: str) -> None:
        if self.failure:
            raise self.failure
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        del self.blobs[name]


class FakeService:
    def __init__(self) -> None:
        self.containers: dict[str, FakeContainer] = {}

    def get_container_client(self, name: str) -> FakeContainer:
        return self.containers.setdefault(name, FakeContainer())


@pytest.fixture
def service() -> FakeService:
    return FakeService()


@pytest.fixture
def store(service: FakeService) -> AzureBlobStore:
    return AzureBlobStore(service)  # type: ignore[arg-type]


def test_put_uses_the_first_key_segment_as_container_and_replaces(
    store: AzureBlobStore, service: FakeService
) -> None:
    name = f"{uuid4()}.pdf"
    store.put(f"cvs/{name}", io.BytesIO(b"%PDF-1.7"), "application/pdf")
    container = service.containers["cvs"]
    assert container.blobs == {name: b"%PDF-1.7"}
    assert container.content_types[name] == "application/pdf"
    assert container.overwrite == [True]


def test_open_streams_the_blob_in_chunks(store: AzureBlobStore) -> None:
    key = f"templates/{uuid4()}.docx"
    store.put(key, io.BytesIO(b"abcdef"), "application/octet-stream")
    with store.open(key) as stream:
        assert stream.read(4) == b"abcd"
        assert stream.read() == b"ef"


def test_open_a_missing_blob_raises_not_found(store: AzureBlobStore) -> None:
    with pytest.raises(BlobNotFoundError):
        store.open(f"cvs/{uuid4()}.pdf")


def test_delete_is_quiet_when_the_blob_is_missing(
    store: AzureBlobStore, service: FakeService
) -> None:
    key = f"reports/{uuid4()}.docx"
    store.put(key, io.BytesIO(b"x"), "application/octet-stream")
    store.delete(key)
    assert service.containers["reports"].blobs == {}
    store.delete(key)


def test_bad_keys_never_reach_the_service(store: AzureBlobStore, service: FakeService) -> None:
    for bad in ("cvs/../x.pdf", "other/" + "a" * 36 + ".pdf", ""):
        with pytest.raises(InvalidBlobKeyError):
            store.put(bad, io.BytesIO(b"x"), "application/pdf")
        with pytest.raises(InvalidBlobKeyError):
            store.open(bad)
        with pytest.raises(InvalidBlobKeyError):
            store.delete(bad)
    assert service.containers == {}


def http_error(status: int) -> HttpResponseError:
    error = HttpResponseError("boom")
    error.status_code = status
    return error


TRANSIENT = [
    http_error(503),
    http_error(500),
    http_error(429),
    http_error(408),
    ServiceRequestError("no connection"),
    ServiceResponseError("connection reset"),
]


@pytest.mark.parametrize("error", TRANSIENT)
def test_a_transient_azure_error_is_storage_unavailable(
    store: AzureBlobStore, service: FakeService, error: Exception
) -> None:
    key = f"cvs/{uuid4()}.pdf"
    store.put(key, io.BytesIO(b"x"), "application/pdf")
    container = service.containers["cvs"]
    container.failure = error

    with pytest.raises(StorageUnavailable):
        store.put(key, io.BytesIO(b"x"), "application/pdf")
    with pytest.raises(StorageUnavailable):
        store.open(key)
    with pytest.raises(StorageUnavailable):
        store.delete(key)


def test_a_connection_that_breaks_while_reading_is_storage_unavailable(
    store: AzureBlobStore, service: FakeService
) -> None:
    key = f"cvs/{uuid4()}.pdf"
    store.put(key, io.BytesIO(b"abcdef"), "application/pdf")
    service.containers["cvs"].read_failure = ServiceResponseError("connection reset")
    stream = store.open(key)

    with pytest.raises(StorageUnavailable):
        stream.read()


def test_an_error_that_a_retry_cannot_fix_is_not_hidden_as_unavailable(
    store: AzureBlobStore, service: FakeService
) -> None:
    key = f"cvs/{uuid4()}.pdf"
    store.put(key, io.BytesIO(b"x"), "application/pdf")
    service.containers["cvs"].failure = http_error(403)

    with pytest.raises(HttpResponseError):
        store.open(key)


def test_a_404_is_still_not_found_and_a_missing_blob_is_still_quiet_to_delete(
    store: AzureBlobStore,
) -> None:
    key = f"cvs/{uuid4()}.pdf"
    with pytest.raises(BlobNotFoundError):
        store.open(key)
    store.delete(key)
