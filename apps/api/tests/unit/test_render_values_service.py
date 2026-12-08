from datetime import date
from typing import get_args

from reports_app.domain.entities import Position
from reports_app.services.render_values import build_render_values, candidate_name
from reports_core.template.template_map import Source


def _position() -> Position:
    return Position(
        job_title="Data Engineer", hiring_company="Contoso", created_by_email="a@b.test"
    )


def test_every_source_in_the_vocabulary_resolves() -> None:
    values = build_render_values({"name": {}}, _position(), date(2026, 11, 15))

    for source in get_args(Source):
        if source != "cv":
            assert values.sources[source]


def test_sources_come_from_the_position_and_the_date() -> None:
    values = build_render_values({"name": {}}, _position(), date(2026, 11, 15))

    assert values.sources == {
        "position.job_title": "Data Engineer",
        "position.hiring_company": "Contoso",
        "position.consultant_email": "a@b.test",
        "system.report_date": "2026-11-15",
    }


def test_the_extraction_is_passed_through() -> None:
    extraction = {"name": {"status": "found", "value": "Ana"}}

    assert build_render_values(extraction, _position(), date(2026, 11, 15)).cv is extraction


def test_the_candidate_name_is_the_first_found_name_field() -> None:
    extraction = {
        "email": {"status": "found", "value": "x@y.test"},
        "company_name": {"status": "not_in_cv"},
        "candidate_name": {"status": "found", "value": " Ana Pérez "},
    }

    assert candidate_name(extraction) == "Ana Pérez"


def test_there_is_no_candidate_name_when_none_was_found() -> None:
    assert candidate_name({"candidate_name": {"status": "not_in_cv"}}) is None
