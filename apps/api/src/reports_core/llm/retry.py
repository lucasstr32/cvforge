"""When to retry a failed model call and how long to wait (doc 06, Retries)."""

import random
from collections.abc import Callable

from reports_core.llm.errors import LlmError

MAX_ATTEMPTS_429 = 6
MAX_ATTEMPTS_OTHER = 4  # 5xx, connection errors and timeouts
MAX_DELAY = 60.0  # never block a worker longer; longer waits go back to the job queue


class RetryPolicy:
    def __init__(self, rng: Callable[[], float] = random.random) -> None:
        self._rng = rng

    def delay(self, error: LlmError, attempt: int) -> float | None:
        """Seconds to wait before the next call, or None to stop.

        `attempt` is how many calls have failed so far (1 after the first failure).
        """
        if error.code != "AI_BUSY":
            return None
        max_attempts = MAX_ATTEMPTS_429 if error.status == 429 else MAX_ATTEMPTS_OTHER
        if attempt >= max_attempts:
            return None
        if error.retry_after is not None:
            return error.retry_after if error.retry_after <= MAX_DELAY else None
        return self._rng() * min(MAX_DELAY, 2.0**attempt)  # full jitter
