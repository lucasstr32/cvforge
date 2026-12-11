"""A template's name and description: the default at upload, PATCH /templates/{id}, the list
and the review, with in-memory rows and blobs."""

import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion
from reports_app.errors import unauthenticated
from reports_app.services.templates import MAX_DESCRIPTION, MAX_NAME, default_name

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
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

    def add(self, status: str = "pending_review", **fields: Any) -> TemplateVersion:
        version = TemplateVersion(
            uploaded_by="oid-m", blob_key=f"templates/{uuid4()}.docx", sha256="s", status=status,
            **fields,
        )  # fmt: skip
        self.db.template_versions[version.id] = version
        return version

    def patch(self, version: TemplateVersion, body: Any) -> Any:
        return self.client.patch(f"/templates/{version.id}", json=body)

    def upload(self, file_name: str) -> TemplateVersion:
        data = (FIXTURES / "templates" / "base.docx").read_bytes()
        assert self.client.post("/templates", files={"file": (file_name, data)}).status_code == 202
        return next(iter(self.db.template_versions.values()))


@pytest.fixture
def case() -> Case:
    return Case()


# The default name at upload.


@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        ("Senior Report.docx", "Senior Report"),
        ("Senior Report.DOCX", "Senior Report"),
        ("../../etc/Report.docx", "Report"),
        ("C:\\Users\\someone\\Report.docx", "Report"),
        ("  spaced \t out\nname .docx", "spaced out name"),
        ("report.v2.docx", "report.v2"),
        ("no extension", "no extension"),
        (".docx", None),
        ("   .docx", None),
        ("", None),
        (None, None),
        ("folder/", None),
    ],
)
def test_the_default_name_is_the_file_name_without_path_and_extension(
    file_name: str | None, expected: str | None
) -> None:
    assert default_name(file_name) == expected


def test_a_long_default_name_is_cut_to_the_limit() -> None:
    name = default_name("x" * 200 + ".docx")

    assert name == "x" * MAX_NAME


def test_an_uploaded_template_is_named_after_its_file(case: Case) -> None:
    version = case.upload("Quarterly Report.docx")

    assert (version.name, version.description) == ("Quarterly Report", None)


# PATCH /templates/{id}


def test_the_details_are_saved_and_returned(case: Case) -> None:
    version = case.add()

    response = case.patch(version, {"name": "Board report", "description": "For the board"})

    assert response.status_code == 200
    assert response.json() == {
        "id": str(version.id),
        "name": "Board report",
        "description": "For the board",
    }
    assert (version.name, version.description) == ("Board report", "For the board")


def test_text_is_trimmed_and_inner_whitespace_and_line_breaks_become_one_space(
    case: Case,
) -> None:
    version = case.add()

    response = case.patch(
        version, {"name": "  Board \t  report\r\n 2 ", "description": "line one\n\nline  two\n"}
    )

    assert response.json()["name"] == "Board report 2"
    assert response.json()["description"] == "line one line two"


@pytest.mark.parametrize("blank", [None, "", "   ", "\n\t "])
def test_blank_text_clears_the_field(case: Case, blank: str | None) -> None:
    version = case.add(name="Old", description="Old text")

    response = case.patch(version, {"name": blank, "description": blank})

    assert response.status_code == 200
    assert response.json() == {"id": str(version.id), "name": None, "description": None}
    assert (version.name, version.description) == (None, None)


def test_the_limits_apply_after_cleaning(case: Case) -> None:
    version = case.add()
    padded_name = "  " + "n" * MAX_NAME + "  \n"
    spaced_description = ("d " * 100).strip()  # 199 characters

    response = case.patch(version, {"name": padded_name, "description": spaced_description})

    assert response.status_code == 200
    assert len(response.json()["name"]) == MAX_NAME
    assert len(response.json()["description"]) == 199


