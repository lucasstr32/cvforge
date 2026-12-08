"""Every core synthetic template renders from its recorded analysis and passes the fidelity checks.

Sample values fill every group, so no section is removed and every static block must stay.
"""

import io
from pathlib import Path

import checks
import pytest
from docx import Document

from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
TEMPLATES = [
    "base",
    "new-field",
    "reordered",
    "example-values",
    "instructions",
    "split-runs",
    "unsupported",
]


@pytest.mark.parametrize("name", TEMPLATES)
def test_the_sample_report_keeps_everything_outside_the_filled_fields(name: str) -> None:
    template = (FIXTURES / "templates" / f"{name}.docx").read_bytes()
    result = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes"))
    report = render(template, result.template_map, sample_values(result.extraction_schema))
    checks.check_all(template, result.template_map, report)
    Document(io.BytesIO(report))  # opens with python-docx
