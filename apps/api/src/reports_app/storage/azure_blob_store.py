"""The cloud blob store: Azure Blob Storage, signed in with the managed identity (no keys, no
SAS URLs). Only this module imports azure.storage.blob.

A key such as `cvs/<uuid>.pdf` is the container `cvs` and the blob `<uuid>.pdf`.

A lost connection, a timeout, "too many requests" or a server error is `StorageUnavailable`, so
the worker tries the job again later instead of failing it. Any other error is left as it is.
"""

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from types import TracebackType
from typing import BinaryIO, Self

from azure.core.credentials import TokenCredential
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.storage.blob import BlobServiceClient, ContentSettings, StorageStreamDownloader

from reports_app.storage.blob_store import (
    BlobNotFoundError,
    ByteStream,
    StorageUnavailable,
    check_key,
)

_RETRY_STATUSES = (408, 429)


@contextmanager
def _unavailable_if_transient() -> Iterator[None]:
    try:
        yield
    except (ServiceRequestError, ServiceResponseError):
        raise StorageUnavailable from None
    except HttpResponseError as error:
        status = error.status_code
        if status is not None and (status in _RETRY_STATUSES or status >= 500):
            raise StorageUnavailable from None
        raise


class _DownloadStream:
    def __init__(self, downloader: StorageStreamDownloader[bytes]) -> None:
        self._downloader = downloader

    def read(self, size: int = -1, /) -> bytes:
        with _unavailable_if_transient():
            return self._downloader.read(size)

    def close(self) -> None:
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AzureBlobStore:
    def __init__(self, service: BlobServiceClient) -> None:
        self._service = service

    @classmethod
    def from_account_url(cls, account_url: str, credential: TokenCredential) -> "AzureBlobStore":
        return cls(BlobServiceClient(account_url, credential=credential))

    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        check_key(key)
        container, name = key.split("/")
        with _unavailable_if_transient():
            self._service.get_container_client(container).upload_blob(
                name,
                data,
                overwrite=True,
                content_settings=ContentSettings(content_type=content_type),
            )

    def open(self, key: str) -> ByteStream:
        check_key(key)
        container, name = key.split("/")
        try:
            with _unavailable_if_transient():
                downloader = self._service.get_container_client(container).download_blob(name)
        except ResourceNotFoundError:
            raise BlobNotFoundError from None
        return _DownloadStream(downloader)

    def delete(self, key: str) -> None:
        check_key(key)
        container, name = key.split("/")
        with suppress(ResourceNotFoundError), _unavailable_if_transient():
            self._service.get_container_client(container).delete_blob(name)
