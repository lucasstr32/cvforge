"""Analyses the core synthetic templates from recorded answers (no network).

The cassettes come from tests/live/test_template_analysis_record.py. A missing cassette fails
the test instead of skipping it: a prompt or schema change without a re-recording must not pass.
"""

from pathlib import Path

import pytest

from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.strict_schema import check_strict
from reports_core.template.analyzer import AnalysisResult, analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"
CASSETTES = FIXTURES / "cassettes"
TEMPLATES = [
    "base",
    "new-field",
    "reordered",
    "example-values",
    "instructions",
    "split-runs",
    "unsupported",
]


def _analyse(name: str) -> AnalysisResult:
    docx = (FIXTURES / "templates" / f"{name}.docx").read_bytes()
    return analyze_template(docx, ReplayLlmClient(CASSETTES))  # raises on a missing cassette


def _root_cv_fields(result: AnalysisResult) -> int:
    """CV fields outside any group: the personal lines. Stable across runs, unlike the group
    fields, where the model sometimes adds a duplicate period field for the one-line layout."""
    fields = result.template_map.fields
    return sum(1 for field in fields if field.source == "cv" and field.scope is None)


@pytest.mark.parametrize("name", TEMPLATES)
def test_the_template_analyses_to_a_valid_map_and_a_strict_schema(name: str) -> None:
    result = _analyse(name)  # analyze_template only returns a map that passed validation
    assert result.template_map.fields
    assert check_strict(result.extraction_schema) == []


def test_a_new_label_adds_a_field() -> None:
    assert _root_cv_fields(_analyse("new-field")) == _root_cv_fields(_analyse("base")) + 1


def test_reordering_does_not_change_the_fields() -> None:
    assert _root_cv_fields(_analyse("reordered")) == _root_cv_fields(_analyse("base"))


def test_instructions_are_recognised() -> None:
    roles = {entry.role for entry in _analyse("instructions").template_map.blocks}
    assert "instruction" in roles


def test_unsupported_content_gives_warnings_not_failure() -> None:
    assert _analyse("unsupported").warnings


def test_the_cover_values_come_from_the_position_not_the_cv() -> None:
    sources = {field.source for field in _analyse("base").template_map.fields}
    assert {
        "position.job_title",
        "position.hiring_company",
        "position.consultant_email",
        "system.report_date",
    } <= sources


def test_the_career_has_nested_positions_and_a_single_child_variant() -> None:
    groups = {g.key: g for g in _analyse("base").template_map.groups}
    children = [g for g in groups.values() if g.parent is not None]
    assert len(children) == 1
    parent = groups[children[0].parent or ""]
    assert {v.rule for v in parent.variants} == {"default", "single_child"}
