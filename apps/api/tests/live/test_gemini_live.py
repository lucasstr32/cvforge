"""Live checks for the Gemini provider, with synthetic files only. The developer runs them from
the repo root with LLM_PROVIDER=gemini, LLM_MODE=live, GEMINI_MODEL and the key in .env:

    npm run test:live -- -k gemini -s

They prove that Gemini accepts the real strict schemas (`$defs`, closed objects), and they print
how Gemini's own input count compares with the prompt tokens it bills, so the token budget is
known not to under-count. Numbers only are printed: no prompt or answer text. Two model calls
and one token count in all.
"""

import json
from pathlib import Path

import pytest

from reports_core.docx_safety import open_safe
from reports_core.extraction.extractor import extract
from reports_core.extraction.pdf_reader import read_pdf
from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import ResilientGateway, make_gateway
from reports_core.llm.gemini_client import GeminiLlmClient
from reports_core.llm.limits import CallLimits
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.retry import RetryPolicy
from reports_core.llm.strict_schema import to_strict
from reports_core.llm.token_budget import TokenBudget, text_tokens
from reports_core.llm.types import InputPart, TextPart
from reports_core.template.analyzer import analyze_template
from reports_core.template.outline import build_outline, to_prompt_text
from reports_core.template.prompts import INSTRUCTIONS
from reports_core.template.template_map import TemplateMap
from reports_core.template.validate import parse_map

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"


def gemini_settings() -> LlmSettings:
    settings = LlmSettings.from_env()
    if settings.provider != "gemini" or settings.mode != "live":
        pytest.skip("Set LLM_PROVIDER=gemini and LLM_MODE=live to run the Gemini checks")
    return settings


def test_extraction_with_the_wire_schema() -> None:
    settings = gemini_settings()
    # The analysis is replayed from its cassette: only the extraction reaches Gemini. Whether
    # Gemini's own template maps validate is measured separately, with the analysis retries.
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    schema = analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes")).extraction_schema

    pdf = read_pdf((FIXTURES / "cvs" / "multi-position.pdf").read_bytes())
    gateway = make_gateway(settings)
    extraction = extract(pdf, schema, gateway, CallLimits.from_settings(settings))
    assert extraction.data["is_cv"] is True  # the `$ref` wire schema was accepted


def test_input_count_does_not_undercount_the_prompt() -> None:
    settings = gemini_settings()
    assert settings.gemini_model is not None
    client = GeminiLlmClient(model=settings.gemini_model)

    schema = to_strict(TemplateMap.model_json_schema())
    outline = build_outline(open_safe((FIXTURES / "templates" / "base.docx").read_bytes()))
    inputs: list[InputPart] = [
        TextPart(f"<template_outline>\n{to_prompt_text(outline)}\n</template_outline>")
    ]

    counted = client.count_input_tokens(INSTRUCTIONS, inputs)
    # Through the gateway's retries: this runs right after the other test and can meet a 429.
    gateway = ResilientGateway(client, TokenBudget(settings.tpm_budget), RetryPolicy())
    result = gateway.structured(
        instructions=INSTRUCTIONS,
        inputs=inputs,
        schema=schema,
        schema_name="template_map",
        max_output_tokens=8_000,
        reasoning_effort="none",
    )
    # The same schema estimate the gateway adds (see estimate_tokens).
    schema_estimate = text_tokens(json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    billed = result.usage.input_tokens
    print(
        f"\ncounted_input={counted} schema_estimate={schema_estimate} "
        f"billed_prompt={billed} difference={billed - counted}"
    )
    # The budget reserves the count plus the schema estimate: that must cover what is billed.
    assert counted + schema_estimate >= billed
    # The strict TemplateMap schema (`$defs`, closed objects) was accepted: the answer has its
    # shape. Whether the map then validates against the outline is not checked here.
    template_map, _ = parse_map(json.dumps(result.data))
    assert template_map is not None
