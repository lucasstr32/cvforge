"""Mapping an HTTP reply to an LlmError (see docs/error-handling.md)."""

import pytest

from reports_core.llm.errors import classify_http_error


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
