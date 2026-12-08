"""POST /positions/{id}/cvs, with in-memory rows and blobs."""

from uuid import uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, add_active_template, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Position
from reports_app.errors import unauthenticated

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class FakeValidator:
    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "manager": MANAGER}
        if token not in users:
            raise unauthenticated()
        return users[token]


def pdf(text: str = "a") -> bytes:
    return b"%PDF-1.7 synthetic " + text.encode()


def files(*contents: bytes) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", (f"cv{i}.pdf", c, "application/pdf")) for i, c in enumerate(contents)]


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def blobs() -> InMemoryBlobStore:
    return InMemoryBlobStore()


@pytest.fixture
def position(db: FakeStore) -> Position:
    add_active_template(db)
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    db.positions[position.id] = position
    return position


@pytest.fixture
def client(db: FakeStore, blobs: InMemoryBlobStore) -> TestClient:
    client = TestClient(make_app(FakeValidator(), db, blobs))
    client.headers["Authorization"] = "Bearer consultant"
    return client


def test_three_files_are_accepted_with_202_and_ids(
    client: TestClient, db: FakeStore, blobs: InMemoryBlobStore, position: Position
) -> None:
    response = client.post(
        f"/positions/{position.id}/cvs", files=files(pdf("1"), pdf("2"), pdf("3"))
    )

    assert response.status_code == 202
    body = response.json()
    assert body["rejected"] == []
    assert [a["index"] for a in body["accepted"]] == [0, 1, 2]
    assert {a["report_id"] for a in body["accepted"]} == {str(i) for i in db.reports}
    assert len(db.jobs) == 3
    assert len(blobs.blobs) == 3


def test_a_bad_file_is_rejected_by_index_without_its_name(
    client: TestClient, position: Position
) -> None:
    response = client.post(
        f"/positions/{position.id}/cvs", files=files(pdf(), b"<html>not a pdf</html>")
    )

    body = response.json()
    assert response.status_code == 202
    assert [a["index"] for a in body["accepted"]] == [0]
    assert body["rejected"] == [{"index": 1, "code": "UNSUPPORTED_FILE"}]
    assert "cv1.pdf" not in response.text


def test_no_files_a_missing_field_and_eleven_files_are_refused_with_a_code_only(
    client: TestClient, position: Position
) -> None:
    url = f"/positions/{position.id}/cvs"
    for response in (
        client.post(url, data={"other": "x"}),
        client.post(url, files=files(*[pdf(str(i)) for i in range(11)])),
    ):
        assert response.status_code == 400
        assert set(response.json()) == {"code", "message", "correlation_id"}
    assert client.post(url, data={"other": "x"}).json()["code"] == "INVALID_INPUT"


def test_an_unknown_position_is_404(client: TestClient, blobs: InMemoryBlobStore) -> None:
    response = client.post(f"/positions/{uuid4()}/cvs", files=files(pdf()))
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert blobs.blobs == {}


def test_a_file_over_the_limit_is_rejected_per_file(client: TestClient, position: Position) -> None:
    too_big = b"%PDF-" + b"0" * (2 * 1024 * 1024)
    response = client.post(f"/positions/{position.id}/cvs", files=files(too_big, pdf()))

    body = response.json()
    assert response.status_code == 202
    assert body["rejected"] == [{"index": 0, "code": "FILE_TOO_LARGE"}]
    assert [a["index"] for a in body["accepted"]] == [1]


def test_both_roles_can_upload_and_anonymous_callers_cannot(
    db: FakeStore, position: Position
) -> None:
    client = TestClient(make_app(FakeValidator(), db))
    url = f"/positions/{position.id}/cvs"

    assert client.post(url, files=files(pdf())).status_code == 401
    for token in ("consultant", "manager"):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(url, files=files(pdf()), headers=headers).status_code == 202


def test_without_a_template_in_use_the_upload_is_refused(
    client: TestClient, db: FakeStore, blobs: InMemoryBlobStore, position: Position
) -> None:
    db.template_versions.clear()

    response = client.post(f"/positions/{position.id}/cvs", files=files(pdf()))

    assert response.status_code == 409
    assert response.json()["code"] == "NO_TEMPLATE"
    assert db.reports == {} and db.jobs == {} and blobs.blobs == {}


def test_a_pin_left_over_from_before_does_not_let_an_upload_through_without_a_version_in_use(
    client: TestClient, db: FakeStore, position: Position
) -> None:
    (version,) = db.template_versions.values()
    position.template_version_id = version.id  # The column is no longer read
    version.is_active = False

    response = client.post(f"/positions/{position.id}/cvs", files=files(pdf()))

    assert response.status_code == 409
    assert response.json()["code"] == "NO_TEMPLATE"


def test_the_61st_file_in_ten_minutes_is_429_and_another_user_is_not_affected(
    client: TestClient, position: Position
) -> None:
    url = f"/positions/{position.id}/cvs"
    for batch in range(6):
        batch_files = files(*[pdf(f"{batch}-{i}") for i in range(10)])
        assert client.post(url, files=batch_files).status_code == 202

    response = client.post(url, files=files(pdf("last")))

    assert response.status_code == 429
    assert response.json()["code"] == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) > 0
    other = client.post(url, files=files(pdf("m")), headers={"Authorization": "Bearer manager"})
    assert other.status_code == 202
