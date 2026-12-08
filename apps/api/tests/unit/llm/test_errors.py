"""Mapping an HTTP reply to an LlmError (see docs/error-handling.md)."""

from collections.abc import Mapping
from typing import Any

import pytest

from reports_core.llm.errors import classify_gemini_error, classify_http_error


@pytest.mark.parametrize(
    ("status", "error_code", "expected"),
    [
        (429, None, "AI_BUSY"),
        (500, None, "AI_BUSY"),
        (502, None, "AI_BUSY"),
        (503, None, "AI_BUSY"),
        (504, None, "AI_BUSY"),
        (400, "content_filter", "AI_REJECTED_CONTENT"),
        (400, "invalid_json_schema", "INTERNAL"),
        (400, None, "INTERNAL"),
        (422, None, "INTERNAL"),
        (401, None, "AI_UNAVAILABLE"),
        (403, None, "AI_UNAVAILABLE"),
        (404, None, "INTERNAL"),
    ],
)
def test_status_and_error_code_map_to_a_code(
    status: int, error_code: str | None, expected: str
) -> None:
    error = classify_http_error(status, {}, error_code)
    assert error.code == expected
    assert error.status == status


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"retry-after": "7"}, 7.0),
        ({"Retry-After": "7"}, 7.0),  # header names are case-insensitive
        ({"retry-after-ms": "1500"}, 1.5),
        ({"retry-after": "7", "retry-after-ms": "1500"}, 1.5),  # the precise one wins
        ({"retry-after": "0"}, 0.0),
        ({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, None),  # dates are not supported
        ({"retry-after": "-3"}, None),
        ({"retry-after": "soon"}, None),
        ({}, None),
    ],
)
def test_retry_after_is_read_in_seconds(headers: dict[str, str], expected: float | None) -> None:
    assert classify_http_error(429, headers).retry_after == expected


def test_an_internal_error_carries_the_status_and_the_servers_short_code() -> None:
    error = classify_http_error(400, {}, "unsupported_value")
    assert error.code == "INTERNAL"
    assert error.detail == "http=400 code=unsupported_value"
    assert classify_http_error(404, {}, None).detail == "http=404 code=none"


# --- Gemini ---------------------------------------------------------------


def quota_body(quota_id: str | None = None, retry_delay: str | None = None) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    if quota_id is not None:
        violation = {"quotaMetric": "generativelanguage.googleapis.com/x", "quotaId": quota_id}
        details.append(
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [violation]}
        )
    if retry_delay is not None:
        details.append(
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}
        )
    return {"error": {"code": 429, "message": "SECRET text", "details": details}}


DAILY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
KEY_INVALID = {
    "error": {
        "status": "INVALID_ARGUMENT",
        "details": [
            {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}
        ],
    }
}


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (429, quota_body(DAILY, "37s"), "AI_DAILY_LIMIT"),
        (429, quota_body(DAILY), "AI_DAILY_LIMIT"),
        (429, quota_body(PER_MINUTE, "37s"), "AI_BUSY"),
        (429, quota_body(), "AI_BUSY"),
        (429, None, "AI_BUSY"),
        (429, {}, "AI_BUSY"),
        (500, None, "AI_BUSY"),
        (503, {"error": {"status": "UNAVAILABLE"}}, "AI_BUSY"),
        (401, None, "AI_UNAVAILABLE"),
        (403, {"error": {"status": "PERMISSION_DENIED"}}, "AI_UNAVAILABLE"),
        (400, KEY_INVALID, "AI_UNAVAILABLE"),
        (400, {"error": {"status": "INVALID_ARGUMENT"}}, "INTERNAL"),
        (404, None, "INTERNAL"),
    ],
)
def test_gemini_status_and_body_map_to_a_code(
    status: int, body: Mapping[str, Any] | None, expected: str
) -> None:
    error = classify_gemini_error(status, body)
    assert error.code == expected
    assert error.status == status


def test_a_daily_quota_is_found_among_several_violations() -> None:
    body = quota_body(PER_MINUTE)
    body["error"]["details"][0]["violations"].append({"quotaId": DAILY})
    assert classify_gemini_error(429, body).code == "AI_DAILY_LIMIT"


@pytest.mark.parametrize(
    ("delay", "expected"),
    [
        ("37s", 37.0),
        ("1.5s", 1.5),
        ("0s", 0.0),
        ("soon", None),
        ("-3s", None),
        ("37", None),
        (5, None),
    ],
)
def test_gemini_retry_delay_is_read_in_seconds(delay: Any, expected: float | None) -> None:
    assert classify_gemini_error(429, quota_body(PER_MINUTE, delay)).retry_after == expected


def test_a_missing_retry_info_means_no_retry_after() -> None:
    assert classify_gemini_error(500, None).retry_after is None


@pytest.mark.parametrize(
    "body",
    [
        {"error": "text"},
        {"error": {"details": "text"}},
        {"error": {"details": ["text", 3, None]}},
        {"error": {"details": [{"violations": "x"}, {"violations": [3, {"quotaId": 7}]}]}},
        {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo"}]}},
    ],
)
def test_malformed_gemini_bodies_do_not_crash(body: dict[str, Any]) -> None:
    assert classify_gemini_error(429, body).code == "AI_BUSY"
    assert classify_gemini_error(400, body).code == "INTERNAL"


def test_a_gemini_busy_error_says_which_kind_of_busy_without_the_message() -> None:
    body = quota_body(PER_MINUTE, "75s")
    body["error"]["status"] = "RESOURCE_EXHAUSTED"
    error = classify_gemini_error(429, body)
    # A wait above the retry policy's cap ends the retries: the detail must show it.
    assert error.detail == "http=429 status=RESOURCE_EXHAUSTED retry_after=75.0"
    assert "SECRET" not in str(error)
    overloaded = classify_gemini_error(503, {"error": {"status": "UNAVAILABLE"}})
    assert overloaded.detail == "http=503 status=UNAVAILABLE retry_after=none"


def test_a_gemini_internal_error_carries_status_words_but_never_the_message() -> None:
    body = {"error": {"status": "INVALID_ARGUMENT", "message": "SECRET text"}}
    error = classify_gemini_error(400, body)
    assert error.detail == "http=400 status=INVALID_ARGUMENT"
    assert "SECRET" not in str(error)
    assert classify_gemini_error(404, None).detail == "http=404 status=none"
