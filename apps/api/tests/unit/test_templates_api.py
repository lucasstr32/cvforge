"""POST /templates, with in-memory rows and blobs."""

from pathlib import Path

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient
from httpx import Response

from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import unauthenticated

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class FakeValidator:
    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "manager": MANAGER}
        if token not in users:
            raise unauthenticated()
        return users[token]


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def blobs() -> InMemoryBlobStore:
    return InMemoryBlobStore()


@pytest.fixture
def client(db: FakeStore, blobs: InMemoryBlobStore) -> TestClient:
    client = TestClient(make_app(FakeValidator(), db, blobs))
    client.headers["Authorization"] = "Bearer manager"
    return client


def upload(client: TestClient, path: Path) -> Response:
    return client.post("/templates", files={"file": (path.name, path.read_bytes())})


def test_a_manager_upload_is_stored_analyzing_with_a_job_and_an_audit_event(
    client: TestClient, db: FakeStore, blobs: InMemoryBlobStore
) -> None:
    response = upload(client, FIXTURES / "templates" / "base.docx")

    assert response.status_code == 202
    version = next(iter(db.template_versions.values()))
    assert response.json() == {"id": str(version.id), "status": "analyzing"}
    assert (version.status, version.number, version.is_active) == ("analyzing", None, False)
    assert version.uploaded_by == "oid-m"
    assert version.blob_key in blobs.blobs
    [job] = db.jobs.values()
    assert (job.kind, job.subject_id) == ("analyze_template", version.id)
    [event] = db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.upload",
        version.id,
        "oid-m",
    )


def test_a_macro_template_is_rejected_and_nothing_is_stored(
    client: TestClient, db: FakeStore, blobs: InMemoryBlobStore
) -> None:
    response = upload(client, FIXTURES / "unsafe" / "macro.docm")

    assert response.status_code == 400
    assert response.json()["code"] == "TEMPLATE_REJECTED"
    assert not db.template_versions and not db.jobs and not db.audit_events
    assert not blobs.blobs


def test_the_blob_is_removed_when_the_database_fails(
    client: TestClient, db: FakeStore, blobs: InMemoryBlobStore
) -> None:
    db.fail_commit = True

    response = upload(client, FIXTURES / "templates" / "base.docx")

    assert response.status_code == 500

    assert not blobs.blobs


def test_a_consultant_gets_403(client: TestClient, db: FakeStore) -> None:
    client.headers["Authorization"] = "Bearer consultant"

    response = upload(client, FIXTURES / "templates" / "base.docx")

    assert response.status_code == 403
    assert not db.template_versions


def test_the_sixth_template_upload_in_an_hour_is_429_with_retry_after(client: TestClient) -> None:
    for _ in range(5):
        assert upload(client, FIXTURES / "templates" / "base.docx").status_code == 202

    response = upload(client, FIXTURES / "templates" / "base.docx")

    assert response.status_code == 429
    assert response.json()["code"] == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) > 0
