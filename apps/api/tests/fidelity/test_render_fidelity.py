"""The core promise of the renderer: nothing changes outside the filled fields.

The map comes from the recorded analysis of the synthetic base template (no network). See
docs/testing.md, "Docx fidelity check".
"""

import io
from pathlib import Path
from typing import Any

import checks
import pytest
from docx import Document

from reports_core.docx_safety import open_safe
from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.errors import RenderError
from reports_core.rendering.renderer import render
from reports_core.rendering.values import RenderValues
from reports_core.template.analyzer import analyze_template
from reports_core.template.runs import W
from reports_core.template.template_map import TemplateMap

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
P = f"{{{W}}}p"
TEXT = (f"{{{W}}}t", f"{{{W}}}tab")


def _text(value: str) -> dict[str, Any]:
    return {"value": value, "status": "found"}


def _span(start: str, end: str | None = None, ongoing: bool = False) -> dict[str, Any]:
    return {"start": start, "end": end, "ongoing": ongoing, "status": "found"}


MISSING: dict[str, Any] = {"value": None, "status": "not_in_cv"}

CV: dict[str, Any] = {
    "candidate_name": _text("Ana Example"),
    "residence": _text("Sampletown"),
    "birth_year": _text("1985"),
    "languages": _text("English, Spanish"),
    "family_status": MISSING,
    "education_level": _text("MSc"),
    "availability": MISSING,
    "notice_period": _text("1 month"),
    "driving_licence": MISSING,
    "education": [
        {"education_date": _span("2008", "2010"), "education_item": _text("MSc Sample University")},
        {"education_date": _span("2004", "2008"), "education_item": _text("BSc Sample College")},
    ],
    "certifications": [
        {"certification_date": _span("2015"), "certification_item": _text("Sample Cert")}
    ],
    "board_roles": [{"board_role_date": _span("2020"), "board_role_item": _text("Sample Board")}],
    "publications": [
        {"publication_date": _span("2019"), "publication_item": _text("Sample Paper")}
    ],
    "current_employer": _text("Acme"),
    "current_role": _text("Lead"),
    "career": [
        {
            "career_company_date_range": _span("2018-01", None, True),
            "career_company_name": _text("Acme"),
            "career_company_description": _text("A fictional company."),
            "positions": [
                {
                    "career_position_date_range": _span("2021-03", None, True),
                    "career_position_title": _text("Lead"),
                },
                {
                    "career_position_date_range": _span("2018-01", "2021-02"),
                    "career_position_title": _text("Dev"),
                },
            ],
        },
        {
            "career_company_date_range": _span("2012-06", "2017-12"),
            "career_company_name": _text("Zeta"),
            "career_company_description": MISSING,
            "positions": [
                {
                    "career_position_date_range": _span("2012-06", "2017-12"),
                    "career_position_title": _text("Analyst"),
                }
            ],
        },
    ],
}
SOURCES = {
    "position.job_title": "Data Engineer",
    "position.hiring_company": "Northwind",
    "position.consultant_email": "consultant@example.test",
    "system.report_date": "2026-11-14",
}


@pytest.fixture(scope="module")
def template() -> bytes:
    return (FIXTURES / "templates" / "base.docx").read_bytes()


@pytest.fixture(scope="module")
def tmap(template: bytes) -> TemplateMap:
    return analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes")).template_map


@pytest.fixture(scope="module")
def report(template: bytes, tmap: TemplateMap) -> bytes:
    return render(template, tmap, RenderValues(CV, SOURCES))


def test_the_report_opens_with_python_docx(report: bytes) -> None:
    doc = Document(io.BytesIO(report))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Ana Example" in text and "Data Engineer" in text and "Northwind" in text
    assert "XXXX" not in text
    # The consultant prompt is the only bracketed text that stays.
    assert [line for line in text.splitlines() if "[" in line] == [
        "[Consultant: write your comments here]"
    ]


def test_every_part_that_is_not_content_is_byte_identical(template: bytes, report: bytes) -> None:
    checks.check_other_parts(template, report)


def test_static_and_consultant_prompt_elements_are_unchanged(
    template: bytes, tmap: TemplateMap, report: bytes
) -> None:
    checks.check_static(template, tmap, report)


def test_the_section_properties_are_unchanged(template: bytes, report: bytes) -> None:
    checks.check_sections(template, report)


def test_filled_runs_keep_formatting_that_the_template_had(template: bytes, report: bytes) -> None:
    checks.check_run_formatting(template, report)


def test_the_header_is_filled_and_the_page_field_survives(report: bytes) -> None:
    parts = open_safe(report).parts
    assert b"Confidential - Ana Example" in parts["word/header1.xml"]
    footer = parts["word/footer1.xml"]
    assert b"PAGE" in footer


def test_the_career_has_the_expected_layouts(report: bytes) -> None:
    text = [
        "".join("\t" if e.tag.endswith("}tab") else e.text or "" for e in p.iter(*TEXT))
        for p in open_safe(report).xml("word/document.xml").iter(P)
    ]
    career = text[text.index("Career") + 1 : text.index("Comments")]
    # Newest first: Acme (ongoing, two positions, newest position first), then Zeta. Acme has
    # its company line with the positions below it. Zeta has one position and nothing else to
    # show, so it takes the one-line layout. An ongoing role ends in "present".
    assert career == [
        "2018-01 - present\tAcme",
        "A fictional company.",
        "2021-03 - present\tLead",
        "2018-01 - 2021-02\tDev",
        "2012-06 - 2017-12\tZeta. Analyst",
    ]


def test_a_map_with_an_unknown_block_is_an_error(template: bytes, tmap: TemplateMap) -> None:
    extra = tmap.blocks[0].model_copy(update={"id": "b999"})
    broken = tmap.model_copy(update={"blocks": [*tmap.blocks, extra]})
    with pytest.raises(RenderError) as info:
        render(template, broken, RenderValues(CV, SOURCES))
    assert info.value.code == "map_mismatch"
