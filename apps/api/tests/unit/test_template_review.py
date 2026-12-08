"""The review tree of the base template, and GET /templates/{id}/review."""

import io
from pathlib import Path
from uuid import uuid4

import pytest
from docx import Document
from fakes import FakeStore, InMemoryBlobStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import TemplateVersion
from reports_app.errors import unauthenticated
from reports_app.services.template_review import build_review_tree
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


@pytest.fixture(scope="module")
def analysis():  # noqa: ANN201
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes"))


def test_the_base_template_gives_root_fields_and_nested_sections(analysis) -> None:  # noqa: ANN001
    tree = build_review_tree(analysis.template_map.model_dump(), analysis.warnings)

    assert [f.key for f in tree.fields][:3] == ["candidate_name", "job_title", "client_name"]
    assert [g.key for g in tree.sections] == [
        "education",
        "certifications",
        "board_roles",
        "publications",
        "career",
    ]
    career = tree.sections[-1]
    assert [f.key for f in career.fields] == [
        "career_company_date_range",
        "career_company_name",
        "career_company_description",
    ]
    assert [g.key for g in career.sections] == ["positions"]
    assert [f.key for f in career.sections[0].fields] == [
        "career_position_date_range",
        "career_position_title",
    ]
    assert (tree.field_count, tree.section_count) == (28, 6)
    assert tree.warnings == analysis.warnings


def test_each_field_and_section_carries_its_label_source_and_suggested_policy(
    analysis,  # noqa: ANN001
) -> None:
    tree = build_review_tree(analysis.template_map.model_dump(), [])

    by_key = {f.key: f for f in tree.fields}
    assert (by_key["residence"].label, by_key["residence"].source) == ("Residence", "cv")
    assert by_key["residence"].when_missing == "keep_label_blank"
    assert by_key["job_title"].source == "position.job_title"
    assert by_key["job_title"].when_missing == "remove_line"
    sections = {g.key: g for g in tree.sections}
    assert sections["certifications"].label == "Certifications"
    assert sections["certifications"].when_empty == "remove_section"
    assert sections["education"].when_empty == "keep_heading_blank_row"


class _Validator:
    def validate(self, token: str) -> CurrentUser:
        if token not in ("consultant", "manager"):
            raise unauthenticated()
        return CONSULTANT if token == "consultant" else MANAGER


def _client(db: FakeStore) -> TestClient:
    client = TestClient(make_app(_Validator(), db, InMemoryBlobStore()))
    client.headers["Authorization"] = "Bearer manager"
    return client


def test_review_of_a_pending_version_returns_the_tree(analysis) -> None:  # noqa: ANN001
    db = FakeStore()
    version = TemplateVersion(
        uploaded_by="oid-m",
        blob_key="templates/t.docx",
        sha256="s",
        status="pending_review",
        template_map=analysis.template_map.model_dump(),
        analysis_warnings=analysis.warnings,
    )
    db.template_versions[version.id] = version

    response = _client(db).get(f"/templates/{version.id}/review")

    body = response.json()
    assert response.status_code == 200
    assert (body["id"], body["status"], body["note"]) == (str(version.id), "pending_review", None)
    assert body["tree"]["field_count"] == 28
    assert body["tree"]["warnings"] == analysis.warnings


@pytest.mark.parametrize(("status", "note"), [("analyzing", None), ("failed", "TEMPLATE_REJECTED")])
def test_review_of_an_unfinished_version_has_no_tree(status: str, note: str | None) -> None:
    db = FakeStore()
    version = TemplateVersion(
        uploaded_by="oid-m", blob_key="templates/t.docx", sha256="s", status=status, note=note
    )
    db.template_versions[version.id] = version

    body = _client(db).get(f"/templates/{version.id}/review").json()

    assert (body["status"], body["note"], body["tree"]) == (status, note, None)


def test_an_unknown_version_is_404_and_a_consultant_is_403() -> None:
    db = FakeStore()
    client = _client(db)
    assert client.get(f"/templates/{uuid4()}/review").status_code == 404

    client.headers["Authorization"] = "Bearer consultant"
    assert client.get(f"/templates/{uuid4()}/review").status_code == 403


def _analyzed(db: FakeStore, blobs: InMemoryBlobStore, analysis, status: str) -> TemplateVersion:  # noqa: ANN001
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    version = TemplateVersion(
        uploaded_by="oid-m",
        blob_key="templates/t.docx",
        sha256="s",
        status=status,
        template_map=analysis.template_map.model_dump(),
        extraction_schema=analysis.extraction_schema,
    )
    db.template_versions[version.id] = version
    blobs.blobs[version.blob_key] = docx
    return version


def test_the_sample_is_a_valid_docx_with_only_marked_fake_values(analysis) -> None:  # noqa: ANN001
    db, blobs = FakeStore(), InMemoryBlobStore()
    version = _analyzed(db, blobs, analysis, "pending_review")
    client = TestClient(make_app(_Validator(), db, blobs))
    client.headers["Authorization"] = "Bearer manager"

    response = client.get(f"/templates/{version.id}/sample.docx")

    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")
    text = "\n".join(p.text for p in Document(io.BytesIO(response.content)).paragraphs)
    assert "SAMPLE candidate name" in text


@pytest.mark.parametrize("status", ["analyzing", "failed", "cancelled"])
def test_there_is_no_sample_for_a_version_that_is_not_reviewable(
    analysis,  # noqa: ANN001
    status: str,
) -> None:
    db, blobs = FakeStore(), InMemoryBlobStore()
    version = _analyzed(db, blobs, analysis, status)
    client = TestClient(make_app(_Validator(), db, blobs))
    client.headers["Authorization"] = "Bearer manager"

    assert client.get(f"/templates/{version.id}/sample.docx").status_code == 404


def test_a_consultant_cannot_get_a_sample(analysis) -> None:  # noqa: ANN001
    db, blobs = FakeStore(), InMemoryBlobStore()
    version = _analyzed(db, blobs, analysis, "pending_review")
    client = TestClient(make_app(_Validator(), db, blobs))
    client.headers["Authorization"] = "Bearer consultant"

    assert client.get(f"/templates/{version.id}/sample.docx").status_code == 403
