"""POST /templates/{id}/confirm and DELETE /templates/{id}, with in-memory rows and blobs."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fakes import FakeStore, FakeTemplateVersions, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion
from reports_app.errors import unauthenticated
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import AnalysisResult, analyze_template

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class _Validator:
    def validate(self, token: str) -> CurrentUser:
        if token not in ("consultant", "manager"):
            raise unauthenticated()
        return CONSULTANT if token == "consultant" else MANAGER


@pytest.fixture(scope="module")
def analysis() -> AnalysisResult:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes"))


class Case:
    def __init__(self, analysis: AnalysisResult) -> None:
        self.analysis = analysis
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.client = TestClient(make_app(_Validator(), self.db, self.blobs))
        self.client.headers["Authorization"] = "Bearer manager"

    def add(self, status: str = "pending_review", **fields: Any) -> TemplateVersion:
        version = TemplateVersion(
            uploaded_by="oid-m",
            blob_key=f"templates/{uuid4()}.docx",
            sha256="s",
            status=status,
            template_map=self.analysis.template_map.model_dump(),
            extraction_schema=self.analysis.extraction_schema,
            **fields,
        )
        self.db.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = b"docx"
        return version

    def confirm(self, version: TemplateVersion, body: dict[str, Any] | None = None) -> Any:
        return self.client.post(f"/templates/{version.id}/confirm", json=body)

    def delete(self, version: TemplateVersion) -> Any:
        return self.client.delete(f"/templates/{version.id}")

    def active(self) -> list[TemplateVersion]:
        return [v for v in self.db.template_versions.values() if v.is_active]


@pytest.fixture
def case(analysis: AnalysisResult) -> Case:
    return Case(analysis)


def _policy(version: TemplateVersion, key: str) -> str:
    assert version.template_map is not None
    found = [f for f in version.template_map["fields"] if f["key"] == key]
    found += [g for g in version.template_map["groups"] if g["key"] == key]
    return found[0].get("when_missing") or found[0]["when_empty"]


def test_the_first_confirmation_gets_number_1_and_is_in_use(case: Case) -> None:
    version = case.add()

    response = case.confirm(version)

    assert response.status_code == 200
    assert response.json() == {"id": str(version.id), "status": "confirmed", "number": 1}
    assert (version.status, version.number, version.is_active) == ("confirmed", 1, True)
    assert version.confirmed_by == "oid-m" and version.confirmed_at is not None
    [event] = case.db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.confirm",
        version.id,
        "oid-m",
    )
    assert event.details == {"number": 1, "policy_changes": 0}


def test_a_later_confirmation_takes_the_next_number_and_replaces_the_one_in_use(
    case: Case,
) -> None:
    first = case.add(status="confirmed", number=4, is_active=True)
    second = case.add()

    case.confirm(second)

    assert (second.number, second.is_active) == (5, True)
    assert (first.status, first.is_active) == ("confirmed", False)
    assert case.active() == [second]


def test_policy_changes_are_saved_with_the_version_and_counted(case: Case) -> None:
    version = case.add()
    assert _policy(version, "residence") == "keep_label_blank"

    response = case.confirm(
        version,
        {
            "fields": {"residence": "remove_line"},
            "sections": {"education": "remove_section"},
        },
    )

    assert response.status_code == 200
    assert _policy(version, "residence") == "remove_line"
    assert _policy(version, "education") == "remove_section"
    assert _policy(version, "languages") == "keep_label_blank"  # untouched
    assert case.db.audit_events[0].details == {"number": 1, "policy_changes": 2}


@pytest.mark.parametrize(
    "body",
    [
        {"fields": {"no_such_field": "remove_line"}},
        {"fields": {"residence": "delete_everything"}},
        {"fields": {"residence": "remove_section"}},  # a section policy on a field
        {"sections": {"no_such_section": "remove_section"}},
        {"sections": {"education": "remove_line"}},
        {"fields": {"education": "remove_line"}},  # a section key used as a field
    ],
)
def test_an_invalid_policy_change_is_422_and_nothing_changes(
    case: Case, body: dict[str, Any]
) -> None:
    version = case.add()

    response = case.confirm(version, body)

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"
    assert (version.status, version.number, version.is_active) == ("pending_review", None, False)
    assert _policy(version, "residence") == "keep_label_blank"
    assert not case.db.audit_events


def test_only_the_two_policies_can_be_changed(case: Case) -> None:
    version = case.add()

    response = case.confirm(version, {"fields": {}, "status": "confirmed", "not_applicable": 1})

    assert response.status_code == 400
    assert version.status == "pending_review"


@pytest.mark.parametrize("status", ["analyzing", "failed", "cancelled", "confirmed"])
def test_a_version_that_is_not_waiting_for_review_cannot_be_confirmed(
    case: Case, status: str
) -> None:
    version = case.add(status=status)

    response = case.confirm(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert not case.db.audit_events


def lose_the_race(monkeypatch: pytest.MonkeyPatch, case: Case, winner_status: str) -> None:
    """Another request commits `winner_status` after this one read the version and before it
    writes: the status check of the write then misses."""
    real = FakeTemplateVersions.transition

    def transition(self: FakeTemplateVersions, id: UUID, *args: Any, **values: Any) -> bool:
        case.db.template_versions[id].status = winner_status
        return real(self, id, *args, **values)

    monkeypatch.setattr(FakeTemplateVersions, "transition", transition)


def test_confirm_that_loses_a_race_with_a_delete_is_409_and_changes_nothing(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = case.add()
    lose_the_race(monkeypatch, case, "cancelled")

    response = case.confirm(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert (version.status, version.number, version.is_active) == ("cancelled", None, False)
    assert not case.db.audit_events


@pytest.mark.parametrize(
    ("status", "number"),
    [("analyzing", None), ("failed", None), ("pending_review", None), ("confirmed", 3)],
)
def test_a_version_not_in_use_is_deleted_with_its_file_and_content_and_audited(
    case: Case, status: str, number: int | None
) -> None:
    current = case.add(status="confirmed", number=4, is_active=True)
    version = case.add(status=status, number=number)

    response = case.delete(version)

    assert (response.status_code, response.content) == (204, b"")
    assert version.status == "cancelled"
    assert (version.template_map, version.extraction_schema) == (None, None)
    assert version.number == number  # kept, so the number is never used again
    assert list(case.blobs.blobs) == [current.blob_key]
    [event] = case.db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.delete",
        version.id,
        "oid-m",
    )
    assert event.details == {"number": number or 0}


def test_the_version_in_use_cannot_be_deleted(case: Case) -> None:
    version = case.add(status="confirmed", number=1, is_active=True)

    response = case.delete(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert (version.status, version.is_active) == ("confirmed", True)
    assert version.template_map is not None
    assert case.blobs.blobs
    assert not case.db.audit_events


def test_a_delete_that_loses_a_race_with_a_confirm_is_409_and_keeps_the_file(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = case.add()
    real = FakeTemplateVersions.discard

    def discard(self: FakeTemplateVersions, id: UUID) -> bool:
        version.status, version.is_active = "confirmed", True
        return real(self, id)

    monkeypatch.setattr(FakeTemplateVersions, "discard", discard)

    response = case.delete(version)

    assert response.status_code == 409
    assert (version.status, version.is_active) == ("confirmed", True)
    assert case.blobs.blobs
    assert not case.db.audit_events


def test_a_deleted_version_is_gone_for_a_second_delete(case: Case) -> None:
    version = case.add()
    case.delete(version)

    assert case.delete(version).status_code == 404
    assert len(case.db.audit_events) == 1


def test_a_failed_save_leaves_the_file_in_place(case: Case) -> None:
    version = case.add()
    case.db.fail_commit = True

    assert case.delete(version).status_code == 500

    assert case.blobs.blobs


@pytest.mark.parametrize(("method", "path"), [("POST", "/confirm"), ("DELETE", "")])
def test_an_unknown_version_is_404_and_a_consultant_is_403(
    case: Case, method: str, path: str
) -> None:
    assert case.client.request(method, f"/templates/{uuid4()}{path}").status_code == 404

    version = case.add()
    case.client.headers["Authorization"] = "Bearer consultant"
    assert case.client.request(method, f"/templates/{version.id}{path}").status_code == 403
    assert version.status == "pending_review"
