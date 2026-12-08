import io
from typing import Any
from uuid import uuid4

import pytest
from azure.core.exceptions import ResourceNotFoundError

from reports_app.storage.azure_blob_store import AzureBlobStore
from reports_app.storage.blob_store import BlobNotFoundError, InvalidBlobKeyError


class FakeDownloader:
    def __init__(self, data: bytes) -> None:
        self._buffer = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)


class FakeContainer:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}
        self.content_types: dict[str, str | None] = {}
        self.overwrite: list[bool] = []

    def upload_blob(self, name: str, data: Any, **kwargs: Any) -> None:
        self.blobs[name] = data.read()
        self.content_types[name] = kwargs["content_settings"].content_type
        self.overwrite.append(kwargs["overwrite"])

    def download_blob(self, name: str) -> FakeDownloader:
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        return FakeDownloader(self.blobs[name])

    def delete_blob(self, name: str) -> None:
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
