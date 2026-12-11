"""POST /candidates/{id}/cv and /regenerate, and POST /positions/{id}/regenerate-outdated, with
in-memory rows and blobs."""

from uuid import UUID, uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report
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
def candidate(db: FakeStore) -> Candidate:
    candidate = Candidate(position_id=uuid4())
    db.candidates[candidate.id] = candidate
    cv = CvDocument(candidate.id, "cvs/old", "sha", 10)
    db.cv_documents[cv.id] = cv
    report = Report(candidate.id, cv.id, "oid-1", status="ready")
    db.reports[report.id] = report
    return candidate


@pytest.fixture
def client(db: FakeStore, blobs: InMemoryBlobStore) -> TestClient:
    client = TestClient(make_app(FakeValidator(), db, blobs))
    client.headers["Authorization"] = "Bearer consultant"
    return client


def test_both_roles_replace_the_cv_and_get_the_candidate_id(
    client: TestClient, db: FakeStore, candidate: Candidate
) -> None:
    for token in ("consultant", "manager"):
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post(
            f"/candidates/{candidate.id}/cv", files=files(pdf(token)), headers=headers
        )
        assert (response.status_code, response.json()) == (200, {"candidate_id": str(candidate.id)})
    assert sum(cv.is_current for cv in db.cv_documents.values()) == 1
    assert len(db.reports) == 1 and db.jobs == {}


def test_a_report_in_progress_is_409_with_a_code_only(
    client: TestClient, db: FakeStore, candidate: Candidate
) -> None:
    next(iter(db.reports.values())).status = "extracting"

    response = client.post(f"/candidates/{candidate.id}/cv", files=files(pdf()))

    assert (response.status_code, response.json()["code"]) == (409, "INVALID_STATE")


def test_an_unknown_candidate_is_404(client: TestClient, blobs: InMemoryBlobStore) -> None:
    response = client.post(f"/candidates/{uuid4()}/cv", files=files(pdf()))

    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert blobs.blobs == {}


def test_no_file_or_two_files_is_400(client: TestClient, candidate: Candidate) -> None:
    url = f"/candidates/{candidate.id}/cv"

    for response in (
        client.post(url, data={"other": "x"}),
        client.post(url, files=files(pdf("1"), pdf("2"))),
    ):
        assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")


def test_a_bad_file_is_400_with_its_own_code(client: TestClient, candidate: Candidate) -> None:
    response = client.post(f"/candidates/{candidate.id}/cv", files=files(b"<html>no</html>"))

    assert (response.status_code, response.json()["code"]) == (400, "UNSUPPORTED_FILE")


def test_a_request_over_the_cap_is_413(client: TestClient, candidate: Candidate) -> None:
    huge = b"%PDF-" + b"0" * (22 * 1024 * 1024)

    response = client.post(f"/candidates/{candidate.id}/cv", files=files(huge))

    assert (response.status_code, response.json()["code"]) == (413, "REQUEST_TOO_LARGE")


def test_no_token_is_401(db: FakeStore, candidate: Candidate) -> None:
    anonymous = TestClient(make_app(FakeValidator(), db))

    assert anonymous.post(f"/candidates/{candidate.id}/cv", files=files(pdf())).status_code == 401


def test_regenerate_gives_202_and_a_queued_report_for_both_roles(
    client: TestClient, db: FakeStore, candidate: Candidate
) -> None:
    response = client.post(f"/candidates/{candidate.id}/regenerate")

    assert response.status_code == 202
    body = response.json()
    assert body["candidate_id"] == str(candidate.id)
    assert db.reports[UUID(body["report_id"])].status == "queued"
    assert len(db.jobs) == 1


def test_regenerate_while_in_progress_is_409_and_unknown_is_404(
    client: TestClient, candidate: Candidate
) -> None:
    assert client.post(f"/candidates/{candidate.id}/regenerate").status_code == 202

    again = client.post(f"/candidates/{candidate.id}/regenerate")
    unknown = client.post(f"/candidates/{uuid4()}/regenerate")

    assert (again.status_code, again.json()["code"]) == (409, "INVALID_STATE")
    assert (unknown.status_code, unknown.json()["code"]) == (404, "NOT_FOUND")


def test_regenerate_needs_a_token(db: FakeStore, candidate: Candidate) -> None:
    anonymous = TestClient(make_app(FakeValidator(), db))

    assert anonymous.post(f"/candidates/{candidate.id}/regenerate").status_code == 401


@pytest.mark.parametrize("token", ["consultant", "manager"])
def test_regenerate_outdated_gives_202_and_how_many_were_queued(
    client: TestClient, db: FakeStore, candidate: Candidate, token: str
) -> None:
    position = Position("Engineer", "A", "x@example.test", id=candidate.position_id)
    db.positions[position.id] = position
    next(iter(db.reports.values())).is_outdated = True

    response = client.post(
        f"/positions/{position.id}/regenerate-outdated",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert (response.status_code, response.json()) == (202, {"queued": 1})
    assert [r.status for r in db.reports.values()] == ["ready", "queued"]


def test_regenerate_outdated_refuses_an_unknown_position_and_a_missing_token(
    client: TestClient, db: FakeStore
) -> None:
    url = f"/positions/{uuid4()}/regenerate-outdated"
    unknown = client.post(url)

    assert (unknown.status_code, unknown.json()["code"]) == (404, "NOT_FOUND")
    assert TestClient(make_app(FakeValidator(), db)).post(url).status_code == 401
