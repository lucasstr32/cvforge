import hashlib
import io
from pathlib import Path
from typing import Any

import pytest

from reports_app.errors import AppError, ErrorCode
from reports_app.services.uploads import (
    MAX_CV_BYTES,
    MAX_CV_FILES,
    check_cv_count,
    clean_file_name,
    save_cv,
)
from reports_app.storage.blob_store import KEY_PATTERN
from reports_app.storage.local_blob_store import LocalBlobStore

SYNTHETIC_CVS = Path(__file__).parents[4] / "fixtures" / "synthetic" / "cvs"


@pytest.fixture
def store(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path)


def _files(store_root: Path) -> list[Path]:
    return [p for p in store_root.rglob("*") if p.is_file()]


@pytest.mark.parametrize("pdf", sorted(SYNTHETIC_CVS.glob("*.pdf")), ids=lambda p: p.name)
def test_a_file_with_the_pdf_magic_is_stored_under_a_server_generated_key(
    store: LocalBlobStore, pdf: Path
) -> None:
    # Encrypted and corrupt PDFs pass here on purpose: the PDF subprocess rejects them later.
    key = save_cv(store, io.BytesIO(pdf.read_bytes())).key
    assert KEY_PATTERN.fullmatch(key) and key.startswith("cvs/") and key.endswith(".pdf")
    with store.open(key) as stream:
        assert stream.read() == pdf.read_bytes()


def test_two_uploads_get_two_different_keys(store: LocalBlobStore) -> None:
    assert (
        save_cv(store, io.BytesIO(b"%PDF-1.7 a")).key
        != save_cv(store, io.BytesIO(b"%PDF-1.7 a")).key
    )


@pytest.mark.parametrize(
    "content",
    [b"", b"%PDF", b"PK\x03\x04 a zip renamed to .pdf", b"<html>%PDF-</html>", b"\x00%PDF-1.7"],
)
def test_a_file_without_the_pdf_magic_is_rejected_and_nothing_is_stored(
    store: LocalBlobStore, tmp_path: Path, content: bytes
) -> None:
    with pytest.raises(AppError) as error:
        save_cv(store, io.BytesIO(content))
    assert error.value.code == ErrorCode.UNSUPPORTED_FILE
    assert error.value.status_code == 400
    assert _files(tmp_path) == []


def test_a_file_at_the_limit_is_accepted(store: LocalBlobStore) -> None:
    content = b"%PDF-" + b"0" * (MAX_CV_BYTES - 5)
    key = save_cv(store, io.BytesIO(content)).key
    with store.open(key) as stream:
        assert len(stream.read()) == MAX_CV_BYTES


def test_an_oversize_file_is_rejected_and_nothing_is_stored(
    store: LocalBlobStore, tmp_path: Path
) -> None:
    content = b"%PDF-" + b"0" * (MAX_CV_BYTES - 4)
    with pytest.raises(AppError) as error:
        save_cv(store, io.BytesIO(content))
    assert error.value.code == ErrorCode.FILE_TOO_LARGE
    assert error.value.status_code == 400
    assert _files(tmp_path) == []


def test_the_oversize_check_stops_reading_soon_after_the_limit(store: LocalBlobStore) -> None:
    class Endless(io.RawIOBase):
        def __init__(self) -> None:
            self.sent = 0
            self.first = True

        def readable(self) -> bool:
            return True

        def seekable(self) -> bool:
            return True

        def seek(self, offset: int, whence: int = 0) -> int:
            self.first = True
            return 0

        def readinto(self, buffer: Any) -> int:
            data = b"%PDF-" if self.first else b"0" * len(buffer)
            self.first = False
            n = min(len(data), len(buffer))
            buffer[:n] = data[:n]
            self.sent += n
            return n

    source = Endless()
    with pytest.raises(AppError):
        save_cv(store, io.BufferedReader(source, buffer_size=64 * 1024))
    assert source.sent < MAX_CV_BYTES + 1024 * 1024


def test_ten_files_are_allowed_and_eleven_are_not() -> None:
    check_cv_count(MAX_CV_FILES)
    with pytest.raises(AppError) as error:
        check_cv_count(MAX_CV_FILES + 1)
    assert error.value.code == ErrorCode.TOO_MANY_FILES
    assert error.value.status_code == 400


def test_a_failing_clean_up_does_not_hide_the_original_error(store: LocalBlobStore) -> None:
    class BrokenDelete(LocalBlobStore):
        def delete(self, key: str) -> None:
            raise OSError("delete failed")

    content = b"%PDF-" + b"0" * (MAX_CV_BYTES - 4)
    with pytest.raises(AppError) as error:
        save_cv(BrokenDelete(store._root), io.BytesIO(content))
    assert error.value.code == ErrorCode.FILE_TOO_LARGE


def test_the_hash_and_size_are_those_of_the_stored_bytes(store: LocalBlobStore) -> None:
    content = b"%PDF-1.7 synthetic"
    stored = save_cv(store, io.BytesIO(content))
    assert stored.size_bytes == len(content)
    assert stored.sha256 == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Ana Silva.pdf", "Ana Silva.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\cv.pdf", "cv.pdf"),
        ("a\x00b\nc.pdf", "abc.pdf"),
        ("  spaced.pdf  ", "spaced.pdf"),
        ("", "cv.pdf"),
        (None, "cv.pdf"),
        ("dir/", "cv.pdf"),
        ("\x07\x1f", "cv.pdf"),
        ("x" * 500, "x" * 200),
    ],
)
def test_the_display_file_name_is_cleaned(raw: str | None, expected: str) -> None:
    assert clean_file_name(raw) == expected
