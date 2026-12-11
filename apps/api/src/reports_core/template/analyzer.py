"""Template analysis: outline -> model -> validated map -> extraction schema."""

import json
import logging
from collections import Counter
from dataclasses import dataclass
from typing import Any

from reports_core.docx_safety import open_safe
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import DEFAULT_LIMITS, CallLimits
from reports_core.llm.strict_schema import to_strict
from reports_core.llm.token_budget import estimate_tokens
from reports_core.llm.types import InputPart, LlmGateway, TextPart
from reports_core.template.outline import Outline, build_outline, to_prompt_text
from reports_core.template.prompts import (
    INSTRUCTIONS,
    REPAIR_INSTRUCTIONS,
    REVIEW_INSTRUCTIONS,
)
from reports_core.template.schema import clean_text, derive_schema
from reports_core.template.template_map import TemplateMap
from reports_core.template.validate import (
    MapError,
    fit_after_tab_slots,
    fit_repeated_rows,
    fit_sort_by,
    fit_spans,
    parse_map,
    validate_map,
)

logger = logging.getLogger(__name__)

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
    """No valid map came out of the allowed calls."""

    def __init__(self, errors: list[MapError]) -> None:
        super().__init__(f"{len(errors)} validation errors: {_summary(errors)}")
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


@dataclass(frozen=True)
class AnalysisBudget:
    """How hard the analysis tries: rounds of one fresh call and some repairs, in at most
    `max_calls` calls in all (the reviewer's calls included)."""

    rounds: int = 3
    repairs_per_round: int = 2
    max_calls: int = 10


DEFAULT_BUDGET = AnalysisBudget()


@dataclass(frozen=True)
class _Answer:
    """What one call gave back. `template_map` is None when no map could be read."""

    template_map: TemplateMap | None
    errors: list[MapError]


def _summary(errors: list[MapError]) -> str:
    """Error codes with counts. Codes and fixed reason tags only, never template text."""
    counts = Counter(
        f"{error.code}[{error.reason}]" if error.reason else error.code for error in errors
    )
    return ", ".join(f"{label} x{n}" for label, n in sorted(counts.items()))


class _Calls:
    """The calls of one analysis: the shared request settings, the count and the logging."""

    def __init__(self, outline: Outline, limits: CallLimits, budget: AnalysisBudget) -> None:
        self.outline = outline
        self.limits = limits
        self.max_calls = budget.max_calls
        self.made = 0
        self.schema = to_strict(TemplateMap.model_json_schema())
        self.max_output = limits.max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS
        self.outline_part = TextPart(
            f"<template_outline>\n{to_prompt_text(outline)}\n</template_outline>"
        )

    @property
    def left(self) -> int:
        return self.max_calls - self.made

    def estimate(self, instructions: str, inputs: list[InputPart]) -> int:
        return estimate_tokens(instructions, inputs, self.schema, self.max_output)

    def repair_request(
        self,
        map_instructions: str,
        plain_instructions: str,
        previous: TemplateMap,
        errors: list[MapError],
    ) -> tuple[str, list[InputPart]]:
        """The instructions and parts of a repair: the outline, the last map and its errors.

        When the map does not fit the request limit it is left out, and the plain instructions
        (which do not mention a previous map) go with the outline and the errors alone.
        """
        first_estimate = self.estimate(plain_instructions, [self.outline_part])
        error_part = _error_part(errors, first_estimate, self.limits.request_tokens)
        compact = json.dumps(previous.model_dump(mode="json"), separators=(",", ":"))
        map_part = TextPart(f"<previous_map>\n{compact}\n</previous_map>")
        with_map: list[InputPart] = [self.outline_part, map_part, error_part]
        if self.estimate(map_instructions, with_map) <= self.limits.request_tokens:
            return map_instructions, with_map
        return plain_instructions, [self.outline_part, error_part]

    def ask(
        self,
        gateway: LlmGateway,
        instructions: str,
        inputs: list[InputPart],
        kind: str,
        round_no: int,
    ) -> _Answer:
        """One call, then step 3, validate: parse the answer, repair what code can decide
        (the `fit_` functions), and check the map against the outline.

        An answer with no readable map (the gateway's INVALID_OUTPUT, or a parse failure) comes
        back with template_map None. Other gateway errors propagate.
        """
        self.made += 1
        extra: dict[str, Any] = {
            "event": "template_analysis_attempt",
            "kind": kind,
            "round": round_no,
            "call": self.made,
        }
        try:
            result = gateway.structured(
                instructions=instructions,
                inputs=inputs,
                schema=self.schema,
                schema_name=_SCHEMA_NAME,
                max_output_tokens=self.max_output,
                reasoning_effort="none",  # classifying needs no thinking, and thinking eats it
            )
        except LlmError as error:
            if error.code != "INVALID_OUTPUT":
                raise
            # The detail holds the finish reason and token numbers only.
            logger.info(
                "template analysis attempt",
                extra={**extra, "outcome": "invalid_output", "errors": "", "detail": error.detail},
            )
            return _Answer(None, [MapError("invalid_output", None, "The answer was not a map.")])
        template_map, errors = parse_map(json.dumps(result.data))
        if template_map is None:
            outcome = "invalid_output"
        else:
            template_map = fit_sort_by(fit_spans(template_map, self.outline))
            template_map = fit_after_tab_slots(template_map, self.outline)
            template_map = fit_repeated_rows(template_map, self.outline)
            errors = validate_map(template_map, self.outline)
            outcome = "invalid" if errors else "valid"
        logger.info(
            "template analysis attempt",
            extra={**extra, "outcome": outcome, "errors": _summary(errors)},
        )
        return _Answer(template_map, errors)

    def log_fallback(self, kind: str, round_no: int, error: LlmError) -> None:
        logger.info(
            "template analysis attempt",
            extra={
                "event": "template_analysis_attempt",
                "kind": kind,
                "round": round_no,
                "call": self.made,
                "outcome": "fallback",
                "errors": error.code,
                "detail": error.detail,
            },
        )


