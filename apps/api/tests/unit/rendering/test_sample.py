from pathlib import Path
from typing import Any

import pytest

from reports_core.docx_safety import open_safe
from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import AnalysisResult, analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"


@pytest.fixture(scope="module")
def analysis() -> tuple[bytes, AnalysisResult]:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return docx, analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes"))


def _leaves(node: Any) -> list[dict[str, Any]]:
    """Every field entry (an object with a status) under a value, at any depth."""
    if isinstance(node, list):
        return [leaf for item in node for leaf in _leaves(item)]
    if isinstance(node, dict):
        if "status" in node:
            return [node]
        return [leaf for child in node.values() for leaf in _leaves(child)]
    return []


def _schema_keys(schema: dict[str, Any]) -> set[str]:
    """Every property name in the schema, groups and fields, at any depth."""
    keys: set[str] = set()
    for key, prop in schema.get("properties", {}).items():
        keys.add(key)
        keys |= _schema_keys(prop.get("items", prop))
    return keys


def test_every_field_is_found_and_marked_as_a_sample(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    values = sample_values(analysis[1].extraction_schema)
    leaves = _leaves(values.cv)
    assert leaves
    assert all(leaf["status"] == "found" for leaf in leaves)
    texts = [leaf["value"] for leaf in leaves if "value" in leaf]
    assert all(text.startswith("SAMPLE ") for text in texts)


def test_every_schema_key_has_a_value(analysis: tuple[bytes, AnalysisResult]) -> None:
    schema = analysis[1].extraction_schema
    values = sample_values(schema)
    assert _schema_keys(schema) <= _schema_keys_of_values(values.cv)


def _schema_keys_of_values(node: Any) -> set[str]:
    if isinstance(node, list):
        return {key for item in node for key in _schema_keys_of_values(item)}
    if isinstance(node, dict):
        keys = set(node)
        if "status" not in node:
            for child in node.values():
                keys |= _schema_keys_of_values(child)
        return keys
    return set()


def _career(analysis: tuple[bytes, AnalysisResult]) -> list[dict[str, Any]]:
    career: list[dict[str, Any]] = sample_values(analysis[1].extraction_schema).cv["career"]
    return career


def _range(entry: dict[str, Any]) -> tuple[str, str]:
    """Start and end, with a far end for an ongoing range, so ranges compare as text."""
    return entry["start"], "9999" if entry["ongoing"] else entry["end"]


def test_every_group_has_two_items_and_so_does_a_group_inside_it(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    cv = sample_values(analysis[1].extraction_schema).cv
    assert len(cv["education"]) == 2
    assert [len(company["positions"]) for company in cv["career"]] == [2, 2]


def test_no_date_range_of_the_career_is_written_twice(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    ranges = [_range(company["career_company_date_range"]) for company in _career(analysis)]
    for company in _career(analysis):
        ranges += [_range(p["career_position_date_range"]) for p in company["positions"]]
    assert len(ranges) == 6
    assert len(set(ranges)) == 6


def test_the_positions_share_out_the_time_at_their_company(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    for company in _career(analysis):
        start, end = _range(company["career_company_date_range"])
        first, second = (_range(p["career_position_date_range"]) for p in company["positions"])
        assert first[0] == start and second[1] == end
        assert first[0] < first[1] < second[0] < second[1]


def test_only_the_newest_company_and_its_newest_position_are_ongoing(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    career = _career(analysis)
    assert [c["career_company_date_range"]["ongoing"] for c in career] == [False, True]
    positions = [p["career_position_date_range"]["ongoing"] for c in career for p in c["positions"]]
    assert positions == [False, False, False, True]


def test_a_date_outside_every_group_is_a_single_date(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    born = sample_values(analysis[1].extraction_schema).cv["birth_year"]
    assert born["start"] and born["end"] is None and born["ongoing"] is False


def test_the_last_item_of_each_group_is_ongoing(analysis: tuple[bytes, AnalysisResult]) -> None:
    cv = sample_values(analysis[1].extraction_schema).cv
    dates = [item["education_date"] for item in cv["education"]]
    assert [d["ongoing"] for d in dates] == [False, True]
    assert dates[0]["start"] < dates[0]["end"]


def test_the_other_sources_are_fake_values(analysis: tuple[bytes, AnalysisResult]) -> None:
    sources = sample_values(analysis[1].extraction_schema).sources
    assert sources["position.job_title"].startswith("SAMPLE")
    assert sources["position.consultant_email"].startswith("SAMPLE")
    assert sources["system.report_date"][:2] == "20"


def test_the_sample_values_render_a_full_report(analysis: tuple[bytes, AnalysisResult]) -> None:
    docx, result = analysis
    values = sample_values(result.extraction_schema)
    report = render(docx, result.template_map, values)
    text = open_safe(report).parts["word/document.xml"].decode()
    assert "SAMPLE candidate name" in text and "[" not in text.replace("[Consultant", "")
