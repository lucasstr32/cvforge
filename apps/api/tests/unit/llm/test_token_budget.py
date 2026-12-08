"""TokenBudget and the token estimate. A fake clock keeps tests instant."""

import pytest

from reports_core.llm.errors import LlmError
from reports_core.llm.token_budget import TokenBudget, estimate_tokens
from reports_core.llm.types import ImagePart, TextPart


class FakeClock:
    """A clock whose sleep just moves time forward and records the wait."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_budget(limit: int = 1000) -> tuple[TokenBudget, FakeClock]:
    clock = FakeClock()
    return TokenBudget(limit=limit, clock=clock, sleep=clock.sleep), clock


# --- estimate -------------------------------------------------------------


def test_estimate_is_utf8_bytes_over_three_rounded_up() -> None:
    # "abcd" is 4 bytes -> 2 tokens. "é" is 2 bytes, so three of them are 6 bytes -> 2 tokens.
    assert estimate_tokens("abcd", [], {}, 0) == 2 + 1  # instructions + schema "{}" (2 bytes -> 1)
    assert estimate_tokens("ééé", [], {}, 0) == 2 + 1


def test_estimate_counts_text_parts_schema_images_and_output_budget() -> None:
    inputs = [TextPart("abc"), ImagePart(b"\x89PNG"), TextPart("abcdef")]
    # instructions "abc" = 1, text parts 1 + 2, one image = 1100, schema "{}" = 1, output = 500
    assert estimate_tokens("abc", inputs, {}, 500) == 1 + 1 + 2 + 1100 + 1 + 500


def test_estimate_counts_every_image() -> None:
    inputs = [ImagePart(b"a"), ImagePart(b"b")]
    assert estimate_tokens("", inputs, {}, 0) == 2 * 1100 + 1


def test_a_counted_input_replaces_the_local_text_and_image_estimate() -> None:
    inputs = [TextPart("a" * 3_000), ImagePart(b"\x89PNG")]
    # The schema "{}" (1) and the output budget (500) are still added to the counted 2,000.
    assert estimate_tokens("x" * 900, inputs, {}, 500, counted_input=2_000) == 2_000 + 1 + 500


def test_a_counted_input_of_zero_is_still_used() -> None:
    assert estimate_tokens("abc", [TextPart("abc")], {}, 10, counted_input=0) == 0 + 1 + 10


# --- acquire --------------------------------------------------------------


def test_acquire_within_the_limit_does_not_wait() -> None:
    budget, clock = make_budget(limit=1000)
    budget.acquire(400)
    budget.acquire(600)
    assert clock.sleeps == []


def test_acquire_waits_until_the_oldest_use_leaves_the_window() -> None:
    budget, clock = make_budget(limit=1000)
    budget.acquire(600)  # at t=0
    budget.acquire(600)  # does not fit: waits until t=60
    assert clock.sleeps == [60]


def test_acquire_only_waits_as_long_as_needed() -> None:
    budget, clock = make_budget(limit=1000)
    budget.acquire(400)  # t=0
    clock.now = 30
    budget.acquire(400)  # t=30, used 800
    budget.acquire(400)  # needs the t=0 entry gone: waits 30 s
    assert clock.sleeps == [30]


def test_old_uses_roll_out_of_the_window() -> None:
    budget, clock = make_budget(limit=1000)
    budget.acquire(1000)
    clock.now = 61
    budget.acquire(1000)
    assert clock.sleeps == []


def test_estimate_above_the_whole_budget_is_rejected_without_waiting() -> None:
    budget, clock = make_budget(limit=1000)
    with pytest.raises(LlmError) as error:
        budget.acquire(1001)
    assert error.value.code == "TOO_LARGE"
    assert clock.sleeps == []


# --- reconcile ------------------------------------------------------------


def test_reconcile_replaces_the_estimate_with_the_real_usage() -> None:
    budget, clock = make_budget(limit=1000)
    reservation = budget.acquire(600)
    budget.reconcile(reservation, actual_tokens=100)
    budget.acquire(800)  # 100 + 800 fits; with the 600 estimate it would not
    assert clock.sleeps == []


def test_reconcile_adopts_a_lower_remaining_from_the_server() -> None:
    budget, clock = make_budget(limit=1000)
    reservation = budget.acquire(100)
    budget.reconcile(reservation, actual_tokens=100, remaining_header=300)
    # We thought 900 were left, the server says 300, so 700 are counted as used.
    budget.acquire(300)
    assert clock.sleeps == []
    budget.acquire(1)  # one more token no longer fits
    assert clock.sleeps == [60]


def test_reconcile_ignores_a_higher_remaining_or_minus_one() -> None:
    budget, clock = make_budget(limit=1000)
    reservation = budget.acquire(100)
    budget.reconcile(reservation, actual_tokens=100, remaining_header=5000)
    reservation = budget.acquire(100)
    budget.reconcile(reservation, actual_tokens=100, remaining_header=-1)
    budget.acquire(800)  # 100 + 100 + 800 = 1000 still fits
    assert clock.sleeps == []
