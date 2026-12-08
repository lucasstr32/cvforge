"""CV extraction: one structured call, validated, with one retry."""

from dataclasses import dataclass
from typing import Any

from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.models import InvalidExtraction, validate_extraction
from reports_core.extraction.pdf_reader import PdfContent
from reports_core.extraction.prompts import INSTRUCTIONS, build_inputs, error_part
from reports_core.extraction.wire import field_guide, wire_schema
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import DEFAULT_LIMITS, CallLimits
from reports_core.llm.token_budget import estimate_tokens
from reports_core.llm.types import InputPart, LlmGateway

# To be tuned on the recordings; reasoning is off, so all of it is answer.
DEFAULT_MAX_OUTPUT_TOKENS = 3_000
# The first call stays this far under the request limit, so the retry's capped error part fits.
RETRY_MARGIN = 400
_MIN_TEXT_BYTES = 600  # a lone page cut below this is not worth sending
_SCHEMA_NAME = "cv_extraction"
TRUNCATED = "TRUNCATED"


@dataclass(frozen=True)
class Extraction:
    data: dict[str, Any]  # the validated answer, in the shape of the stored schema
    warnings: list[str]  # TRUNCATED when part of the CV was left out


def extract(
    pdf: PdfContent,
    stored_schema: dict[str, Any],
    gateway: LlmGateway,
    limits: CallLimits = DEFAULT_LIMITS,
) -> Extraction:
    """Pipeline step 5 of 6, extraction (model call), run once per CV.

    Input: the CV's pages from `read_pdf` (text, or a PNG for a page without text) and the
    extraction schema from step 4. Output: an `Extraction`: the answer checked against the
    schema, and the warnings (TRUNCATED when part of the CV was left out). Raises
    `ExtractionError` with NOT_A_CV, MULTIPLE_CANDIDATES or EXTRACTION_INVALID.
    """
    if not pdf.pages:
        raise ExtractionError("PDF_UNREADABLE")
    wire = wire_schema(stored_schema)
    warnings = [TRUNCATED] if pdf.truncated else []
    max_output = limits.max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS
    token_limit = limits.request_tokens - RETRY_MARGIN
    inputs = _fit(field_guide(stored_schema), pdf.pages, wire, warnings, token_limit, max_output)

    errors: list[str] = []
    for attempt in range(2):
        sent = inputs + [error_part(errors)] if attempt else inputs
        result = gateway.structured(
            instructions=INSTRUCTIONS,
            inputs=sent,
            schema=wire,
            schema_name=_SCHEMA_NAME,
            max_output_tokens=max_output,
            reasoning_effort="none",  # extraction needs no thinking, and thinking eats the budget
        )
        # Rejected before validating: for a non-CV the other fields are noise, not worth a retry.
        if result.data.get("is_cv") is False:
            raise ExtractionError("NOT_A_CV")
        count = result.data.get("candidate_count")
        if isinstance(count, int) and count > 1:
            raise ExtractionError("MULTIPLE_CANDIDATES")
        try:
            data = validate_extraction(stored_schema, result.data)
        except InvalidExtraction as invalid:
            errors = invalid.errors
            continue
        return Extraction(data=data, warnings=warnings)
    raise ExtractionError("EXTRACTION_INVALID")


def _fit(
    guide: str,
    pages: list[str | bytes],
    wire: dict[str, Any],
    warnings: list[str],
    token_limit: int,
    max_output: int,
) -> list[InputPart]:
    """Inputs under `token_limit`. Pages go from the end; a lone page loses the end of its text."""
    pages = list(pages)
    while True:
        inputs = build_inputs(guide, pages)
        over = estimate_tokens(INSTRUCTIONS, inputs, wire, max_output) - token_limit
        if over <= 0:
            return inputs
        if TRUNCATED not in warnings:
            warnings.append(TRUNCATED)
        if len(pages) > 1:
            pages.pop()
            continue
        page = pages[0]
        if isinstance(page, bytes):
            raise LlmError("TOO_LARGE")  # an image cannot be cut
        data = page.encode("utf-8")
        keep = len(data) - over * 3 - 3  # the estimate is bytes / 3, so this removes the excess
        if keep < _MIN_TEXT_BYTES:
            raise LlmError("TOO_LARGE")
        pages[0] = data[:keep].decode("utf-8", errors="ignore")
