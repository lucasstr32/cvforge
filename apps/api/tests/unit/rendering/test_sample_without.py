from pathlib import Path
from typing import Any

import pytest

from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.sample import sample_values, sample_values_without
from reports_core.template.analyzer import AnalysisResult, analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"


@pytest.fixture(scope="module")
def analysis() -> AnalysisResult:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes"))


def _objects(node: Any) -> list[dict[str, Any]]:
    """Every object under a value, at any depth, the value itself included."""
    if isinstance(node, list):
        return [o for child in node for o in _objects(child)]
    if isinstance(node, dict):
        return [node] + [o for child in node.values() for o in _objects(child)]
    return []


def test_a_cv_field_is_left_out_of_every_object_that_has_it(analysis: AnalysisResult) -> None:
    full = sample_values(analysis.extraction_schema)
    assert sum("career_position_title" in o for o in _objects(full.cv)) > 1

    values = sample_values_without(
        analysis.extraction_schema, analysis.template_map, "career_position_title"
    )

    assert not any("career_position_title" in o for o in _objects(values.cv))
    assert values.cv["residence"] == full.cv["residence"]
    assert values.sources == full.sources


def test_a_section_becomes_an_empty_list_and_the_rest_stays(analysis: AnalysisResult) -> None:
    full = sample_values(analysis.extraction_schema)
    assert full.cv["publications"]

    values = sample_values_without(analysis.extraction_schema, analysis.template_map, "positions")
    plain = sample_values_without(analysis.extraction_schema, analysis.template_map, "publications")

    assert plain.cv["publications"] == []
    assert plain.cv["education"] == full.cv["education"]
    careers = values.cv["career"]
    assert len(careers) == len(full.cv["career"])
    assert all(item["positions"] == [] for item in careers)


def test_a_position_or_system_source_becomes_none(analysis: AnalysisResult) -> None:
    full = sample_values(analysis.extraction_schema)

    values = sample_values_without(analysis.extraction_schema, analysis.template_map, "job_title")

    assert values.sources["position.job_title"] is None
    assert {k: v for k, v in values.sources.items() if k != "position.job_title"} == {
        k: v for k, v in full.sources.items() if k != "position.job_title"
    }
    assert values.cv == full.cv


def test_the_inputs_are_not_changed_and_an_unknown_key_is_refused(
    analysis: AnalysisResult,
) -> None:
    before = analysis.template_map.model_dump()
    sample_values_without(analysis.extraction_schema, analysis.template_map, "residence")
    assert analysis.template_map.model_dump() == before

    with pytest.raises(ValueError):
        sample_values_without(analysis.extraction_schema, analysis.template_map, "nope")
