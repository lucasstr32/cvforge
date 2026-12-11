"""Example text and example rows of a template never reach a report.

Both cases start from a recorded analysis of a synthetic template, so no model is called.
"""

import copy
import io
from pathlib import Path

from docx import Document

from reports_core.docx_safety import open_safe
from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import analyze_template
from reports_core.template.outline import build_outline
from reports_core.template.schema import derive_schema
from reports_core.template.template_map import TemplateMap
from reports_core.template.validate import fit_repeated_rows, validate_map

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"


def _template(name: str) -> bytes:
    return (FIXTURES / "templates" / f"{name}.docx").read_bytes()


def _lines(docx: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(docx)).paragraphs]


def test_an_example_company_in_bold_after_the_dates_is_replaced() -> None:
    template = _template("example-values")
    assert any("Fabricorp" in line for line in _lines(template))
    result = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes"))

    report = render(template, result.template_map, sample_values(result.extraction_schema))

    assert not any("Fabricorp" in line for line in _lines(report))


def test_an_education_row_shown_twice_in_the_template_is_filled_once_per_entry() -> None:
    template = _template("base")
    outline = build_outline(open_safe(template))
    recorded = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes")).template_map
    # The mistake a model makes: both example rows are taken as the item.
    data = copy.deepcopy(recorded.model_dump())
    group = next(g for g in data["groups"] if g["key"] == "education")
    first = next(i for i, b in enumerate(data["blocks"]) if b["id"] == group["first"])
    row, extra = data["blocks"][first], data["blocks"][first + 1]
    assert extra["role"] == "sample"
    extra.update(role="line", slots=copy.deepcopy(row["slots"]))
    group["last"] = group["variants"][0]["last"] = extra["id"]
    mistaken = TemplateMap.model_validate(data)

    def education(template_map: TemplateMap) -> list[str]:
        values = sample_values(derive_schema(template_map, outline))
        return [x for x in _lines(render(template, template_map, values)) if "education item" in x]

    assert len(education(mistaken)) == 4  # two entries, each drawn twice
    fitted = fit_repeated_rows(mistaken, outline)
    assert validate_map(fitted, outline) == []
    assert education(fitted) == education(recorded)
    assert len(education(fitted)) == 2
