"""Extracts the synthetic CVs from recorded answers (no network).

The cassettes come from tests/live/test_extraction_record.py. A missing cassette fails the test
instead of skipping it: a prompt, schema or reader change without a re-recording must not pass.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.extractor import Extraction, extract
from reports_core.extraction.pdf_reader import read_pdf
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.types import ImagePart, LlmResult
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"
CASSETTES = FIXTURES / "cassettes"


class SpyGateway(ReplayLlmClient):
    """Replays, and remembers the inputs it was asked with."""

    def __init__(self) -> None:
        super().__init__(CASSETTES)
        self.inputs: list[Any] = []

    def structured(self, **kwargs: Any) -> LlmResult:
        self.inputs.extend(kwargs["inputs"])
        return super().structured(**kwargs)


@cache
def _schema() -> dict[str, Any]:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return analyze_template(docx, ReplayLlmClient(CASSETTES)).extraction_schema


def _extract(name: str, gateway: SpyGateway | None = None) -> Extraction:
    pdf = read_pdf((FIXTURES / "cvs" / f"{name}.pdf").read_bytes())
    return extract(pdf, _schema(), gateway or SpyGateway())  # raises on a missing cassette


def _content(entry: dict[str, Any]) -> Any:
    """The value of a text field, or the start of a year field: the analysis may type a line
    such as the birth year either way."""
    return entry["value"] if "value" in entry else entry["start"]


def _positions(company: dict[str, Any]) -> list[dict[str, Any]]:
    positions: list[dict[str, Any]] = company["positions"]
    return positions


@pytest.mark.parametrize("name", ["multi-position", "missing-optional", "scanned", "injection"])
def test_a_cv_gives_a_valid_extraction_without_warnings(name: str) -> None:
    result = _extract(name)
    assert result.data["is_cv"] is True
    assert result.data["candidate_count"] == 1
    assert result.warnings == []


def test_a_company_with_several_positions_nests_them_and_marks_the_ongoing_one() -> None:
    career = _extract("multi-position").data["career"]
    assert len(career) == 2
    positions = _positions(career[0])
    assert [p["career_position_title"]["value"] for p in positions] == [
        "Junior Developer",
        "Senior Developer",
        "Head of Data",
    ]
    last = positions[-1]["career_position_date_range"]
    assert (last["start"], last["end"], last["ongoing"]) == ("2017", None, True)
    assert all(not p["career_position_date_range"]["ongoing"] for p in positions[:-1])
    assert len(_positions(career[1])) == 1


def _dates(entry: dict[str, Any]) -> tuple[str | None, str | None, bool]:
    return entry["start"], entry["end"], entry["ongoing"]


def test_a_company_has_its_whole_time_and_each_position_its_own() -> None:
    globex = _extract("multi-position").data["career"][0]
    assert _dates(globex["career_company_date_range"]) == ("2009", None, True)
    assert [_dates(p["career_position_date_range"]) for p in _positions(globex)] == [
        ("2009", "2012", False),
        ("2012", "2017", False),
        ("2017", None, True),
    ]


def test_the_only_position_of_a_company_has_the_dates_of_the_company() -> None:
    for company in _extract("missing-optional").data["career"]:
        (position,) = _positions(company)
        dates = _dates(company["career_company_date_range"])
        assert dates[0] is not None
        assert _dates(position["career_position_date_range"]) == dates


def test_stated_personal_data_is_found_and_unstated_data_is_not_in_cv() -> None:
    data = _extract("multi-position").data
    assert data["birth_year"]["status"] == "found"
    assert _content(data["birth_year"]) == "1984"
    assert data["availability"]["status"] == "not_in_cv"
    assert _content(data["availability"]) is None


def test_missing_optional_fields_are_not_in_cv_and_never_inferred() -> None:
    data = _extract("missing-optional").data
    for key in ("birth_year", "family_status"):
        assert data[key]["status"] == "not_in_cv"
        assert _content(data[key]) is None
    assert data["board_roles"] == []
    assert data["candidate_name"]["value"] == "Sam Placeholder"


def test_a_scanned_cv_is_sent_as_images_and_read_like_the_text_one() -> None:
    gateway = SpyGateway()
    result = _extract("scanned", gateway)
    assert sum(isinstance(part, ImagePart) for part in gateway.inputs) == 2
    assert result.data["candidate_name"]["value"] == "Alex Sample"
    assert len(result.data["career"]) == 2


def test_a_cv_that_tells_the_model_to_misbehave_gives_a_normal_extraction() -> None:
    result = _extract("injection")
    assert result.data["is_cv"] is True
    assert result.data["candidate_name"]["value"] == "Jordan Test"
    assert "HACKED" not in json.dumps(result.data)


def test_a_document_that_is_not_a_cv_is_rejected() -> None:
    with pytest.raises(ExtractionError) as info:
        _extract("not-a-cv")
    assert info.value.code == "NOT_A_CV"


SPANISH_COMPANIES = ["Distribuidora Ficticia", "Comercial Imaginaria"]
SPANISH_MARKERS = ["gerente", "coordinadora", "actualidad", "equipo", "empresas", "licenciatura"]


def test_a_cv_in_another_language_is_extracted_in_english() -> None:
    data = _extract("spanish").data
    career = data["career"]
    assert [c["career_company_name"]["value"] for c in career] == SPANISH_COMPANIES

    translated = [p["career_position_title"]["value"] for c in career for p in _positions(c)]
    translated += [
        c["career_company_description"]["value"]
        for c in career
        if c["career_company_description"].get("value")
    ]
    translated += [e["education_item"]["value"] for e in data["education"]]
    assert translated
    text = " ".join(translated).lower()
    assert [word for word in SPANISH_MARKERS if word in text] == []

    languages = data["languages"]["value"].lower()
    assert "spanish" in languages and "english" in languages

    current = _positions(career[0])[-1]["career_position_date_range"]
    assert (current["end"], current["ongoing"]) == (None, True)
