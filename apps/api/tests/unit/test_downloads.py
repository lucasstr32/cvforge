import io
import re
from pathlib import Path
from uuid import uuid4

import pytest
from fakes import make_app
from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from reports_app.api.downloads import CHUNK_SIZE, blob_download
from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import unauthenticated
from reports_app.storage.local_blob_store import LocalBlobStore

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class FakeValidator:
    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "manager": MANAGER}
        if token not in users:
            raise unauthenticated()
        return users[token]


def bearer(name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {name}"}


@pytest.fixture
def store(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path)


def make_client(store: LocalBlobStore, filename: str = "Report.docx") -> TestClient:
    app: FastAPI = make_app(FakeValidator())

    @app.get(
        "/download/{kind}/{blob}",
        dependencies=[Depends(require_role(Role.MANAGER))],
    )
    def download(kind: str, blob: str) -> StreamingResponse:
        return blob_download(store, f"{kind}/{blob}", filename, DOCX)

    return TestClient(app)


def _put(store: LocalBlobStore, data: bytes) -> str:
    key = f"reports/{uuid4()}.docx"
    store.put(key, io.BytesIO(data), DOCX)
    return key


def test_the_body_and_the_security_headers(store: LocalBlobStore) -> None:
    data = b"x" * (CHUNK_SIZE * 2 + 5)
    response = make_client(store).get(f"/download/{_put(store, data)}", headers=bearer("manager"))
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == DOCX
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["cache-control"] == "no-store"


def test_the_wrong_role_gets_403_and_no_content(store: LocalBlobStore) -> None:
    response = make_client(store).get(
        f"/download/{_put(store, b'secret')}", headers=bearer("consultant")
    )
    assert response.status_code == 403
    assert b"secret" not in response.content


def test_no_token_gets_401(store: LocalBlobStore) -> None:
    assert make_client(store).get(f"/download/{_put(store, b'x')}").status_code == 401


def test_a_missing_blob_gets_404_with_a_code(store: LocalBlobStore) -> None:
    response = make_client(store).get(
        f"/download/reports/{uuid4()}.docx", headers=bearer("manager")
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_a_bad_key_gets_404_not_a_path_lookup(store: LocalBlobStore) -> None:
    response = make_client(store).get("/download/cvs/..%2Fsecret", headers=bearer("manager"))
    assert response.status_code == 404


@pytest.mark.parametrize(
    "filename",
    [
        'evil"; filename=x.exe',
        "line\r\nX-Injected: 1",
        "../../etc/passwd",
        "Ana Pérez – CV.docx",
        "",
    ],
)
def test_a_display_name_cannot_break_the_header(store: LocalBlobStore, filename: str) -> None:
    response = make_client(store, filename).get(
        f"/download/{_put(store, b'x')}", headers=bearer("manager")
    )
    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert "\r" not in disposition and "\n" not in disposition
    assert "X-Injected" not in response.headers
    fallback = re.search(r'filename="([^"]*)"', disposition)
    assert fallback and re.fullmatch(r"[A-Za-z0-9._ -]+", fallback.group(1))


def test_the_stream_is_closed_after_the_download(store: LocalBlobStore) -> None:
    opened: list[object] = []
    real_open = store.open

    def spy(key: str):  # type: ignore[no-untyped-def]
        stream = real_open(key)
        opened.append(stream)
        return stream

    store.open = spy  # type: ignore[method-assign]
    make_client(store).get(f"/download/{_put(store, b'abc')}", headers=bearer("manager"))
    assert len(opened) == 1 and opened[0].closed  # type: ignore[attr-defined]
