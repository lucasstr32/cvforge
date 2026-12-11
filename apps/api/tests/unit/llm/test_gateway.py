"""ResilientGateway: the token budget and the retries around any client."""

import logging
from pathlib import Path
from typing import Any

import pytest

from reports_core.llm.errors import LlmError
from reports_core.llm.gateway import ResilientGateway
from reports_core.llm.replay import RecordingLlmClient, ReplayLlmClient
from reports_core.llm.retry import RetryPolicy
from reports_core.llm.token_budget import TokenBudget
from reports_core.llm.types import LlmResult, TextPart, Usage

RESULT = LlmResult(
    data={"name": "Ana"},
    usage=Usage(input_tokens=10, output_tokens=5, total_tokens=15),
    request_id="resp_1",
)
# The estimate of this request is 1 + 1 + 1 + 400 = 403 tokens; the real usage is 15.
REQUEST: dict[str, Any] = {
    "instructions": "x",
    "inputs": [TextPart("y")],
    "schema": {},
    "schema_name": "person",
    "max_output_tokens": 400,
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class StubGateway:
    def __init__(self) -> None:
        self.calls = 0

    def structured(self, **_: Any) -> LlmResult:
        self.calls += 1
        return RESULT


class Setup:
    """A replay client with a recorded answer, wrapped in a gateway with fake time."""

    def __init__(self, folder: Path, budget_limit: int = 500) -> None:
        RecordingLlmClient(StubGateway(), folder).structured(**REQUEST)
        self.replay = ReplayLlmClient(folder)
        self.budget_clock = FakeClock()
        self.retry_sleeps: list[float] = []
        self.gateway = ResilientGateway(
            self.replay,
            TokenBudget(budget_limit, self.budget_clock, self.budget_clock.sleep),
            RetryPolicy(),
            sleep=self.retry_sleeps.append,
        )

    def ask(self) -> LlmResult:
        return self.gateway.structured(**REQUEST)


def busy(status: int, retry_after: float = 1.0) -> LlmError:
    return LlmError("AI_BUSY", status, retry_after)


def test_a_good_call_passes_straight_through(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    assert setup.ask().data == {"name": "Ana"}
    assert setup.replay.calls == 1
    assert setup.retry_sleeps == []


def test_a_429_is_retried_after_the_wait_the_server_asked_for(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.replay.inject_error(busy(429, retry_after=3.0))

    assert setup.ask().data == {"name": "Ana"}

    assert setup.replay.calls == 2
    assert setup.retry_sleeps == [3.0]


def test_the_budget_is_released_on_failure_and_reconciled_on_success(tmp_path: Path) -> None:
    setup = Setup(tmp_path, budget_limit=500)  # two estimates (806) would not fit
    setup.replay.inject_error(busy(429))

    setup.ask()  # 403 reserved, released on the 429, reserved again, then reconciled to 15
    setup.ask()  # fits only because the first call settled at its real usage

    assert setup.budget_clock.sleeps == []


def test_a_429_gives_up_after_six_attempts(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    for _ in range(7):
        setup.replay.inject_error(busy(429))

    with pytest.raises(LlmError) as error:
        setup.ask()

    assert error.value.code == "AI_BUSY"
    assert setup.replay.calls == 6
    assert len(setup.retry_sleeps) == 5


def test_a_5xx_gives_up_after_four_attempts(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    for _ in range(5):
        setup.replay.inject_error(busy(503))

    with pytest.raises(LlmError):
        setup.ask()

    assert setup.replay.calls == 4


@pytest.mark.parametrize("code", ["AI_UNAVAILABLE", "AI_REJECTED_CONTENT", "INTERNAL"])
def test_errors_that_cannot_improve_are_not_retried(tmp_path: Path, code: Any) -> None:
    setup = Setup(tmp_path)
    setup.replay.inject_error(LlmError(code, 400))

    with pytest.raises(LlmError) as error:
        setup.ask()

    assert error.value.code == code
    assert setup.replay.calls == 1
    assert setup.retry_sleeps == []


def test_a_request_bigger_than_the_whole_budget_is_never_sent(tmp_path: Path) -> None:
    setup = Setup(tmp_path, budget_limit=100)

    with pytest.raises(LlmError) as error:
        setup.ask()

    assert error.value.code == "TOO_LARGE"
    assert setup.replay.calls == 0


class CapturingGateway:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    def structured(self, **kwargs: Any) -> LlmResult:
        self.kwargs = kwargs
        return RESULT


def test_the_per_call_reasoning_effort_reaches_the_client() -> None:
    inner = CapturingGateway()
    gateway = ResilientGateway(inner, TokenBudget(500), RetryPolicy())
    gateway.structured(**REQUEST, reasoning_effort="none")
    assert inner.kwargs["reasoning_effort"] == "none"


def test_the_recorder_passes_the_effort_on_and_keeps_the_same_cassette(tmp_path: Path) -> None:
    inner = CapturingGateway()
    RecordingLlmClient(inner, tmp_path).structured(**REQUEST, reasoning_effort="none")
    assert inner.kwargs["reasoning_effort"] == "none"
    # The effort is not part of the key, like max_output_tokens: replay finds it either way.
    assert ReplayLlmClient(tmp_path).structured(**REQUEST).data == RESULT.data
    assert (
        ReplayLlmClient(tmp_path).structured(**REQUEST, reasoning_effort="low").data == RESULT.data
    )


def test_a_successful_call_logs_its_token_use_and_nothing_else(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    setup = Setup(tmp_path)

    with caplog.at_level(logging.INFO):
        setup.ask()

    [record] = [r for r in caplog.records if r.name == "reports_core.llm.gateway"]
    assert record.event == "llm_call"  # type: ignore[attr-defined]
    assert record.tokens == 15  # type: ignore[attr-defined]
    assert record.duration_ms >= 0  # type: ignore[attr-defined]
    assert "Ana" not in caplog.text


# --- counted input ---------------------------------------------------------


class RecordingBudget:
    """Remembers what was reserved; never waits."""

    def __init__(self, limit: int = 100_000) -> None:
        self._real = TokenBudget(limit)
        self.estimates: list[int] = []

    def acquire(self, estimate: int) -> Any:
        self.estimates.append(estimate)
        return self._real.acquire(estimate)

    def reconcile(self, *args: Any, **kwargs: Any) -> None:
        self._real.reconcile(*args, **kwargs)


class Counter:
    def __init__(self, value: int = 0, error: Exception | None = None) -> None:
        self.value = value
        self.error = error
        self.calls: list[tuple[str, list[Any]]] = []

    def __call__(self, instructions: str, inputs: list[Any]) -> int:
        self.calls.append((instructions, inputs))
        if self.error is not None:
            raise self.error
        return self.value


def counted_gateway(
    inner: Any, counter: Counter, budget: RecordingBudget | None = None
) -> tuple[ResilientGateway, RecordingBudget]:
    budget = budget or RecordingBudget()
    gateway = ResilientGateway(
        inner,
        budget,
        RetryPolicy(),
        sleep=lambda _: None,
        count_input=counter,  # type: ignore[arg-type]
    )
    return gateway, budget


def test_the_reservation_uses_the_counted_input_plus_schema_and_output() -> None:
    gateway, budget = counted_gateway(StubGateway(), Counter(1_000))

    gateway.structured(**REQUEST)

    assert budget.estimates == [1_000 + 1 + 400]  # schema "{}" is 1 token, output is 400


def test_the_counter_gets_the_instructions_and_the_inputs() -> None:
    counter = Counter(10)
    gateway, _ = counted_gateway(StubGateway(), counter)

    gateway.structured(**REQUEST)

    assert counter.calls == [("x", REQUEST["inputs"])]


def test_a_counter_that_fails_falls_back_to_the_local_estimate_and_logs_no_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    inner = StubGateway()
    counter = Counter(error=RuntimeError("SECRET-MARKER from the provider"))
    gateway, budget = counted_gateway(inner, counter)

    with caplog.at_level(logging.INFO):
        result = gateway.structured(**REQUEST)

    assert result is RESULT
    assert inner.calls == 1
    assert budget.estimates == [403]  # the local estimate
    records = [r for r in caplog.records if getattr(r, "event", None) == "token_count_fallback"]
    assert len(records) == 1
    assert records[0].error_type == "RuntimeError"  # type: ignore[attr-defined]
    assert "SECRET-MARKER" not in caplog.text
    assert all("SECRET-MARKER" not in str(vars(r)) for r in caplog.records)


def test_the_counter_runs_once_even_when_the_call_is_retried() -> None:
    class FlakyOnce:
        def __init__(self) -> None:
            self.calls = 0

        def structured(self, **_: Any) -> LlmResult:
            self.calls += 1
            if self.calls == 1:
                raise busy(429)
            return RESULT

    inner = FlakyOnce()
    counter = Counter(1_000)
    gateway, budget = counted_gateway(inner, counter)

    gateway.structured(**REQUEST)

    assert inner.calls == 2
    assert len(counter.calls) == 1
    assert budget.estimates == [1_401, 1_401]


def test_a_counted_input_over_the_budget_is_too_large_and_never_sent() -> None:
    inner = StubGateway()
    # Locally this request is 403 tokens and would fit; the provider counts 5,000.
    gateway, _ = counted_gateway(inner, Counter(5_000), RecordingBudget(limit=1_000))

    with pytest.raises(LlmError) as error:
        gateway.structured(**REQUEST)

    assert error.value.code == "TOO_LARGE"
    assert inner.calls == 0


def test_without_a_counter_the_local_estimate_is_used() -> None:
    budget = RecordingBudget()
    gateway = ResilientGateway(StubGateway(), budget, RetryPolicy())  # type: ignore[arg-type]

    gateway.structured(**REQUEST)

    assert budget.estimates == [403]


# --- before_call -----------------------------------------------------------


class Stopped(Exception):
    pass


def test_before_call_runs_before_every_attempt_including_a_retry_after_its_wait() -> None:
    events: list[str] = []

    class Flaky:
        def structured(self, **_: Any) -> LlmResult:
            events.append("call")
            if events.count("call") == 1:
                raise busy(429)
            return RESULT

    gateway = ResilientGateway(
        Flaky(),  # type: ignore[arg-type]
        TokenBudget(500),
        RetryPolicy(),
        sleep=lambda _: events.append("wait"),
        before_call=lambda: events.append("check"),
    )

    gateway.structured(**REQUEST)

    assert events == ["check", "call", "wait", "check", "call"]


def test_a_before_call_that_raises_after_the_retry_wait_makes_no_further_call() -> None:
    inner = StubGateway()
    stopped = False

    def check() -> None:
        if stopped:
            raise Stopped

    def wait(_: float) -> None:
        nonlocal stopped
        stopped = True  # the user stops while the gateway waits to retry

    class Busy:
        calls = 0

        def structured(self, **_: Any) -> LlmResult:
            self.calls += 1
            raise busy(429)

    flaky = Busy()
    gateway = ResilientGateway(
        flaky,  # type: ignore[arg-type]
        TokenBudget(500),
        RetryPolicy(),
        sleep=wait,
        before_call=check,
    )

    with pytest.raises(Stopped):
        gateway.structured(**REQUEST)

    assert flaky.calls == 1
    assert inner.calls == 0


def test_a_before_call_that_raises_leaves_no_tokens_reserved() -> None:
    budget = RecordingBudget(limit=500)  # one estimate (403) fits, two would not

    def stop() -> None:
        raise Stopped

    gateway = ResilientGateway(
        StubGateway(),
        budget,
        RetryPolicy(),
        before_call=stop,  # type: ignore[arg-type]
    )

    with pytest.raises(Stopped):
        gateway.structured(**REQUEST)

    assert budget.estimates == []  # nothing was even reserved
    ok = ResilientGateway(StubGateway(), budget, RetryPolicy())  # type: ignore[arg-type]
    assert ok.structured(**REQUEST).data == RESULT.data
