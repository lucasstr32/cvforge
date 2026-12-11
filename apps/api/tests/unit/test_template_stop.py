"""POST /templates/{id}/stop: a template analysis is stopped, and can be started again."""

from typing import Any
from uuid import uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Job, TemplateVersion
from reports_app.errors import MESSAGES, ErrorCode, unauthenticated

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class _Validator:
    def validate(self, token: str) -> CurrentUser:
        if token not in ("consultant", "manager"):
            raise unauthenticated()
        return CONSULTANT if token == "consultant" else MANAGER


class Case:
    def __init__(self) -> None:
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.client = TestClient(make_app(_Validator(), self.db, self.blobs))
        self.client.headers["Authorization"] = "Bearer manager"

    def add(self, status: str = "analyzing", job_state: str | None = "pending") -> TemplateVersion:
        """A version with its analysis job (none if `job_state` is None, as after a crash)."""
        version = TemplateVersion(
            uploaded_by="oid-m", blob_key=f"templates/{uuid4()}.docx", sha256="s", status=status
        )
        self.db.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = b"docx"
        if job_state is not None:
            job = Job("analyze_template", version.id, f"analyze_template:{version.id}")
            job.state = job_state
            job.locked_by = "w1" if job_state == "running" else None
            self.db.jobs[job.id] = job
        return version

    def stop(self, version: TemplateVersion) -> Any:
        return self.client.post(f"/templates/{version.id}/stop")


@pytest.fixture
def case() -> Case:
    return Case()


def test_stop_fails_the_version_with_the_stopped_code(case: Case) -> None:
    version = case.add()

    response = case.stop(version)

    assert response.status_code == 200
    assert response.json() == {"id": str(version.id), "status": "failed", "number": None}
    assert (version.status, version.note) == ("failed", "STOPPED")
    assert case.blobs.blobs[version.blob_key] == b"docx"  # the file is kept for a new start


@pytest.mark.parametrize("job_state", ["pending", "running"])
def test_stop_ends_the_job_so_a_queued_one_is_never_run(case: Case, job_state: str) -> None:
    version = case.add(job_state=job_state)

    case.stop(version)

    [job] = case.db.jobs.values()
    assert (job.state, job.last_error_code, job.locked_by) == ("dead", "STOPPED", None)


def test_a_version_with_no_live_job_is_stopped_all_the_same(case: Case) -> None:
    version = case.add(job_state=None)  # an orphan: a crash left it analyzing

    response = case.stop(version)

    assert response.status_code == 200
    assert (version.status, version.note) == ("failed", "STOPPED")


def test_stop_is_audited_with_no_text(case: Case) -> None:
    version = case.add()

    case.stop(version)

    [event] = case.db.audit_events
    assert (event.action, event.entity_type, event.entity_id, event.actor_oid) == (
        "template.stop",
        "template_version",
        version.id,
        "oid-m",
    )
    assert event.details == {}


@pytest.mark.parametrize("status", ["pending_review", "confirmed", "failed", "cancelled"])
def test_only_an_analyzing_version_can_be_stopped(case: Case, status: str) -> None:
    version = case.add(status=status)

    response = case.stop(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert version.status == status
    [job] = case.db.jobs.values()
    assert job.state == "pending"  # the job was not touched
    assert not case.db.audit_events


def test_a_stop_that_loses_a_race_with_the_end_of_the_analysis_saves_nothing(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = case.add(job_state="running")

    def finished_first(self: Any, id: Any, from_statuses: Any, to: str, **values: Any) -> bool:
        version.status = "pending_review"  # the worker saved its result a moment earlier
        return False

    monkeypatch.setattr("fakes.FakeTemplateVersions.transition", finished_first)

    response = case.stop(version)

    assert response.status_code == 409
    assert version.status == "pending_review" and version.note is None
    [job] = case.db.jobs.values()
    assert job.state == "running"  # rolled back with the rest: the job stays as it was
    assert not case.db.audit_events


def test_a_failed_save_stops_nothing(case: Case) -> None:
    version = case.add()
    case.db.fail_commit = True

    assert case.stop(version).status_code == 500

    [job] = case.db.jobs.values()
    assert job.state == "pending"
    assert not case.db.audit_events


def test_an_unknown_version_is_404_and_a_consultant_is_403(case: Case) -> None:
    assert case.client.post(f"/templates/{uuid4()}/stop").status_code == 404

    version = case.add()
    case.client.headers["Authorization"] = "Bearer consultant"
    assert case.stop(version).status_code == 403
    assert version.status == "analyzing"


def test_a_stopped_version_can_be_started_again_with_a_new_job(case: Case) -> None:
    version = case.add()
    case.stop(version)

    response = case.client.post(f"/templates/{version.id}/retry")

    assert response.status_code == 200
    assert (version.status, version.note) == ("analyzing", None)
    live = [j for j in case.db.jobs.values() if j.state == "pending"]
    assert len(live) == 1 and live[0].subject_id == version.id
    assert {j.state for j in case.db.jobs.values()} == {"dead", "pending"}


def test_the_stopped_message_is_fixed_text() -> None:
    assert MESSAGES[ErrorCode.STOPPED] == (
        "This was stopped before it finished. You can start it again."
    )
