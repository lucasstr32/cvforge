"""extract: one structured call, validation, one retry, truncation and the early rejections."""

import copy
from typing import Any

import pytest
from sample_schema import stored_schema

from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.extractor import DEFAULT_MAX_OUTPUT_TOKENS, RETRY_MARGIN, extract
from reports_core.extraction.pdf_reader import PdfContent
from reports_core.extraction.prompts import INSTRUCTIONS, error_part
from reports_core.extraction.wire import wire_schema
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import CallLimits
from reports_core.llm.token_budget import estimate_tokens
from reports_core.llm.types import ImagePart, InputPart, LlmResult, TextPart, Usage

SECRET = "SECRET-CV-TEXT"
RETRY_TOKEN_LIMIT = CallLimits().request_tokens  # the Azure budget
FIRST_CALL_LIMIT = RETRY_TOKEN_LIMIT - RETRY_MARGIN


def _text(value: str | None, status: str = "found") -> dict[str, Any]:
    return {"value": value, "status": status}


def _good() -> dict[str, Any]:
    period = {"start": "2017-03", "end": None, "ongoing": True, "status": "found"}
    position = {"position_title": _text("Head of Data"), "period": period}
    company = {"company": _text("Globex"), "positions": [position]}
    return {"is_cv": True, "candidate_count": 1, "name": _text("Alex"), "career": [company]}


def _bad_date() -> dict[str, Any]:
    answer = _good()
    answer["career"][0]["positions"][0]["period"]["start"] = SECRET
    return answer


class FakeGateway:
    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    def structured(self, **kwargs: Any) -> LlmResult:
        self.calls.append(kwargs)
        usage = Usage(input_tokens=1, output_tokens=1, total_tokens=2)
        return LlmResult(data=self.answers.pop(0), usage=usage, request_id="r")


def _run(gateway: FakeGateway, *pages: str | bytes, truncated: bool = False) -> Any:
    return extract(PdfContent(list(pages), truncated), stored_schema(), gateway)


def _cv_text(call: dict[str, Any]) -> str:
    return "\n".join(p.text for p in call["inputs"] if isinstance(p, TextPart))


def test_a_good_answer_is_returned_after_one_call() -> None:
    gateway = FakeGateway(_good())
    result = _run(gateway, "Alex Sample, Head of Data")
    assert result.data == _good()
    assert result.warnings == []
    assert len(gateway.calls) == 1


def test_the_call_sends_the_wire_schema_the_guide_and_no_reasoning() -> None:
    gateway = FakeGateway(_good())
    _run(gateway, "Alex Sample")
    call = gateway.calls[0]
    assert call["schema"] == wire_schema(stored_schema())
    assert call["instructions"] == INSTRUCTIONS
    assert call["reasoning_effort"] == "none"
    assert call["max_output_tokens"] == DEFAULT_MAX_OUTPUT_TOKENS
    assert call["inputs"][0].text.startswith("<field_guide>")


def test_slips_are_normalised_in_the_result() -> None:
    answer = _good()
    answer["name"] = _text("Alex", "not_in_cv")
    assert _run(FakeGateway(answer), "cv").data["name"] == _text(None, "not_in_cv")


def test_a_scanned_page_is_sent_as_an_image() -> None:
    gateway = FakeGateway(_good())
    _run(gateway, b"png")
    assert any(isinstance(p, ImagePart) for p in gateway.calls[0]["inputs"])


def test_an_invalid_answer_gets_one_retry_with_the_errors_and_no_values() -> None:
    gateway = FakeGateway(_bad_date(), _good())
    result = _run(gateway, "Alex Sample")
    assert result.data == _good()
    assert len(gateway.calls) == 2
    retry = gateway.calls[1]["inputs"]
    assert retry[: len(gateway.calls[0]["inputs"])] == gateway.calls[0]["inputs"]
    assert "<previous_errors>" in retry[-1].text
    assert "career[0].positions[0].period.start" in retry[-1].text
    assert SECRET not in retry[-1].text


def test_still_invalid_after_the_retry_is_extraction_invalid() -> None:
    gateway = FakeGateway(_bad_date(), _bad_date())
    with pytest.raises(ExtractionError) as info:
        _run(gateway, "Alex Sample")
    assert info.value.code == "EXTRACTION_INVALID"
    assert len(gateway.calls) == 2


