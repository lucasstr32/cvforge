import io
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from reports_app.storage.blob_store import BlobNotFoundError, InvalidBlobKeyError
from reports_app.storage.local_blob_store import LocalBlobStore


@pytest.fixture
def store(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path)


def _key(folder: str = "cvs", ext: str = "pdf") -> str:
    return f"{folder}/{uuid4()}.{ext}"


def test_put_then_open_round_trips_the_bytes(store: LocalBlobStore) -> None:
    key = _key()
    store.put(key, io.BytesIO(b"%PDF-1.7 hello"), "application/pdf")
    with store.open(key) as stream:
        assert stream.read() == b"%PDF-1.7 hello"


def test_put_replaces_an_existing_blob(store: LocalBlobStore) -> None:
    key = _key("reports", "docx")
    store.put(key, io.BytesIO(b"one"), "application/octet-stream")
    store.put(key, io.BytesIO(b"two"), "application/octet-stream")
    with store.open(key) as stream:
        assert stream.read() == b"two"


def test_open_a_missing_blob_raises_not_found(store: LocalBlobStore) -> None:
    with pytest.raises(BlobNotFoundError):
        store.open(_key())


def test_delete_removes_the_blob_and_is_quiet_when_it_is_missing(store: LocalBlobStore) -> None:
    key = _key()
    store.put(key, io.BytesIO(b"x"), "application/pdf")
    store.delete(key)
    with pytest.raises(BlobNotFoundError):
        store.open(key)
    store.delete(key)


@pytest.mark.parametrize(
    "key",
    [
        "cvs/../templates/" + "a" * 36 + ".pdf",
        "../cvs/" + "a" * 36 + ".pdf",
        "/etc/passwd",
        "cvs/" + "a" * 36 + ".exe",
        "other/" + "a" * 36 + ".pdf",
        "cvs/" + "a" * 35 + ".pdf",
        "cvs/" + "A" * 36 + ".pdf",
        "cvs/" + "a" * 36 + ".pdf\n",
        "cvs/sub/" + "a" * 36 + ".pdf",
        "cvs\\" + "a" * 36 + ".pdf",
        "",
    ],
)
def test_keys_that_do_not_match_the_pattern_are_rejected(store: LocalBlobStore, key: str) -> None:
    with pytest.raises(InvalidBlobKeyError):
        store.put(key, io.BytesIO(b"x"), "application/pdf")
    with pytest.raises(InvalidBlobKeyError):
        store.open(key)
    with pytest.raises(InvalidBlobKeyError):
        store.delete(key)


def test_a_failed_put_leaves_no_partial_blob(store: LocalBlobStore, tmp_path: Path) -> None:
    class Broken(io.RawIOBase):
        def readable(self) -> bool:
            return True

        def readinto(self, buffer: Any) -> int:
            raise OSError("boom")

    key = _key()
    with pytest.raises(OSError):
        store.put(key, io.BufferedReader(Broken()), "application/pdf")
    with pytest.raises(BlobNotFoundError):
        store.open(key)
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
