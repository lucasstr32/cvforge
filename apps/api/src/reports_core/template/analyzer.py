"""Template analysis: outline -> model -> validated map -> extraction schema."""

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any

from reports_core.docx_safety import open_safe
from reports_core.llm.limits import DEFAULT_LIMITS, CallLimits
from reports_core.llm.strict_schema import to_strict
from reports_core.llm.token_budget import estimate_tokens
from reports_core.llm.types import InputPart, LlmGateway, TextPart
from reports_core.template.outline import Outline, build_outline, to_prompt_text
from reports_core.template.prompts import INSTRUCTIONS
from reports_core.template.schema import clean_text, derive_schema
from reports_core.template.template_map import TemplateMap
from reports_core.template.validate import (
    MapError,
    fit_sort_by,
    fit_spans,
    parse_map,
    validate_map,
)

# About 3,000 are used with no reasoning; reasoning tokens count too.
DEFAULT_MAX_OUTPUT_TOKENS = 3_800
# The first call stays this far under the request limit, so the retry's short error part fits.
RETRY_MARGIN = 300
_MAX_ERROR_BYTES = 2_400  # at most about 800 tokens, and never more than the room left
_SCHEMA_NAME = "template_map"
_MAX_WARNINGS = 10
_MAX_WARNING_CHARS = 200


class TemplateTooLarge(Exception):
    """The outline does not fit one call. Error code TEMPLATE_TOO_LARGE."""

    code = "TEMPLATE_TOO_LARGE"


class TemplateAnalysisFailed(Exception):
    """The map was still invalid after the retry."""

    def __init__(self, errors: list[MapError]) -> None:
        counts = Counter(
            f"{error.code}[{error.reason}]" if error.reason else error.code for error in errors
        )
        summary = ", ".join(f"{label} x{n}" for label, n in sorted(counts.items()))
        super().__init__(f"{len(errors)} validation errors: {summary}")
        self.errors = errors


@dataclass(frozen=True)
class AnalysisResult:
    template_map: TemplateMap
    extraction_schema: dict[str, Any]
    warnings: list[str]


def _error_part(errors: list[MapError], first_estimate: int, retry_limit: int) -> TextPart:
    """Codes, ids and messages, cut so the retry stays under the gateway budget."""
    room = min(_MAX_ERROR_BYTES, max(0, retry_limit - first_estimate - 20) * 3)
    lines = [f"{e.code} {e.block_id or '-'} {e.message}" for e in errors]
    text = "\n".join(lines).encode("utf-8")[:room].decode("utf-8", errors="ignore")
    return TextPart(f"<previous_errors>\n{text}\n</previous_errors>")


def classify(
    outline: Outline, gateway: LlmGateway, limits: CallLimits = DEFAULT_LIMITS
) -> TemplateMap:
    """Pipeline step 2 of 6, classify (model call), with step 3, validate, inside its loop.

    Input: the outline, sent as text, with the instructions and the strict TemplateMap schema.
    Output: a valid `TemplateMap`: each block's role and slots, the fields, the groups and the
    warnings. Asks the model once, and once more with the errors if the map does not validate.
    """
    schema = to_strict(TemplateMap.model_json_schema())
    outline_part = TextPart(f"<template_outline>\n{to_prompt_text(outline)}\n</template_outline>")
    inputs: list[InputPart] = [outline_part]
    max_output = limits.max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS
    estimate = estimate_tokens(INSTRUCTIONS, inputs, schema, max_output)
    if estimate > limits.request_tokens - RETRY_MARGIN:
        raise TemplateTooLarge()

    errors: list[MapError] = []
    for attempt in range(2):
        if attempt:
            inputs = [outline_part, _error_part(errors, estimate, limits.request_tokens)]
        result = gateway.structured(
            instructions=INSTRUCTIONS,
            inputs=inputs,
            schema=schema,
            schema_name=_SCHEMA_NAME,
            max_output_tokens=max_output,
            reasoning_effort="none",  # classifying needs no thinking, and thinking eats the budget
        )
        # Step 3, validate: parse the answer, repair the spans and sort fields, then check the
        # map against the outline. Any errors go back to the model on the second attempt.
        template_map, errors = parse_map(json.dumps(result.data))
        if template_map is not None:
            template_map = fit_sort_by(fit_spans(template_map, outline))
            errors = validate_map(template_map, outline)
            if not errors:
                if not template_map.fields:
                    # Nothing to fill, such as a plain letter. A second try would find nothing.
                    raise TemplateAnalysisFailed(
                        [MapError("no_fields", None, "The template has no field to fill.")]
                    )
                return template_map
    raise TemplateAnalysisFailed(errors)


def analyze_template(
    docx_bytes: bytes, gateway: LlmGateway, limits: CallLimits = DEFAULT_LIMITS
) -> AnalysisResult:
    """Pipeline steps 1 to 4, run once per template: outline -> classify -> validate -> schema.

    Input: the template's .docx bytes. Output: the template map (used by rendering), the
    extraction schema (used by extraction) and the warnings.
    """
    # Step 1, outline: the template as numbered blocks.
    outline = build_outline(open_safe(docx_bytes))
    # Steps 2 and 3, classify and validate: the model labels the blocks; code checks the labels.
    template_map = classify(outline, gateway, limits)
    # Model-written and shown to the Manager, so cleaned and capped like labels.
    warnings = [clean_text(w, _MAX_WARNING_CHARS) for w in template_map.warnings[:_MAX_WARNINGS]]
    template_map = template_map.model_copy(update={"warnings": warnings})
    return AnalysisResult(
        template_map=template_map,
        # Step 4, schema derivation: what to ask of a CV for this template.
        extraction_schema=derive_schema(template_map, outline),
        warnings=[*outline.warnings, *template_map.warnings],
    )
