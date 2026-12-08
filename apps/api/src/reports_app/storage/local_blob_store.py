"""The development blob store: plain files under one root folder."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO

from reports_app.storage.blob_store import BlobNotFoundError, ByteStream, check_key


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        check_key(key)
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temporary file and rename, so a failed upload leaves no partial blob.
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                shutil.copyfileobj(data, tmp)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def open(self, key: str) -> ByteStream:
        check_key(key)
        try:
            return (self._root / key).open("rb")
        except FileNotFoundError:
            raise BlobNotFoundError from None

    def delete(self, key: str) -> None:
        check_key(key)
        (self._root / key).unlink(missing_ok=True)