def _review(
    calls: _Calls, reviewer: LlmGateway, candidate: TemplateMap, round_no: int
) -> TemplateMap:
    """One review of a valid map, and one repair of the review if it is invalid.

    Never loses the candidate: if the review fails in any way, the candidate is returned. That
    includes a gateway error such as AI_BUSY: the map is already valid, so a busy reviewer must
    not turn a good analysis into a failed one.
    """
    if calls.left < 1:
        return candidate
    candidate_part = TextPart(
        "<candidate_map>\n"
        + json.dumps(candidate.model_dump(mode="json"), separators=(",", ":"))
        + "\n</candidate_map>"
    )
    inputs: list[InputPart] = [calls.outline_part, candidate_part]
    if calls.estimate(REVIEW_INSTRUCTIONS, inputs) > calls.limits.request_tokens:
        return candidate  # the map does not fit next to the outline: no call is made
    kind = "review"
    try:
        answer = calls.ask(reviewer, REVIEW_INSTRUCTIONS, inputs, kind, round_no)
        if answer.template_map is not None and answer.errors and calls.left >= 1:
            kind = "review_repair"
            instructions, repair = calls.repair_request(
                REVIEW_INSTRUCTIONS, REVIEW_INSTRUCTIONS, answer.template_map, answer.errors
            )
            answer = calls.ask(reviewer, instructions, repair, kind, round_no)
    except LlmError as error:
        calls.log_fallback(kind, round_no, error)
        return candidate
    if answer.template_map is not None and not answer.errors and answer.template_map.fields:
        return answer.template_map
    return candidate


def classify(
    outline: Outline,
    gateway: LlmGateway,
    limits: CallLimits = DEFAULT_LIMITS,
    budget: AnalysisBudget = DEFAULT_BUDGET,
    reviewer: LlmGateway | None = None,
) -> TemplateMap:
    """Pipeline step 2 of 6, classify (model call), with step 3, validate, inside its loop.

    Input: the outline, sent as text, with the instructions and the strict TemplateMap schema.
    Output: a valid `TemplateMap`: each block's role and slots, the fields, the groups and the
    warnings.

    A round is a fresh call, then up to `budget.repairs_per_round` repairs that send the invalid
    map and its errors back. An answer with no readable map ends the round. When the first valid
    map arrives, the reviewer (the same gateway if none is given) checks it once. No more than
    `budget.max_calls` calls are made in all.
    """
    calls = _Calls(outline, limits, budget)
    first_estimate = calls.estimate(INSTRUCTIONS, [calls.outline_part])
    if first_estimate > limits.request_tokens - RETRY_MARGIN:
        raise TemplateTooLarge()

    last_errors: list[MapError] = []  # of the last map that could be read
    for round_no in range(1, budget.rounds + 1):
        if calls.left < 1:
            break
        answer = calls.ask(gateway, INSTRUCTIONS, [calls.outline_part], "fresh", round_no)
        for repair_no in range(budget.repairs_per_round + 1):
            if answer.template_map is None:
                break  # nothing to repair: the next round starts fresh
            if not answer.errors:
                if not answer.template_map.fields:
                    # Nothing to fill, such as a plain letter. Another try would find nothing.
                    raise TemplateAnalysisFailed(
                        [MapError("no_fields", None, "The template has no field to fill.")]
                    )
                return _review(calls, reviewer or gateway, answer.template_map, round_no)
            last_errors = answer.errors
            if repair_no == budget.repairs_per_round or calls.left < 1:
                break
            instructions, inputs = calls.repair_request(
                REPAIR_INSTRUCTIONS, INSTRUCTIONS, answer.template_map, answer.errors
            )
            answer = calls.ask(gateway, instructions, inputs, "repair", round_no)
    raise TemplateAnalysisFailed(
        last_errors or [MapError("invalid_output", None, "No answer could be read as a map.")]
    )


def analyze_template(
    docx_bytes: bytes,
    gateway: LlmGateway,
    limits: CallLimits = DEFAULT_LIMITS,
    budget: AnalysisBudget = DEFAULT_BUDGET,
    reviewer: LlmGateway | None = None,
) -> AnalysisResult:
    """Pipeline steps 1 to 4, run once per template: outline -> classify -> validate -> schema.

    Input: the template's .docx bytes. Output: the template map (used by rendering), the
    extraction schema (used by extraction) and the warnings.
    """
    # Step 1, outline: the template as numbered blocks.
    outline = build_outline(open_safe(docx_bytes))
    # Steps 2 and 3, classify and validate: the model labels the blocks; code checks the labels.
    template_map = classify(outline, gateway, limits, budget, reviewer)
    # Model-written and shown to the Manager, so cleaned and capped like labels.
    warnings = [clean_text(w, _MAX_WARNING_CHARS) for w in template_map.warnings[:_MAX_WARNINGS]]
    template_map = template_map.model_copy(update={"warnings": warnings})
    return AnalysisResult(
        template_map=template_map,
        # Step 4, schema derivation: what to ask of a CV for this template.
        extraction_schema=derive_schema(template_map, outline),
        warnings=[*outline.warnings, *template_map.warnings],
    )