def test_not_a_cv_is_rejected_without_a_retry_even_if_the_rest_is_garbage() -> None:
    garbage = {"is_cv": False, "candidate_count": 0}
    gateway = FakeGateway(garbage)
    with pytest.raises(ExtractionError) as info:
        _run(gateway, "A recipe for pasta")
    assert info.value.code == "NOT_A_CV"
    assert len(gateway.calls) == 1


def test_more_than_one_candidate_is_rejected() -> None:
    answer = _good()
    answer["candidate_count"] = 2
    with pytest.raises(ExtractionError) as info:
        _run(FakeGateway(answer), "Two people")
    assert info.value.code == "MULTIPLE_CANDIDATES"


def test_pages_are_dropped_from_the_end_and_the_result_is_flagged() -> None:
    gateway = FakeGateway(_good())
    result = _run(gateway, "A" * 6_000, "B" * 6_000, "C" * 6_000)
    sent = _cv_text(gateway.calls[0])
    assert "A" * 100 in sent and "B" * 100 not in sent
    assert result.warnings == ["TRUNCATED"]


def test_a_lone_long_page_loses_the_end_of_its_text() -> None:
    gateway = FakeGateway(_good())
    result = _run(gateway, "A" * 40_000)
    call = gateway.calls[0]
    assert 5_000 < _cv_text(call).count("A") < 40_000
    estimate = estimate_tokens(
        call["instructions"], call["inputs"], call["schema"], call["max_output_tokens"]
    )
    assert estimate <= FIRST_CALL_LIMIT
    assert result.warnings == ["TRUNCATED"]


def test_images_dropped_by_the_reader_are_flagged_too() -> None:
    assert _run(FakeGateway(_good()), "short cv", truncated=True).warnings == ["TRUNCATED"]


def test_a_request_that_cannot_fit_is_never_sent() -> None:
    gateway = FakeGateway(_good())
    small = CallLimits(request_tokens=3_400)  # below the fixed part of the request
    with pytest.raises(LlmError) as info:
        extract(PdfContent(["A" * 5_000], False), stored_schema(), gateway, small)
    assert info.value.code == "TOO_LARGE"
    assert gateway.calls == []


def test_the_retry_still_fits_the_gateway_budget() -> None:
    lines = [f"career[{i}].positions[0].period.start: " + "x" * 200 for i in range(30)]
    retry_part: InputPart = error_part(lines)
    assert FIRST_CALL_LIMIT + estimate_tokens("", [retry_part], {}, 0) <= RETRY_TOKEN_LIMIT


def test_the_stored_schema_is_not_changed() -> None:
    stored = stored_schema()
    before = copy.deepcopy(stored)
    extract(PdfContent(["cv"], False), stored, FakeGateway(_good()))
    assert stored == before


def test_a_bigger_request_limit_sends_a_cv_whole_that_the_default_trims() -> None:
    pages = ["A" * 6_000, "B" * 6_000, "C" * 6_000]
    trimmed = FakeGateway(_good())
    assert _run(trimmed, *pages).warnings == ["TRUNCATED"]

    whole = FakeGateway(_good())
    result = extract(
        PdfContent(pages, False), stored_schema(), whole, CallLimits(request_tokens=100_000)
    )

    assert result.warnings == []
    assert "C" * 100 in _cv_text(whole.calls[0])


def test_a_max_output_override_reaches_the_gateway() -> None:
    gateway = FakeGateway(_good())
    extract(
        PdfContent(["cv"], False),
        stored_schema(),
        gateway,
        CallLimits(100_000, max_output_tokens=9_999),
    )
    assert gateway.calls[0]["max_output_tokens"] == 9_999


def test_the_default_limits_ask_for_the_usual_output_size() -> None:
    gateway = FakeGateway(_good())
    _run(gateway, "cv")
    assert gateway.calls[0]["max_output_tokens"] == 3_000


def test_a_bigger_output_budget_leaves_less_room_for_the_cv() -> None:
    # The output budget counts against the request limit: 1,000 more tokens is 3,000 bytes less.
    plain = FakeGateway(_good())
    _run(plain, "A" * 40_000)
    big_output = FakeGateway(_good())
    limits = CallLimits(max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS + 1_000)
    extract(PdfContent(["A" * 40_000], False), stored_schema(), big_output, limits)
    assert _cv_text(plain.calls[0]).count("A") - _cv_text(big_output.calls[0]).count("A") == 3_000
