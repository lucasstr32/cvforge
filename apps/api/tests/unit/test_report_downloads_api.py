"""Report downloads: one file, and a zip of a position's ready reports."""

import io
import zipfile
from typing import Any
from urllib.parse import quote

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report
from reports_app.errors import unauthenticated

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
NO_ROLE = CurrentUser("oid-n", "n@example.test", "Nobody", frozenset())
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class Validator:
    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "norole": NO_ROLE}
        if token not in users:
            raise unauthenticated()
        return users[token]


AUTH = {"Authorization": "Bearer consultant"}


class World:
    def __init__(self) -> None:
        self.store = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.position = Position(
            job_title="Data Engineer", hiring_company="Contoso", created_by_email="a@b.test"
        )
        self.store.positions[self.position.id] = self.position
        self.client = TestClient(make_app(Validator(), self.store, self.blobs))

    def report(self, name: str | None, status: str = "ready", content: bytes = b"DOCX") -> Report:
        candidate = Candidate(position_id=self.position.id, display_name=name)
        cv = CvDocument(candidate_id=candidate.id, blob_key="cvs/x.pdf", sha256="s", size_bytes=1)
        report = Report(candidate_id=candidate.id, cv_document_id=cv.id, requested_by="oid")
        report.status = status
        if status == "ready":
            report.blob_key = f"reports/{report.id}.docx"
            self.blobs.blobs[report.blob_key] = content
        self.store.candidates[candidate.id] = candidate
        self.store.cv_documents[cv.id] = cv
        self.store.reports[report.id] = report
        return report


@pytest.fixture
def world() -> World:
    return World()


def _entries(response: Any) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_one_report_is_downloaded_with_its_p7_name_and_audited(world: World) -> None:
    report = world.report("Ana Pérez", content=b"ana-docx")

    response = world.client.get(f"/reports/{report.id}/file", headers=AUTH)

    assert response.status_code == 200
    assert response.content == b"ana-docx"
    assert response.headers["content-type"] == DOCX
    name = quote("Candidate Report - Ana Pérez - Data Engineer.docx", safe="")
    assert f"filename*=UTF-8''{name}" in response.headers["content-disposition"]
    (event,) = world.store.audit_events
    assert (event.actor_oid, event.action, event.entity_type, event.entity_id) == (
        "oid-c",
        "report.download",
        "report",
        report.id,
    )
    assert event.details == {}


def test_a_report_without_a_name_is_called_candidate(world: World) -> None:
    report = world.report(None)

    response = world.client.get(f"/reports/{report.id}/file", headers=AUTH)

    assert (
        "Candidate%20Report%20-%20Candidate%20-%20Data%20Engineer.docx"
        in (response.headers["content-disposition"])
    )


def test_a_report_that_is_not_ready_is_not_found_and_not_audited(world: World) -> None:
    report = world.report("Ana", status="extracting")

    response = world.client.get(f"/reports/{report.id}/file", headers=AUTH)

    assert response.status_code == 404
    assert world.store.audit_events == []


def test_an_unknown_report_is_not_found(world: World) -> None:
    missing = "00000000-0000-0000-0000-000000000000"

    assert world.client.get(f"/reports/{missing}/file", headers=AUTH).status_code == 404


def test_a_caller_without_a_role_or_a_token_is_refused(world: World) -> None:
    report = world.report("Ana")
    url = f"/reports/{report.id}/file"

    assert world.client.get(url).status_code == 401
    assert world.client.get(url, headers={"Authorization": "Bearer norole"}).status_code == 403
    assert world.store.audit_events == []


def test_the_zip_holds_the_ready_reports_only(world: World) -> None:
    ana = world.report("Ana", content=b"ana")
    bob = world.report("Bob", content=b"bob")
    world.report("Carol", status="failed")

    response = world.client.get(f"/positions/{world.position.id}/reports.zip", headers=AUTH)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert _entries(response) == {
        "Candidate Report - Ana - Data Engineer.docx": b"ana",
        "Candidate Report - Bob - Data Engineer.docx": b"bob",
    }
    assert sorted(e.entity_id for e in world.store.audit_events) == sorted([ana.id, bob.id])
    assert {e.action for e in world.store.audit_events} == {"report.download"}


def test_zip_entry_names_have_no_path_and_stay_unique(world: World) -> None:
    world.report("../../etc/passwd")
    world.report("Ana", content=b"one")
    world.report("Ana", content=b"two")

    names = list(
        _entries(world.client.get(f"/positions/{world.position.id}/reports.zip", headers=AUTH))
    )

    assert len(names) == 3 and len(set(names)) == 3
    assert all("/" not in n and "\\" not in n and ".." not in n for n in names)


def test_a_zip_with_nothing_ready_is_not_found(world: World) -> None:
    world.report("Ana", status="queued")

    response = world.client.get(f"/positions/{world.position.id}/reports.zip", headers=AUTH)

    assert response.status_code == 404
    assert world.store.audit_events == []


def test_the_zip_of_an_unknown_position_is_not_found(world: World) -> None:
    missing = "00000000-0000-0000-0000-000000000000"

    assert world.client.get(f"/positions/{missing}/reports.zip", headers=AUTH).status_code == 404
