"""The one error type the gateway raises. Codes are the core-side strings."""

from collections.abc import Mapping
from typing import Any, Literal

ErrorCode = Literal[
    "AI_BUSY",
    "AI_DAILY_LIMIT",
    "AI_REJECTED_CONTENT",
    "AI_UNAVAILABLE",
    "INTERNAL",
    "INVALID_OUTPUT",
    "TOO_LARGE",
]


class LlmError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        status: int | None = None,
        retry_after: float | None = None,
        detail: str | None = None,
    ) -> None:
        # `detail` is for diagnosis: status words and numbers only, never prompt or answer text.
        super().__init__(f"{code} ({detail})" if detail else code)
        self.code = code
        self.status = status
        self.retry_after = retry_after
        self.detail = detail


def classify_http_error(
    status: int, headers: Mapping[str, str], error_code: str | None = None
) -> LlmError:
    """Turn an HTTP error reply into an LlmError (table in doc 06).

    A connection error or a timeout has no reply: the client raises LlmError("AI_BUSY") itself.
    """
    if status == 429 or status >= 500:
        return LlmError("AI_BUSY", status, _retry_after_seconds(headers))
    if status in (401, 403):
        return LlmError("AI_UNAVAILABLE", status)
    if status == 400 and error_code == "content_filter":
        return LlmError("AI_REJECTED_CONTENT", status)
    return LlmError("INTERNAL", status, detail=f"http={status} code={error_code or 'none'}")


def _retry_after_seconds(headers: Mapping[str, str]) -> float | None:
    """`retry-after-ms` is more precise, so it wins. HTTP dates are not supported."""
    lowered = {name.lower(): value for name, value in headers.items()}
    if "retry-after-ms" in lowered:
        milliseconds = _to_number(lowered["retry-after-ms"])
        return None if milliseconds is None else milliseconds / 1000
    return _to_number(lowered.get("retry-after"))


def _to_number(value: str | None) -> float | None:
    try:
        number = float(value) if value is not None else None
    except ValueError:
        return None
    return number if number is not None and number >= 0 else None


def classify_gemini_error(status: int, body: Mapping[str, Any] | None) -> LlmError:
    """Turn a Gemini error reply into an LlmError.

    `body` is the parsed JSON reply and may be malformed. The server's message is never used:
    it can echo the prompt, so only status words and numbers reach the error.
    """
    error = body.get("error") if isinstance(body, Mapping) else None
    error = error if isinstance(error, Mapping) else {}
    details = [d for d in _as_list(error.get("details")) if isinstance(d, Mapping)]
    if status == 429 and _has_daily_quota(details):
        return LlmError("AI_DAILY_LIMIT", status)  # waiting a few seconds cannot help
    word = error.get("status")
    word = word if isinstance(word, str) and word.isidentifier() else "none"
    if status == 429 or status >= 500:
        # Which kind of busy: an overloaded model, a per-minute quota, or a wait too long to retry.
        delay = _retry_delay_seconds(details)
        detail = f"http={status} status={word} retry_after={'none' if delay is None else delay}"
        return LlmError("AI_BUSY", status, delay, detail=detail)
    if status in (401, 403) or (status == 400 and _has_reason(details, "API_KEY_INVALID")):
        return LlmError("AI_UNAVAILABLE", status)
    return LlmError("INTERNAL", status, detail=f"http={status} status={word}")


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _has_daily_quota(details: list[Mapping[str, Any]]) -> bool:
    for detail in details:
        for violation in _as_list(detail.get("violations")):
            quota_id = violation.get("quotaId") if isinstance(violation, Mapping) else None
            if isinstance(quota_id, str) and "PerDay" in quota_id:
                return True
    return False


def _has_reason(details: list[Mapping[str, Any]], reason: str) -> bool:
    return any(detail.get("reason") == reason for detail in details)


def _retry_delay_seconds(details: list[Mapping[str, Any]]) -> float | None:
    """`retryDelay` looks like "37s" or "1.5s"."""
    for detail in details:
        delay = detail.get("retryDelay")
        if isinstance(delay, str) and delay.endswith("s"):
            return _to_number(delay[:-1])
    return None
