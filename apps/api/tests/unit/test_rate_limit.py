"""The sliding-window limiter, with a clock the test moves by hand."""

import pytest

from reports_app.api.rate_limit import RateLimiter
from reports_app.errors import AppError, ErrorCode


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def limiter(clock: Clock) -> RateLimiter:
    return RateLimiter(limit=3, window_seconds=60, clock=clock)


def refused(limiter: RateLimiter, key: str, cost: int = 1) -> AppError:
    with pytest.raises(AppError) as caught:
        limiter.check(key, cost)
    return caught.value


def test_requests_up_to_the_limit_pass_and_the_next_is_429_with_retry_after(
    limiter: RateLimiter, clock: Clock
) -> None:
    for _ in range(3):
        limiter.check("u1")
        clock.now += 10

    error = refused(limiter, "u1")

    assert (error.code, error.status_code) == (ErrorCode.RATE_LIMITED, 429)
    # The oldest request was 30 s ago, so it leaves the window in 30 s.
    assert error.headers == {"Retry-After": "30"}


def test_the_cost_counts_files_and_a_refused_request_is_not_recorded(
    limiter: RateLimiter,
) -> None:
    limiter.check("u1", cost=2)

    assert refused(limiter, "u1", cost=2).code == ErrorCode.RATE_LIMITED
    limiter.check("u1", cost=1)  # the refused request used nothing


def test_the_retry_after_waits_for_enough_room_not_just_the_oldest(
    limiter: RateLimiter, clock: Clock
) -> None:
    limiter.check("u1")  # at 1000
    clock.now += 10
    limiter.check("u1", cost=2)  # at 1010

    clock.now += 5  # 1015: needs 2 free, so the second entry must leave (at 1070)
    error = refused(limiter, "u1", cost=3)

    assert error.headers == {"Retry-After": "55"}


def test_a_request_passes_again_when_the_window_has_moved_on(
    limiter: RateLimiter, clock: Clock
) -> None:
    limiter.check("u1", cost=3)
    clock.now += 60

    limiter.check("u1")


def test_users_have_their_own_allowance(limiter: RateLimiter) -> None:
    limiter.check("u1", cost=3)

    limiter.check("u2", cost=3)


def test_a_request_bigger_than_the_whole_limit_waits_one_window(limiter: RateLimiter) -> None:
    assert refused(limiter, "u1", cost=4).headers == {"Retry-After": "60"}


# --- keys are dropped once nothing in their window is left ---


def test_a_key_is_dropped_once_its_window_is_empty(limiter: RateLimiter, clock: Clock) -> None:
    limiter.check("u1")
    clock.now += 60

    limiter.check("u2")

    assert set(limiter._events) == {"u2"}


def test_a_refused_request_on_a_new_key_keeps_nothing(limiter: RateLimiter) -> None:
    assert refused(limiter, "big", cost=4).code == ErrorCode.RATE_LIMITED

    assert "big" not in limiter._events


def test_the_sweep_keeps_a_key_with_a_recent_request(limiter: RateLimiter, clock: Clock) -> None:
    limiter.check("u1")  # at 1000: out of the window at 1060
    clock.now += 59
    limiter.check("u2", cost=2)  # at 1059: still inside at 1060
    clock.now += 1

    limiter.check("u3")  # the sweep runs here

    assert set(limiter._events) == {"u2", "u3"}
    assert refused(limiter, "u2", cost=2).code == ErrorCode.RATE_LIMITED  # u2's request counts
