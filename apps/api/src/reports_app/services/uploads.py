"""CV upload checks (docs/security.md, Upload validation).

The file name and the declared MIME type are never looked at: only the first bytes decide.
Page count and encryption are checked later by the PDF subprocess.
"""

import hashlib
import io
import re
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, BinaryIO
from uuid import uuid4

from reports_app.errors import (
    file_too_large,
    template_rejected,
    too_many_files,
    unsupported_file,
)
from reports_app.storage.blob_store import BlobStore
from reports_core.docx_safety import UnsafeDocxError, open_safe

MAX_CV_BYTES = 2 * 1024 * 1024
MAX_CV_FILES = 10
MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_FILE_NAME_CHARS = 200
DEFAULT_FILE_NAME = "cv.pdf"
PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"


def check_cv_count(count: int) -> None:
    if count > MAX_CV_FILES:
        raise too_many_files()


class _LimitedReader(io.RawIOBase):
    """Reads from a stream and refuses as soon as more than `limit` bytes were read, so an
    oversize upload is never read to the end."""

    def __init__(self, stream: BinaryIO, limit: int) -> None:
        self._stream = stream
        self._left = limit
        self.sha256 = hashlib.sha256()
        self.size = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        # Ask for one byte more than is left: getting it means the file is over the limit.
        data = self._stream.read(min(len(buffer), self._left + 1))
        if len(data) > self._left:
            raise file_too_large()
        self._left -= len(data)
        self.sha256.update(data)
        self.size += len(data)
        buffer[: len(data)] = data
        return len(data)


@dataclass(frozen=True)
class StoredCv:
    key: str
    sha256: str
    size_bytes: int


def save_cv(store: BlobStore, stream: BinaryIO) -> StoredCv:
    """Checks one uploaded CV and stores it. Returns the new blob key with the hash and size of
    the bytes stored. Nothing stays in the store when a check fails."""
    if stream.read(len(PDF_MAGIC)) != PDF_MAGIC:
        raise unsupported_file()
    stream.seek(0)
    key = f"cvs/{uuid4()}.pdf"
    try:
        reader = _LimitedReader(stream, MAX_CV_BYTES)
        store.put(key, io.BufferedReader(reader), "application/pdf")
    except BaseException:
        # A failed clean-up must not replace the original error.
        with suppress(Exception):
            store.delete(key)
        raise
    return StoredCv(key, reader.sha256.hexdigest(), reader.size)


_DIRECTORIES = re.compile(r".*[/\\]")
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def clean_file_name(name: str | None) -> str:
    """The display name of an upload. Directories and control characters are removed and the
    rest is cut to 200 characters. It is personal data: never log it."""
    cleaned = _CONTROL_CHARACTERS.sub("", _DIRECTORIES.sub("", name or "")).strip()
    return cleaned[:MAX_FILE_NAME_CHARS] or DEFAULT_FILE_NAME


@dataclass(frozen=True)
class StoredTemplate:
    key: str
    sha256: str


def save_template(store: BlobStore, stream: BinaryIO) -> StoredTemplate:
    """Checks one uploaded template and stores it. Returns the new blob key and the file hash.
    The size limit and `open_safe` run first, so an unsafe file is never stored."""
    # At most limit + 1 bytes are read, so a huge upload is not read to the end.
    data = stream.read(MAX_TEMPLATE_BYTES + 1)
    if len(data) > MAX_TEMPLATE_BYTES:
        raise file_too_large()
    if not data.startswith(ZIP_MAGIC):
        raise template_rejected()
    try:
        open_safe(data)
    except UnsafeDocxError:
        raise template_rejected() from None
    key = f"templates/{uuid4()}.docx"
    store.put(key, io.BytesIO(data), DOCX_CONTENT_TYPE)
    return StoredTemplate(key, hashlib.sha256(data).hexdigest())
