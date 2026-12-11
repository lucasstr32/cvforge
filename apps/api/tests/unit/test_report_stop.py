"""POST /reports/{id}/stop: a report in progress is stopped, and can be generated again."""

from typing import Any
from uuid import uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Job, Position, Report
from reports_app.errors import unauthenticated

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class _Validator:
    def validate(self, token: str) -> CurrentUser:
        if token not in ("consultant", "manager"):
            raise unauthenticated()
        return CONSULTANT if token == "consultant" else MANAGER


class Case:
    """A candidate with an earlier ready report, and a new report in progress."""

    def __init__(self, status: str = "extracting", job_state: str | None = "running") -> None:
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.client = TestClient(make_app(_Validator(), self.db, self.blobs))
        self.client.headers["Authorization"] = "Bearer consultant"
        position = Position(job_title="Engineer", hiring_company="A", created_by_email="x@y")
        self.candidate = Candidate(position_id=position.id, display_name="Ana Test")
        self.cv = CvDocument(self.candidate.id, "cvs/c.pdf", "sha", 10)
        self.old = Report(
            self.candidate.id, self.cv.id, "oid-c", status="ready", blob_key="reports/old.docx"
        )
        self.report = Report(self.candidate.id, self.cv.id, "oid-c", status=status)
        self.db.positions[position.id] = position
        self.db.candidates[self.candidate.id] = self.candidate
        self.db.cv_documents[self.cv.id] = self.cv
        self.db.reports[self.old.id] = self.old
        self.db.reports[self.report.id] = self.report
        self.blobs.blobs["reports/old.docx"] = b"old report"
        if job_state is not None:
            job = Job("generate_report", self.report.id, f"generate_report:{self.report.id}")
            job.state, job.locked_by = job_state, "w1" if job_state == "running" else None
            self.db.jobs[job.id] = job

    def stop(self, report: Report | None = None) -> Any:
        return self.client.post(f"/reports/{(report or self.report).id}/stop")


def test_stop_fails_the_report_with_the_stopped_code() -> None:
    case = Case()

    response = case.stop()

    assert response.status_code == 200
    assert response.json() == {"report_id": str(case.report.id), "status": "failed"}
    assert (case.report.status, case.report.error_code) == ("failed", "STOPPED")


@pytest.mark.parametrize("status", ["queued", "reading_cv", "extracting", "rendering"])
def test_a_report_can_be_stopped_in_every_working_status(status: str) -> None:
    case = Case(status=status)

    assert case.stop().status_code == 200
    assert (case.report.status, case.report.error_code) == ("failed", "STOPPED")


@pytest.mark.parametrize("job_state", ["pending", "running"])
def test_stop_ends_the_job_so_a_queued_one_is_never_run(job_state: str) -> None:
    case = Case(status="queued", job_state=job_state)

    case.stop()

    [job] = case.db.jobs.values()
    assert (job.state, job.last_error_code, job.locked_by) == ("dead", "STOPPED", None)


def test_a_report_with_no_live_job_is_stopped_all_the_same() -> None:
    case = Case(job_state=None)

    assert case.stop().status_code == 200
    assert case.report.status == "failed"


def test_both_roles_can_stop() -> None:
    case = Case()
    case.client.headers["Authorization"] = "Bearer manager"

    assert case.stop().status_code == 200


def test_there_is_no_audit_event() -> None:
    case = Case()

    case.stop()

    assert not case.db.audit_events


@pytest.mark.parametrize("status", ["ready", "failed"])
def test_a_report_that_is_not_in_progress_is_409_and_nothing_changes(status: str) -> None:
    case = Case(status=status, job_state="running")

    response = case.stop()

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert case.report.status == status and case.report.error_code is None
    [job] = case.db.jobs.values()
    assert job.state == "running"


def test_a_stop_that_loses_a_race_with_completion_saves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = Case(status="rendering")

    def finished_first(self: Any, id: Any, from_statuses: Any, to: str, error_code: Any) -> bool:
        case.report.status = "ready"  # the worker moved it a moment earlier
        return False

    monkeypatch.setattr("fakes.FakeReports.transition", finished_first)

    response = case.stop()

    assert response.status_code == 409
    assert case.report.status == "ready" and case.report.error_code is None
    [job] = case.db.jobs.values()
    assert job.state == "running"


def test_an_unknown_report_is_404() -> None:
    assert Case().client.post(f"/reports/{uuid4()}/stop").status_code == 404


def test_the_route_takes_a_report_id_so_a_late_click_cannot_stop_a_newer_report() -> None:
    case = Case(status="failed", job_state=None)
    newer = Report(case.candidate.id, case.cv.id, "oid-c", status="queued")
    case.db.reports[newer.id] = newer

    assert case.stop(case.report).status_code == 409  # the old one is already over

    assert newer.status == "queued"


def test_a_stopped_report_keeps_the_earlier_report_downloadable() -> None:
    case = Case()

    case.stop()

    response = case.client.get(f"/reports/{case.old.id}/file")
    assert response.status_code == 200 and response.content == b"old report"
    assert case.old.status == "ready" and case.old.superseded_at is None
    assert case.old.blob_key == "reports/old.docx"


def test_a_stopped_report_can_be_generated_again() -> None:
    case = Case()
    case.stop()

    response = case.client.post(f"/candidates/{case.candidate.id}/regenerate")

    assert response.status_code == 202
    new_id = response.json()["report_id"]
    assert str(case.report.id) != new_id
    assert case.db.reports[next(i for i in case.db.reports if str(i) == new_id)].status == "queued"
