from typing import Any

import pytest

from reports_core.rendering.values import RenderValues, resolve, slot_text
from reports_core.template.template_map import Field, FieldType, Source


def _field(key: str = "name", type_: FieldType = "text", source: Source = "cv") -> Field:
    return Field(
        key=key, label=key, source=source, type=type_, scope=None, when_missing="remove_line"
    )


def _values(sources: dict[str, str | None] | None = None) -> RenderValues:
    return RenderValues(cv={}, sources=sources or {})


def test_a_found_text_field_resolves_to_its_value() -> None:
    item = {"name": {"value": "Ana", "status": "found"}}
    assert resolve(_field(), item, _values()) == ("found", {"value": "Ana"})


def test_a_found_date_field_resolves_to_start_end_and_ongoing() -> None:
    item = {"when": {"start": "2019", "end": None, "ongoing": True, "status": "found"}}
    field = _field("when", "date_year")
    assert resolve(field, item, _values()) == (
        "found",
        {"start": "2019", "end": None, "ongoing": True},
    )


@pytest.mark.parametrize("status", ["not_in_cv", "not_applicable"])
def test_a_missing_status_is_kept(status: str) -> None:
    item = {"name": {"value": None, "status": status}}
    assert resolve(_field(), item, _values())[0] == status


@pytest.mark.parametrize(
    "item",
    [
        {},  # missing key
        {"name": None},
        {"name": "Ana"},  # not an object
        {"name": {"value": "Ana"}},  # no status
        {"name": {"value": "Ana", "status": "maybe"}},  # unknown status
        {"name": {"value": None, "status": "found"}},  # found but empty
        {"name": {"value": "   ", "status": "found"}},
        {"name": {"value": 5, "status": "found"}},  # not a string
    ],
)
def test_a_missing_or_empty_value_counts_as_not_in_cv(item: dict[str, Any]) -> None:
    assert resolve(_field(), item, _values())[0] == "not_in_cv"


def test_a_found_date_without_a_start_counts_as_not_in_cv() -> None:
    item = {"when": {"start": None, "end": "2020", "ongoing": False, "status": "found"}}
    assert resolve(_field("when", "date_year"), item, _values())[0] == "not_in_cv"


def test_a_position_source_comes_from_the_sources() -> None:
    field = _field("title", source="position.job_title")
    values = _values({"position.job_title": "Data Engineer"})
    assert resolve(field, {}, values) == ("found", {"value": "Data Engineer"})


def test_an_empty_position_source_counts_as_not_in_cv() -> None:
    field = _field("title", source="position.job_title")
    assert resolve(field, {}, _values({"position.job_title": ""}))[0] == "not_in_cv"
    assert resolve(field, {}, _values())[0] == "not_in_cv"


def test_the_report_date_is_used_as_a_date_start() -> None:
    field = _field("date", "date_year_month", "system.report_date")
    values = _values({"system.report_date": "2026-11-14"})
    assert resolve(field, {}, values) == (
        "found",
        {"start": "2026-11-14", "end": None, "ongoing": False},
    )


def test_slot_text_formats_text_and_dates() -> None:
    assert slot_text(_field(), {"value": "Ana\nMaria"}, "[Name]") == "Ana, Maria"
    when = _field("when", "date_year_month")
    entry = {"start": "2019-03", "end": "2023-05", "ongoing": False}
    # A mask in the template sets the format. Without one, the field type does.
    assert slot_text(when, entry, "XXXX-XX - XXXX-XX") == "2019-03 - 2023-05"
    assert slot_text(when, entry, "") == "2019-03–2023-05"
    assert slot_text(_field("when", "date_year"), entry, "") == "2019–2023"
