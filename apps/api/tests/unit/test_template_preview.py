"""POST /templates/{id}/preview.docx: the sample with unsaved choices and one element missing."""

import copy
import io
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from docx import Document
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion
from reports_app.errors import unauthenticated
from reports_core.docx_safety import open_safe
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import AnalysisResult, analyze_template
from reports_core.template.runs import W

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
    def __init__(self, analysis: AnalysisResult, token: str = "manager") -> None:
        self.analysis = analysis
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.client = TestClient(make_app(_Validator(), self.db, self.blobs))
        self.client.headers["Authorization"] = f"Bearer {token}"

    def add(self, status: str = "pending_review") -> TemplateVersion:
        version = TemplateVersion(
            uploaded_by="oid-m",
            blob_key=f"templates/{uuid4()}.docx",
            sha256="s",
            status=status,
            template_map=self.analysis.template_map.model_dump(),
            extraction_schema=self.analysis.extraction_schema,
        )
        self.db.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = (FIXTURES / "templates" / "base.docx").read_bytes()
        return version

    def preview(self, version: TemplateVersion, body: dict[str, Any] | None = None) -> Any:
        return self.client.post(f"/templates/{version.id}/preview.docx", json=body)


@pytest.fixture
def case(analysis: AnalysisResult) -> Case:
    return Case(analysis)


def _lines(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs]


def _bookmarks(content: bytes) -> list[str]:
    root = open_safe(content).xml("word/document.xml")
    return [el.get(f"{{{W}}}name", "") for el in root.iter(f"{{{W}}}bookmarkStart")]


def test_the_preview_is_inline_marked_and_filled_with_samples(case: Case) -> None:
    response = case.preview(case.add())

    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.headers["cache-control"] == "no-store"
    assert "SAMPLE candidate name" in _lines(response.content)
    assert "el.candidate_name." in "".join(_bookmarks(response.content))


def test_the_body_is_optional_and_a_confirmed_version_can_be_previewed(case: Case) -> None:
    assert (
        case.client.post(f"/templates/{case.add('confirmed').id}/preview.docx").status_code == 200
    )


def test_unsaved_choices_are_applied(case: Case) -> None:
    version = case.add()
    case_lines = _lines(case.preview(version, {"missing": "residence"}).content)
    removed = case.preview(
        version,
        {"fields": {"residence": "remove_line"}, "missing": "residence"},
    )

    assert "Residence:\t" in case_lines  # the stored policy keeps the label
    assert not any("Residence" in line for line in _lines(removed.content))


def test_a_missing_section_follows_its_policy(case: Case) -> None:
    version = case.add()
    kept = case.preview(
        version, {"sections": {"publications": "keep_heading_blank_row"}, "missing": "publications"}
    )
    removed = case.preview(version, {"missing": "publications"})  # the stored policy removes it

    assert "Publications" in _lines(kept.content)
    assert "Publications" not in _lines(removed.content)
    assert "SAMPLE education item" in "\n".join(_lines(removed.content))


def test_a_missing_position_field_and_a_nested_field(case: Case) -> None:
    version = case.add()

    lines = _lines(case.preview(version, {"missing": "job_title"}).content)
    nested = "\n".join(_lines(case.preview(version, {"missing": "career_position_title"}).content))

    assert "SAMPLE job title" not in lines and "SAMPLE candidate name" in lines
    assert "SAMPLE career position title" not in nested
    assert "SAMPLE career company name" in nested


def test_a_preview_saves_nothing(case: Case) -> None:
    version = case.add()
    before = copy.deepcopy(version.template_map)

    response = case.preview(
        version,
        {"fields": {"residence": "remove_line"}, "sections": {"education": "remove_section"}},
    )

    assert response.status_code == 200
    assert version.template_map == before
    assert (version.status, version.number, version.is_active) == ("pending_review", None, False)
    assert not case.db.audit_events


@pytest.mark.parametrize(
    "body",
    [
        {"fields": {"no_such_field": "remove_line"}},
        {"fields": {"residence": "remove_section"}},
        {"sections": {"no_such_section": "remove_section"}},
        {"sections": {"education": "remove_line"}},
        {"missing": "no_such_element"},
    ],
)
def test_unknown_keys_and_values_are_refused_like_confirm(case: Case, body: dict[str, Any]) -> None:
    response = case.preview(case.add(), body)

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"
    assert not case.db.audit_events


def test_other_fields_in_the_body_are_refused(case: Case) -> None:
    assert case.preview(case.add(), {"status": "confirmed"}).status_code == 400


def test_a_consultant_is_refused(analysis: AnalysisResult) -> None:
    case = Case(analysis, "consultant")

    assert case.preview(case.add()).status_code == 403


@pytest.mark.parametrize("status", ["analyzing", "failed", "cancelled"])
def test_a_version_that_cannot_be_reviewed_is_not_found(
    analysis: AnalysisResult, status: str
) -> None:
    case = Case(analysis)

    assert case.preview(case.add(status)).status_code == 404
    assert case.preview(case.add(status), {"missing": "nope"}).status_code == 404


def test_an_unknown_version_is_not_found(case: Case) -> None:
    assert case.client.post(f"/templates/{uuid4()}/preview.docx").status_code == 404
