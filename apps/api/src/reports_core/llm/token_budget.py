"""Token estimate and the rolling per-minute budget that protects the shared quota."""

import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from reports_core.llm.errors import LlmError
from reports_core.llm.types import ImagePart, InputPart

TOKENS_PER_PNG = 1_100
WINDOW_SECONDS = 60.0


def text_tokens(text: str) -> int:
    return math.ceil(len(text.encode("utf-8")) / 3)


def estimate_tokens(
    instructions: str,
    inputs: Sequence[InputPart],
    schema: dict[str, object],
    max_output_tokens: int,
    counted_input: int | None = None,
) -> int:
    """A character heuristic, not tiktoken: tiktoken downloads data and tests stay offline.

    `counted_input` is a count of the instructions and inputs made by the provider. It replaces
    their local estimate; the schema and the output budget are still added, because that count
    does not include the schema.
    """
    total = max_output_tokens
    total += text_tokens(json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    if counted_input is not None:
        return total + counted_input
    total += text_tokens(instructions)
    for part in inputs:
        total += TOKENS_PER_PNG if isinstance(part, ImagePart) else text_tokens(part.text)
    return total


@dataclass
class Reservation:
    """Tokens counted against the budget since `started_at`."""

    started_at: float
    tokens: int


class TokenBudget:
    """At most `limit` tokens per rolling minute. Not thread-safe: one budget, one thread."""

    def __init__(
        self,
        limit: int = 8_000,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._limit = limit
        self._clock = clock
        self._sleep = sleep
        self._reservations: list[Reservation] = []

    def acquire(self, estimate: int) -> Reservation:
        """Count `estimate` tokens now, waiting first if the last minute is too full."""
        if estimate > self._limit:
            raise LlmError("TOO_LARGE")
        while True:
            self._drop_expired()
            if self._used() + estimate <= self._limit:
                break
            oldest = self._reservations[0]
            self._sleep(oldest.started_at + WINDOW_SECONDS - self._clock())
        reservation = Reservation(self._clock(), estimate)
        self._reservations.append(reservation)
        return reservation

    def reconcile(
        self,
        reservation: Reservation,
        actual_tokens: int,
        remaining_header: int | None = None,
    ) -> None:
        """Swap the estimate for the real usage. Trust the server if it reports less left."""
        reservation.tokens = actual_tokens
        if remaining_header is None or remaining_header == -1:
            return
        ours_left = self._limit - self._used()
        if remaining_header < ours_left:
            reservation.tokens += ours_left - remaining_header

    def _drop_expired(self) -> None:
        now = self._clock()
        self._reservations = [r for r in self._reservations if r.started_at + WINDOW_SECONDS > now]

    def _used(self) -> int:
        return sum(r.tokens for r in self._reservations)
