"""RetryPolicy: how long to wait before the next call, or None to stop."""

import pytest

from reports_core.llm.errors import ErrorCode, LlmError
from reports_core.llm.retry import RetryPolicy


def always_max() -> float:
    return 1.0  # full jitter at its upper bound


def always_zero() -> float:
    return 0.0  # full jitter at its lower bound


def busy(status: int | None, retry_after: float | None = None) -> LlmError:
    return LlmError("AI_BUSY", status=status, retry_after=retry_after)


@pytest.mark.parametrize(("attempt", "upper"), [(1, 2), (2, 4), (3, 8), (4, 16), (5, 32)])
def test_429_backs_off_exponentially_with_full_jitter(attempt: int, upper: int) -> None:
    assert RetryPolicy(always_max).delay(busy(429), attempt) == upper
    assert RetryPolicy(always_zero).delay(busy(429), attempt) == 0


def test_429_gives_up_after_six_attempts() -> None:
    policy = RetryPolicy(always_max)
    assert policy.delay(busy(429), 5) is not None
    assert policy.delay(busy(429), 6) is None


@pytest.mark.parametrize("status", [500, 502, 503, 504, None])  # None: connection error, timeout
def test_5xx_and_connection_errors_give_up_after_four_attempts(status: int | None) -> None:
    policy = RetryPolicy(always_max)
    assert policy.delay(busy(status), 3) is not None
    assert policy.delay(busy(status), 4) is None


def test_retry_after_wins_over_the_jitter() -> None:
    assert RetryPolicy(always_max).delay(busy(429, retry_after=7.0), 1) == 7.0
    assert RetryPolicy(always_zero).delay(busy(429, retry_after=7.0), 1) == 7.0


def test_a_retry_after_longer_than_a_minute_stops_instead_of_blocking_a_worker() -> None:
    assert RetryPolicy(always_max).delay(busy(429, retry_after=61.0), 1) is None
    assert RetryPolicy(always_max).delay(busy(429, retry_after=60.0), 1) == 60.0


@pytest.mark.parametrize(
    "code",
    ["AI_REJECTED_CONTENT", "AI_UNAVAILABLE", "INTERNAL", "INVALID_OUTPUT", "TOO_LARGE"],
)
def test_other_errors_are_never_retried(code: ErrorCode) -> None:
    assert RetryPolicy(always_max).delay(LlmError(code, status=400), 1) is None


def test_a_used_up_daily_limit_is_never_retried() -> None:
    assert RetryPolicy(always_max).delay(LlmError("AI_DAILY_LIMIT", status=429), 1) is None
