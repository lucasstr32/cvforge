"""The DELETE routes: Managers only, 204 on success, 404 for an unknown id."""

from uuid import uuid4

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


class World:
    """One position with one candidate, a CV and a report, each with a blob."""

    def __init__(self) -> None:
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.client = TestClient(make_app(FakeValidator(), self.db, self.blobs))
        self.position = Position(job_title="Engineer", hiring_company="A", created_by_email="x@y")
        self.db.positions[self.position.id] = self.position
        self.candidate = Candidate(position_id=self.position.id)
        self.db.candidates[self.candidate.id] = self.candidate
        cv = CvDocument(self.candidate.id, f"cvs/{uuid4()}.pdf", "sha", 10)
        self.db.cv_documents[cv.id] = cv
        report = Report(self.candidate.id, cv.id, "oid-1", status="ready")
        report.blob_key = f"reports/{report.id}.docx"
        self.db.reports[report.id] = report
        self.blobs.blobs = {cv.blob_key: b"cv", report.blob_key: b"report"}

    def delete(self, path: str, token: str | None) -> int:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.delete(path, headers=headers).status_code


@pytest.fixture
def world() -> World:
    return World()


def test_a_manager_deletes_a_candidate(world: World) -> None:
    status = world.delete(f"/candidates/{world.candidate.id}", "manager")

    assert status == 204
    assert not world.db.candidates and not world.db.reports and not world.blobs.blobs
    assert [e.action for e in world.db.audit_events] == ["candidate.delete"]
    assert world.db.positions  # the position stays


def test_a_manager_deletes_a_position(world: World) -> None:
    status = world.delete(f"/positions/{world.position.id}", "manager")

    assert status == 204
    assert not world.db.positions and not world.db.candidates and not world.blobs.blobs
    assert [e.action for e in world.db.audit_events] == ["position.delete"]


@pytest.mark.parametrize("kind", ["candidates", "positions"])
def test_a_consultant_gets_403_and_nothing_is_deleted(world: World, kind: str) -> None:
    id = world.candidate.id if kind == "candidates" else world.position.id

    assert world.delete(f"/{kind}/{id}", "consultant") == 403

    assert world.db.candidates and world.db.reports and len(world.blobs.blobs) == 2
    assert not world.db.audit_events


@pytest.mark.parametrize("kind", ["candidates", "positions"])
def test_no_token_gets_401(world: World, kind: str) -> None:
    assert world.delete(f"/{kind}/{uuid4()}", None) == 401


@pytest.mark.parametrize("kind", ["candidates", "positions"])
def test_an_unknown_id_gets_404(world: World, kind: str) -> None:
    assert world.delete(f"/{kind}/{uuid4()}", "manager") == 404
