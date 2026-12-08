"""The validator accepts good answers, normalises harmless slips and rejects bad dates."""

import copy
from pathlib import Path
from typing import Any

import pytest
from sample_schema import stored_schema

from reports_core.extraction.models import InvalidExtraction, validate_extraction
from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"

SECRET = "SECRET-CV-TEXT"


def _text(value: str | None, status: str = "found") -> dict[str, Any]:
    return {"value": value, "status": status}


def _date(start: str | None, end: str | None, ongoing: bool = False) -> dict[str, Any]:
    return {"start": start, "end": end, "ongoing": ongoing, "status": "found"}


def _answer() -> dict[str, Any]:
    position = {"position_title": _text("Head of Data"), "period": _date("2017-03", None, True)}
    company = {"company": _text("Globex"), "positions": [position]}
    return {"is_cv": True, "candidate_count": 1, "name": _text("Alex"), "career": [company]}


def _period(answer: dict[str, Any]) -> dict[str, Any]:
    period: dict[str, Any] = answer["career"][0]["positions"][0]["period"]
    return period


def _errors(answer: object) -> list[str]:
    with pytest.raises(InvalidExtraction) as info:
        validate_extraction(stored_schema(), answer)
    return info.value.errors


def test_a_good_answer_is_returned_unchanged() -> None:
    answer = _answer()
    assert validate_extraction(stored_schema(), copy.deepcopy(answer)) == answer


def test_a_value_is_cleared_when_the_status_is_not_found() -> None:
    answer = _answer()
    answer["name"] = _text("Alex", "not_in_cv")
    assert validate_extraction(stored_schema(), answer)["name"] == _text(None, "not_in_cv")


def test_end_is_cleared_when_ongoing() -> None:
    answer = _answer()
    _period(answer).update(end="2020-01", ongoing=True)
    assert _period(validate_extraction(stored_schema(), answer))["end"] is None


def test_dates_are_cleared_when_the_status_is_not_found_even_if_malformed() -> None:
    answer = _answer()
    _period(answer).update(start="last spring", end="never", status="not_in_cv", ongoing=False)
    cleared = _period(validate_extraction(stored_schema(), answer))
    assert (cleared["start"], cleared["end"]) == (None, None)


@pytest.mark.parametrize("bad", ["May 2019", "2019-13", "2019-1", "19", "2019/05", ""])
def test_a_bad_date_is_rejected_with_its_location_and_without_the_value(bad: str) -> None:
    answer = _answer()
    _period(answer).update(start=bad)
    errors = _errors(answer)
    assert len(errors) == 1
    assert errors[0].startswith("career[0].positions[0].period.start: ")
    assert bad not in errors[0] or bad == ""  # an empty string is in every message


def test_the_error_never_holds_the_input_value() -> None:
    answer = _answer()
    _period(answer).update(start=SECRET)
    answer["candidate_count"] = SECRET
    assert SECRET not in "\n".join(_errors(answer))


def test_an_end_before_the_start_is_rejected() -> None:
    answer = _answer()
    _period(answer).update(start="2020-06", end="2019-01", ongoing=False)
    errors = _errors(answer)
    assert errors == ["career[0].positions[0].period: end is before start"]


def test_a_year_only_end_in_the_same_year_is_not_before_the_start() -> None:
    answer = _answer()
    _period(answer).update(start="2019-05", end="2019", ongoing=False)
    assert validate_extraction(stored_schema(), answer)


def test_a_missing_field_is_rejected_with_its_location() -> None:
    answer = _answer()
    del answer["name"]
    assert _errors(answer) == ["name: field required"]


def test_an_unknown_status_is_rejected() -> None:
    answer = _answer()
    answer["name"]["status"] = "maybe"
    assert len(_errors(answer)) == 1


def test_something_that_is_not_an_object_is_rejected() -> None:
    assert _errors(["not", "an", "object"])


def test_the_base_schema_accepts_an_answer_of_its_own_shape() -> None:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    stored = analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes")).extraction_schema
    answer = sample_values(stored).cv
    assert validate_extraction(stored, copy.deepcopy(answer)) == answer
