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


def test_groups_have_two_items_and_children_two_then_one(
    analysis: tuple[bytes, AnalysisResult],
) -> None:
    cv = sample_values(analysis[1].extraction_schema).cv
    assert len(cv["education"]) == 2
    career = cv["career"]
    assert len(career) == 2
    assert [len(company["positions"]) for company in career] == [2, 1]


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
