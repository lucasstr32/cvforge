"""POST /templates/{id}/confirm and /cancel, with in-memory rows and blobs."""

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

    def cancel(self, version: TemplateVersion) -> Any:
        return self.client.post(f"/templates/{version.id}/cancel")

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


def test_confirm_that_loses_a_race_with_a_cancel_is_409_and_changes_nothing(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = case.add()
    lose_the_race(monkeypatch, case, "cancelled")

    response = case.confirm(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert (version.status, version.number, version.is_active) == ("cancelled", None, False)
    assert not case.db.audit_events


@pytest.mark.parametrize("winner", ["confirmed", "cancelled"])
def test_cancel_that_loses_a_race_is_409_and_keeps_the_file(
    case: Case, monkeypatch: pytest.MonkeyPatch, winner: str
) -> None:
    version = case.add()
    lose_the_race(monkeypatch, case, winner)

    response = case.cancel(version)

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE"
    assert version.status == winner
    assert case.blobs.blobs
    assert not case.db.audit_events


def test_cancel_marks_the_version_cancelled_deletes_the_file_and_is_audited(case: Case) -> None:
    version = case.add()

    response = case.cancel(version)

    assert response.status_code == 200
    assert response.json()["id"] == str(version.id)
    assert response.json()["status"] == "cancelled"
    assert (version.status, version.is_active) == ("cancelled", False)
    assert not case.blobs.blobs
    [event] = case.db.audit_events
    assert (event.action, event.entity_id) == ("template.cancel", version.id)


@pytest.mark.parametrize("status", ["analyzing", "failed"])
def test_an_unfinished_version_can_be_cancelled(case: Case, status: str) -> None:
    version = case.add(status=status)

    assert case.cancel(version).status_code == 200
    assert version.status == "cancelled"


@pytest.mark.parametrize("status", ["confirmed", "cancelled"])
def test_a_confirmed_or_cancelled_version_cannot_be_cancelled(case: Case, status: str) -> None:
    version = case.add(status=status)

    response = case.cancel(version)

    assert response.status_code == 409
    assert version.status == status
    assert case.blobs.blobs  # the file is kept


def test_a_failed_save_leaves_the_file_in_place(case: Case) -> None:
    version = case.add()
    case.db.fail_commit = True

    response = case.cancel(version)

    assert response.status_code == 500

    assert case.blobs.blobs


@pytest.mark.parametrize("action", ["confirm", "cancel"])
def test_an_unknown_version_is_404_and_a_consultant_is_403(case: Case, action: str) -> None:
    assert case.client.post(f"/templates/{uuid4()}/{action}").status_code == 404

    version = case.add()
    case.client.headers["Authorization"] = "Bearer consultant"
    assert case.client.post(f"/templates/{version.id}/{action}").status_code == 403
    assert version.status == "pending_review"
