"""POST /templates/{id}/retry: a failed analysis is queued again, with in-memory rows and blobs."""

from typing import Any
from uuid import uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion
from reports_app.errors import unauthenticated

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

    def add(self, status: str = "failed", **fields: Any) -> TemplateVersion:
        version = TemplateVersion(
            uploaded_by="oid-m", blob_key=f"templates/{uuid4()}.docx", sha256="s", status=status,
            **fields,
        )  # fmt: skip
        self.db.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = b"docx"
        return version

    def retry(self, version: TemplateVersion) -> Any:
        return self.client.post(f"/templates/{version.id}/retry")


@pytest.fixture
def case() -> Case:
    return Case()


def test_retry_puts_a_failed_version_back_to_analyzing_and_clears_the_note(case: Case) -> None:
    version = case.add(note="TEMPLATE_NOT_UNDERSTOOD")

    response = case.retry(version)

    assert response.status_code == 200
    assert response.json()["id"] == str(version.id)
    assert response.json()["status"] == "analyzing"
    assert (version.status, version.note) == ("analyzing", None)
    assert case.blobs.blobs[version.blob_key] == b"docx"  # the file is kept


def test_retry_queues_a_new_analysis_job_and_is_audited(case: Case) -> None:
    version = case.add()

    case.retry(version)

    [job] = case.db.jobs.values()
    assert (job.kind, job.subject_id) == ("analyze_template", version.id)
    assert job.idempotency_key.startswith(f"analyze_template:{version.id}:retry:")
    [event] = case.db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.retry",
        version.id,
        "oid-m",
    )


def test_a_second_retry_after_another_failure_queues_another_job(case: Case) -> None:
    version = case.add()
    case.retry(version)
    version.status = "failed"  # the second analysis failed too

    assert case.retry(version).status_code == 200

    keys = {job.idempotency_key for job in case.db.jobs.values()}
    assert len(keys) == 2
    assert len(case.db.audit_events) == 2


@pytest.mark.parametrize("status", ["analyzing", "pending_review", "confirmed", "cancelled"])
def test_only_a_failed_version_can_be_retried(case: Case, status: str) -> None:
    version = case.add(status=status)

    response = case.retry(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert version.status == status
    assert not case.db.jobs
    assert not case.db.audit_events


def test_a_retry_that_loses_a_race_is_409_and_queues_nothing(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = case.add()
    # Another request moves the version on between the read and the write.
    monkeypatch.setattr(
        "fakes.FakeTemplateVersions.transition", lambda self, *args, **kwargs: False
    )

    response = case.retry(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert not case.db.jobs
    assert not case.db.audit_events


def test_a_failed_save_queues_nothing(case: Case) -> None:
    version = case.add()
    case.db.fail_commit = True

    assert case.retry(version).status_code == 500

    assert not case.db.jobs
    assert not case.db.audit_events


def test_an_unknown_version_is_404_and_a_consultant_is_403(case: Case) -> None:
    assert case.client.post(f"/templates/{uuid4()}/retry").status_code == 404

    version = case.add()
    case.client.headers["Authorization"] = "Bearer consultant"
    assert case.retry(version).status_code == 403
    assert version.status == "failed"
    assert not case.db.jobs
