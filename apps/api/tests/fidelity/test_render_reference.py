"""Renders sample values into the real reference templates and checks fidelity.

The developer runs it, never CI:

    cd apps/api && uv run --env-file ../../.env pytest -m reference -k render

It needs LLM_MODE=live (never record) and CVFORGE_REFERENCE_DIR with the templates in its
`templates` folder. The output is pass/fail with block ids and XPaths only. Each report is
saved to `out/` inside CVFORGE_REFERENCE_DIR (outside the repo) to open in Word.
"""

import os
from pathlib import Path

import checks
import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import analyze_template

pytestmark = pytest.mark.reference

_DIR = os.environ.get("CVFORGE_REFERENCE_DIR")
TEMPLATES = sorted((Path(_DIR) / "templates").glob("*.docx")) if _DIR else []


@pytest.mark.skipif(not TEMPLATES, reason="CVFORGE_REFERENCE_DIR/templates has no .docx files")
@pytest.mark.parametrize("path", TEMPLATES, ids=[f"template{i}" for i in range(len(TEMPLATES))])
def test_sample_values_render_into_the_reference_template(path: Path) -> None:
    settings = LlmSettings.from_env()
    if settings.mode != "live":
        pytest.fail("Set LLM_MODE=live: record would save real templates into cassettes")
    template = path.read_bytes()
    result = analyze_template(template, make_gateway(settings))
    # Sample values fill every group, so no section is removed and every static block must stay.
    report = render(template, result.template_map, sample_values(result.extraction_schema))
    # Kept for opening in Word, next to the templates and outside the repo. The values are fake.
    out = Path(_DIR or "") / "out"
    out.mkdir(exist_ok=True)
    (out / f"template{TEMPLATES.index(path)}-sample.docx").write_bytes(report)
    checks.check_all(template, result.template_map, report)