@pytest.mark.parametrize(
    "body",
    [
        {"name": "n" * (MAX_NAME + 1), "description": None},
        {"name": None, "description": "d" * (MAX_DESCRIPTION + 1)},
    ],
)
def test_text_over_the_limit_is_400_and_nothing_changes(case: Case, body: dict[str, Any]) -> None:
    version = case.add(name="Old", description="Old text")

    response = case.patch(version, body)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"
    assert (version.name, version.description) == ("Old", "Old text")
    assert not case.db.audit_events


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x"},  # both keys are needed
        {"description": "x"},
        {},
        {"name": "x", "description": "y", "status": "confirmed"},  # extra keys are refused
        {"name": 5, "description": None},
        {"name": ["a"], "description": None},
    ],
)
def test_a_bad_body_is_400(case: Case, body: dict[str, Any]) -> None:
    version = case.add(name="Old")

    response = case.patch(version, body)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"
    assert version.name == "Old" and version.status == "pending_review"


@pytest.mark.parametrize("status", ["analyzing", "pending_review", "confirmed", "failed"])
def test_the_details_can_be_edited_in_any_status_except_deleted(case: Case, status: str) -> None:
    version = case.add(status=status)

    assert case.patch(version, {"name": "New", "description": None}).status_code == 200
    assert version.name == "New" and version.status == status


def test_a_deleted_or_unknown_version_is_404(case: Case) -> None:
    deleted = case.add(status="cancelled", name="Kept")

    assert case.patch(deleted, {"name": "New", "description": None}).status_code == 404
    assert deleted.name == "Kept"
    unknown = case.client.patch(f"/templates/{uuid4()}", json={"name": None, "description": None})
    assert unknown.status_code == 404


def test_a_consultant_cannot_edit_the_details(case: Case) -> None:
    version = case.add(name="Old")
    case.client.headers["Authorization"] = "Bearer consultant"

    assert case.patch(version, {"name": "New", "description": None}).status_code == 403
    assert version.name == "Old"


def test_editing_during_analysis_leaves_the_analysis_alone(case: Case) -> None:
    version = case.add(status="analyzing")

    case.patch(version, {"name": "Renamed", "description": "While analyzing"})

    assert (version.status, version.template_map, version.note) == ("analyzing", None, None)


# Audit and logs


def test_the_audit_event_has_no_text(case: Case) -> None:
    version = case.add()

    case.patch(version, {"name": "Secret name", "description": "Secret description"})

    [event] = case.db.audit_events
    assert (event.action, event.entity_id, event.actor_oid) == (
        "template.edit_details",
        version.id,
        "oid-m",
    )
    assert "Secret" not in repr(event)


def test_a_failed_save_changes_no_audit_event(case: Case) -> None:
    version = case.add()
    case.db.fail_commit = True

    assert case.patch(version, {"name": "New", "description": None}).status_code == 500
    assert not case.db.audit_events


def test_no_name_or_description_reaches_a_log_line(
    case: Case, caplog: pytest.LogCaptureFixture
) -> None:
    version = case.add()

    with caplog.at_level(logging.DEBUG):
        case.patch(version, {"name": "Secret name", "description": "Secret description"})
        case.patch(version, {"name": "n" * 500, "description": "Secret description"})  # a 400
        case.upload("Secret upload name.docx")

    assert "Secret" not in caplog.text


def test_a_400_for_a_long_name_does_not_echo_it(case: Case) -> None:
    version = case.add()

    response = case.patch(version, {"name": "Secret" + "n" * 100, "description": None})

    assert "Secret" not in response.text


# The list and the review


def test_the_list_and_the_review_carry_the_name_and_description(case: Case) -> None:
    version = case.add(name="Board report", description="For the board", number=None)

    [item] = case.client.get("/templates").json()
    review = case.client.get(f"/templates/{version.id}/review").json()

    assert (item["name"], item["description"]) == ("Board report", "For the board")
    assert (review["name"], review["description"], review["number"]) == (
        "Board report",
        "For the board",
        None,
    )


def test_the_review_of_a_confirmed_version_has_its_number(case: Case) -> None:
    version = case.add(status="confirmed", number=3)

    review = case.client.get(f"/templates/{version.id}/review").json()

    assert review["number"] == 3
    assert (review["name"], review["description"]) == (None, None)  # an older template has none


def test_deleting_a_version_clears_its_name_and_description(case: Case) -> None:
    version = case.add(name="Board report", description="Text")

    assert case.client.delete(f"/templates/{version.id}").status_code == 204

    assert (version.status, version.name, version.description) == ("cancelled", None, None)
