"""Analyses the real reference templates. The developer runs it, never CI:

    cd apps/api && uv run --env-file ../../.env pytest -m reference -k analysis

It needs LLM_MODE=live (never record: real templates must not reach a cassette) and
CVFORGE_REFERENCE_DIR, with the templates in its `templates` folder. The output holds token
estimates and pass/fail only: no template text, labels, keys or warnings are printed.
"""

import os
from pathlib import Path
from typing import Any

import pytest

from reports_core.docx_safety import open_safe
from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.llm.strict_schema import check_strict, to_strict
from reports_core.llm.token_budget import estimate_tokens
from reports_core.llm.types import InputPart, LlmGateway, LlmResult, ReasoningEffort, TextPart
from reports_core.template.analyzer import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    TemplateAnalysisFailed,
    analyze_template,
)
from reports_core.template.outline import build_outline, to_prompt_text
from reports_core.template.prompts import INSTRUCTIONS
from reports_core.template.template_map import TemplateMap

pytestmark = pytest.mark.reference

_DIR = os.environ.get("CVFORGE_REFERENCE_DIR")
# Sorted by file name: template0 is the current template, template1 the previous one.
CURRENT = 0
TEMPLATES = sorted((Path(_DIR) / "templates").glob("*.docx")) if _DIR else []


class UsageSpy:
    """Passes calls on and prints the token counts (numbers only) of each answer."""

    def __init__(self, inner: LlmGateway) -> None:
        self._inner = inner

    def structured(
        self,
        *,
        instructions: str,
        inputs: list[InputPart],
        schema: dict[str, Any],
        schema_name: str,
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> LlmResult:
        result = self._inner.structured(
            instructions=instructions,
            inputs=inputs,
            schema=schema,
            schema_name=schema_name,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
        )
        print(f"output tokens: {result.usage.output_tokens} of {max_output_tokens}")
        return result


@pytest.mark.skipif(not TEMPLATES, reason="CVFORGE_REFERENCE_DIR/templates has no .docx files")
@pytest.mark.parametrize("path", TEMPLATES, ids=[f"template{i}" for i in range(len(TEMPLATES))])
def test_reference_template_analyses_to_the_expected_structure(path: Path) -> None:
    index = TEMPLATES.index(path)
    settings = LlmSettings.from_env()
    if settings.mode != "live":
        pytest.fail("Set LLM_MODE=live: record would save real templates into cassettes")

    docx = path.read_bytes()
    outline = build_outline(open_safe(docx))
    part = TextPart(f"<template_outline>\n{to_prompt_text(outline)}\n</template_outline>")
    schema = to_strict(TemplateMap.model_json_schema())
    estimate = estimate_tokens(INSTRUCTIONS, [part], schema, DEFAULT_MAX_OUTPUT_TOKENS)
    print(f"\nestimated tokens for one call: {estimate}")

    try:
        result = analyze_template(docx, UsageSpy(make_gateway(settings)))
    except TemplateAnalysisFailed as exc:
        # Codes, reasons and block ids only: never the template text or the model's keys.
        for error in exc.errors:
            print(f"map error: {error.code} [{error.reason}] block={error.block_id}")
        raise

    m = result.template_map
    source_of = {f.key: f.source for f in m.fields}
    # One field can have several slots (the client appears twice), so count slots, not fields.
    sources = [source_of[slot.field] for entry in m.blocks for slot in entry.slots]
    # A slot may cover a placeholder that appears twice in one run, so count occurrences too.
    runs = {b.id: b.runs for b in outline.blocks}
    client_places = sum(
        runs[entry.id][slot.run].text.count(slot.placeholder) if slot.placeholder else 1
        for entry in m.blocks
        for slot in entry.slots
        if source_of[slot.field] == "position.hiring_company"
    )
    nested = sum(1 for g in m.groups if g.parent is not None)
    single_child = sum(1 for g in m.groups for v in g.variants if v.rule == "single_child")
    prompts = sum(1 for b in m.blocks if b.role == "consultant_prompt")
    instructions = sum(1 for b in m.blocks if b.role == "instruction")
    problems = check_strict(result.extraction_schema)
    roles = {r: sum(1 for b in m.blocks if b.role == r) for r in sorted({b.role for b in m.blocks})}
    print(f"roles: {roles}")  # counts only
    print(f"groups: {len(m.groups)}, nested: {nested}, single_child variants: {single_child}")
    print(f"slots by source: { {s: sources.count(s) for s in sorted(set(sources))} }")

    assert problems == []

    # Common to both templates.
    assert sources.count("position.job_title") >= 1
    assert sources.count("position.hiring_company") >= 1
    assert sources.count("system.report_date") >= 1
    assert nested >= 1  # positions nested in the career group

    if index == CURRENT:
        assert client_places >= 2  # the client appears twice
        assert sources.count("position.consultant_email") >= 1
        assert single_child >= 1  # the "Company. Position" layout
        assert prompts >= 1  # the comments block
    else:
        assert instructions >= 1  # the grey hints are instructions
