"""GET /templates, POST /templates/{id}/activate and GET /templates/{id}/file, with in-memory
rows and blobs."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fakes import FakeStore, FakeTemplateVersions, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion, User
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

    def add(self, status: str = "confirmed", **fields: Any) -> TemplateVersion:
        version = TemplateVersion(
            uploaded_by="oid-u",
            blob_key=f"templates/{uuid4()}.docx",
            sha256="s",
            status=status,
            **fields,
        )
        self.db.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = b"original docx"
        return version


@pytest.fixture
def case() -> Case:
    return Case()


def test_the_list_has_the_confirmed_versions_newest_first(case: Case) -> None:
    at = datetime(2026, 1, 2, tzinfo=UTC)
    v1 = case.add(number=1, note=None, confirmed_by="oid-m", confirmed_at=at, created_at=at)
    v2 = case.add(number=2, is_active=True, confirmed_by="oid-m", confirmed_at=at, created_at=at)
    case.add(status="cancelled")

    response = case.client.get("/templates")

    assert response.status_code == 200
    assert [(v["id"], v["number"], v["in_use"]) for v in response.json()] == [
        (str(v2.id), 2, True),
        (str(v1.id), 1, False),
    ]
    assert response.json()[1] == {
        "id": str(v1.id),
        "number": 1,
        "name": None,
        "description": None,
        "status": "confirmed",
        "note": None,
        "uploaded_by": None,  # this account does not exist
        "uploaded_at": "2026-01-02T00:00:00Z",
        "confirmed_by": "m@example.test",
        "confirmed_at": "2026-01-02T00:00:00Z",
        "in_use": False,
    }


def test_the_list_starts_with_the_unfinished_versions_newest_first(case: Case) -> None:
    def day(number: int) -> datetime:
        return datetime(2026, 1, number, tzinfo=UTC)

    confirmed = case.add(number=1, is_active=True, created_at=day(1))
    failed = case.add(status="failed", note="AI_UNAVAILABLE", created_at=day(2))
    review = case.add(status="pending_review", created_at=day(3))
    analyzing = case.add(status="analyzing", created_at=day(4))
    case.add(status="cancelled", created_at=day(5))

    listed = case.client.get("/templates").json()

    assert [(v["id"], v["status"], v["note"]) for v in listed] == [
        (str(analyzing.id), "analyzing", None),
        (str(review.id), "pending_review", None),
        (str(failed.id), "failed", "AI_UNAVAILABLE"),
        (str(confirmed.id), "confirmed", None),
    ]


def test_the_list_says_who_uploaded_and_confirmed_by_email(case: Case) -> None:
    uploader = User(email="uploader@example.test", role="Manager")
    case.db.users[uploader.id] = uploader
    version = case.add(number=1, confirmed_by="oid-m")
    version.uploaded_by = str(uploader.id)

    [listed] = case.client.get("/templates").json()

    assert listed["uploaded_by"] == "uploader@example.test"
    assert listed["confirmed_by"] == MANAGER.email
    assert str(uploader.id) not in str(listed)


def test_the_list_is_empty_when_every_template_was_deleted(case: Case) -> None:
    case.add(status="cancelled")

    assert case.client.get("/templates").json() == []


def test_a_consultant_gets_403_on_the_list(case: Case) -> None:
    case.client.headers["Authorization"] = "Bearer consultant"

    assert case.client.get("/templates").status_code == 403


def test_activating_an_earlier_version_swaps_the_one_in_use_and_audits_it(case: Case) -> None:
    v1 = case.add(number=1)
    v2 = case.add(number=2, is_active=True)

    response = case.client.post(f"/templates/{v1.id}/activate")

    assert response.status_code == 200
    assert response.json() == {"id": str(v1.id), "status": "confirmed", "number": 1}
    assert (v1.is_active, v2.is_active) == (True, False)
    [event] = case.db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.activate",
        v1.id,
        "oid-m",
    )
    assert event.details == {"number": 1}


def test_activating_the_version_in_use_changes_nothing_and_writes_no_event(case: Case) -> None:
    v1 = case.add(number=1, is_active=True)

    response = case.client.post(f"/templates/{v1.id}/activate")

    assert response.status_code == 200
    assert v1.is_active
    assert not case.db.audit_events


@pytest.mark.parametrize("status", ["analyzing", "pending_review", "cancelled", "failed"])
def test_a_version_that_is_not_confirmed_cannot_be_activated(case: Case, status: str) -> None:
    current = case.add(number=1, is_active=True)
    version = case.add(status=status)

    response = case.client.post(f"/templates/{version.id}/activate")

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert (current.is_active, version.is_active) == (True, False)
    assert not case.db.audit_events


def test_a_version_deleted_meanwhile_is_not_put_back_in_use(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = case.add(number=2, is_active=True)
    version = case.add(number=1)
    real = FakeTemplateVersions.transition

    def transition(self: FakeTemplateVersions, id: UUID, *args: Any, **values: Any) -> bool:
        version.status = "cancelled"  # another Manager's delete was saved first
        return real(self, id, *args, **values)

    monkeypatch.setattr(FakeTemplateVersions, "transition", transition)

    response = case.client.post(f"/templates/{version.id}/activate")

    assert response.status_code == 409
    assert (current.is_active, version.is_active) == (True, False)
    assert version.status == "cancelled"
    assert not case.db.audit_events


def test_activating_an_unknown_version_gets_404(case: Case) -> None:
    assert case.client.post(f"/templates/{uuid4()}/activate").status_code == 404


def test_a_failed_save_keeps_no_audit_event(case: Case) -> None:
    v1 = case.add(number=1)
    case.add(number=2, is_active=True)
    case.db.fail_commit = True

    response = case.client.post(f"/templates/{v1.id}/activate")

    assert response.status_code == 500

    assert not case.db.audit_events


def test_a_consultant_gets_403_on_activate(case: Case) -> None:
    version = case.add(number=1)
    case.client.headers["Authorization"] = "Bearer consultant"

    assert case.client.post(f"/templates/{version.id}/activate").status_code == 403
    assert not version.is_active


def test_the_original_file_downloads_as_an_attachment(case: Case) -> None:
    version = case.add(number=1)

    response = case.client.get(f"/templates/{version.id}/file")

    assert response.status_code == 200
    assert response.content == b"original docx"
    assert response.headers["content-disposition"] == 'attachment; filename="template-v1.docx"'
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_cancelled_or_unknown_version_has_no_file(case: Case) -> None:
    cancelled = case.add(status="cancelled")

    assert case.client.get(f"/templates/{cancelled.id}/file").status_code == 404
    assert case.client.get(f"/templates/{uuid4()}/file").status_code == 404


def test_a_consultant_gets_403_on_the_file(case: Case) -> None:
    version = case.add(number=1)
    case.client.headers["Authorization"] = "Bearer consultant"

    assert case.client.get(f"/templates/{version.id}/file").status_code == 403
