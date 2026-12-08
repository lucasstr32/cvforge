"""The cloud blob store: Azure Blob Storage, signed in with the managed identity (no keys, no
SAS URLs). Only this module imports azure.storage.blob.

A key such as `cvs/<uuid>.pdf` is the container `cvs` and the blob `<uuid>.pdf`.
"""

from contextlib import suppress
from types import TracebackType
from typing import BinaryIO, Self

from azure.core.credentials import TokenCredential
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContentSettings, StorageStreamDownloader

from reports_app.storage.blob_store import BlobNotFoundError, ByteStream, check_key


class _DownloadStream:
    def __init__(self, downloader: StorageStreamDownloader[bytes]) -> None:
        self._downloader = downloader

    def read(self, size: int = -1, /) -> bytes:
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
            downloader = self._service.get_container_client(container).download_blob(name)
        except ResourceNotFoundError:
            raise BlobNotFoundError from None
        return _DownloadStream(downloader)

    def delete(self, key: str) -> None:
        check_key(key)
        container, name = key.split("/")
        with suppress(ResourceNotFoundError):
            self._service.get_container_client(container).delete_blob(name)
