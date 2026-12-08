import hashlib
import io
from pathlib import Path

import pytest

from reports_app.errors import AppError, ErrorCode
from reports_app.services.uploads import MAX_TEMPLATE_BYTES, save_template
from reports_app.storage.blob_store import KEY_PATTERN
from reports_app.storage.local_blob_store import LocalBlobStore

FIXTURES = Path(__file__).parents[4] / "fixtures" / "synthetic"


@pytest.fixture
def store(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path)


def _files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


@pytest.mark.parametrize(
    "docx", sorted((FIXTURES / "templates").glob("*.docx")), ids=lambda p: p.name
)
def test_a_safe_template_is_stored_under_a_server_generated_key(
    store: LocalBlobStore, docx: Path
) -> None:
    stored = save_template(store, io.BytesIO(docx.read_bytes()))
    key = stored.key
    assert stored.sha256 == hashlib.sha256(docx.read_bytes()).hexdigest()
    assert KEY_PATTERN.fullmatch(key) and key.startswith("templates/") and key.endswith(".docx")
    with store.open(key) as stream:
        assert stream.read() == docx.read_bytes()


@pytest.mark.parametrize("unsafe", sorted((FIXTURES / "unsafe").glob("*")), ids=lambda p: p.name)
def test_an_unsafe_template_is_rejected_and_nothing_is_stored(
    store: LocalBlobStore, tmp_path: Path, unsafe: Path
) -> None:
    with pytest.raises(AppError) as error:
        save_template(store, io.BytesIO(unsafe.read_bytes()))
    assert error.value.code == ErrorCode.TEMPLATE_REJECTED
    assert error.value.status_code == 400
    assert _files(tmp_path) == []


@pytest.mark.parametrize("content", [b"", b"%PDF-1.7 renamed", b"PK", b"plain text"])
def test_a_file_that_is_not_a_zip_is_rejected(
    store: LocalBlobStore, tmp_path: Path, content: bytes
) -> None:
    with pytest.raises(AppError) as error:
        save_template(store, io.BytesIO(content))
    assert error.value.code == ErrorCode.TEMPLATE_REJECTED
    assert _files(tmp_path) == []


def test_an_oversize_template_is_rejected_without_reading_it_all(
    store: LocalBlobStore, tmp_path: Path
) -> None:
    class Counting(io.BytesIO):
        asked = 0

        def read(self, size: int | None = -1) -> bytes:
            self.asked += size if size is not None and size > 0 else 10**12
            return super().read(size)

    source = Counting(b"PK\x03\x04" + b"0" * (MAX_TEMPLATE_BYTES * 2))
    with pytest.raises(AppError) as error:
        save_template(store, source)
    assert error.value.code == ErrorCode.FILE_TOO_LARGE
    assert source.asked <= MAX_TEMPLATE_BYTES + 1 + 4
    assert _files(tmp_path) == []
