"""How often the template analysis gives a valid map with the real model. Synthetic files only.

The developer runs it from the repo root with LLM_PROVIDER=gemini, LLM_MODE=live, GEMINI_MODEL
(and optionally GEMINI_REVIEW_MODEL) and the key in .env, picking templates with -k:

    npm run test:live -- -k "success_rate and (base or example-values)" -s

Each template is analysed RUNS times. It prints, per template, how many runs gave a valid map
and how many model calls each run used. Numbers only: no prompt, map or answer text. It fails
only if no run at all succeeds; the rate itself is for the developer to read.
"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.llm.limits import CallLimits
from reports_core.llm.types import LlmGateway, LlmResult
from reports_core.template.analyzer import TemplateAnalysisFailed, analyze_template

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
RUNS = 5
TEMPLATES = ["base", "new-field", "reordered", "example-values", "instructions", "unsupported"]


class CountingGateway:
    """Passes every call on and counts it."""

    def __init__(self, inner: LlmGateway) -> None:
        self._inner = inner
        self.calls = 0

    def structured(self, **kwargs: Any) -> LlmResult:
        self.calls += 1
        return self._inner.structured(**kwargs)


@pytest.mark.parametrize("name", TEMPLATES)
def test_success_rate(name: str) -> None:
    settings = LlmSettings.from_env()
    if settings.mode != "live":
        pytest.skip("Set LLM_MODE=live to measure the analysis success rate")
    limits = CallLimits.from_settings(settings)
    docx = (FIXTURES / "templates" / f"{name}.docx").read_bytes()

    valid = 0
    calls_per_run: list[int] = []
    for _ in range(RUNS):
        gateway = CountingGateway(make_gateway(settings))
        reviewer = gateway
        if settings.provider == "gemini" and settings.gemini_review_model:
            review_settings = dataclasses.replace(
                settings, gemini_model=settings.gemini_review_model
            )
            reviewer = CountingGateway(make_gateway(review_settings))
        try:
            analyze_template(docx, gateway, limits, reviewer=reviewer)
            valid += 1
        except TemplateAnalysisFailed:
            pass
        extra = reviewer.calls if reviewer is not gateway else 0
        calls_per_run.append(gateway.calls + extra)

    print(f"\n{name}: {valid}/{RUNS} valid, calls per run {calls_per_run}")
    assert valid > 0
