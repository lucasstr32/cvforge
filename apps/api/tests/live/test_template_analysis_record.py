"""Records the model's answers for the core synthetic templates.

The developer runs it from the repo root, setting the mode for this one command only:

    LLM_MODE=record npm run test:live

Never put LLM_MODE=record in the env file: every other run would then record too. The gateway
refuses record without an explicit cassette folder, and this test passes its own.

Each answer is saved as a cassette in fixtures/synthetic/cassettes, and the replay tests in
tests/unit/template/test_analysis_replay.py read them back. Only synthetic templates are sent.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.template.analyzer import analyze_template

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
# split-runs is not recorded: run normalisation gives it the same outline as base, so it asks
# the same question, shares base's cassette, and recording it again would overwrite base's answer.
# The replay tests still analyse it, from base's cassette.
TEMPLATES = [
    "base",
    "new-field",
    "reordered",
    "example-values",
    "instructions",
    "unsupported",
]


@pytest.mark.parametrize("name", TEMPLATES)
def test_record_analysis(name: str) -> None:
    # The repo-level folder, whatever directory pytest runs from.
    settings = replace(LlmSettings.from_env(), cassette_dir=FIXTURES / "cassettes")
    if settings.mode != "record":
        pytest.fail("Run LLM_MODE=record npm run test:live to record the analysis cassettes")

    docx = (FIXTURES / "templates" / f"{name}.docx").read_bytes()
    result = analyze_template(docx, make_gateway(settings))  # raises if the map stays invalid

    assert result.template_map.fields
