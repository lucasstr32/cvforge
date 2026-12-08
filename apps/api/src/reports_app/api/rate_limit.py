"""A per-user sliding-window limit, kept in memory.

One limiter counts one kind of request, so each route group gets its own. The counts live in
this process, which is right for one API replica. With more replicas each would count on its
own, and Redis would be the shared store (doc 03).
"""

import math
import time
from collections import deque
from collections.abc import Callable
from threading import Lock

from reports_app.errors import rate_limited


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._lock = Lock()  # the routes are sync, so FastAPI runs them in threads
        # key -> (time, cost) of each accepted request, oldest first. A key is stored only while
        # it has a request in the window: every stored deque is non-empty.
        self._events: dict[str, deque[tuple[float, int]]] = {}
        self._swept_at = clock()

    def check(self, key: str, cost: int = 1) -> None:
        """Records the request, or raises RATE_LIMITED. A refused request records nothing."""
        with self._lock:
            now = self._clock()
            self._drop_idle_keys(now)
            events = self._events.pop(key, deque())
            while events and events[0][0] <= now - self._window:
                events.popleft()
            used = sum(c for _, c in events)
            accepted = used + cost <= self._limit
            if accepted:
                events.append((now, cost))
            if events:
                self._events[key] = events  # put back only if a request is still in the window
            if accepted:
                return
            raise rate_limited(self._retry_after(events, used + cost - self._limit, now))

    def _drop_idle_keys(self, now: float) -> None:
        """Once per window, forgets the keys nobody asked for again (a one-off email). A key goes
        only when its newest request is outside the window: its next check would prune all of
        them anyway, so the decision is the same. Called with the lock held."""
        if now - self._swept_at < self._window:
            return
        self._swept_at = now
        idle = [key for key, events in self._events.items() if events[-1][0] <= now - self._window]
        for key in idle:
            del self._events[key]

    def _retry_after(self, events: deque[tuple[float, int]], excess: int, now: float) -> int:
        """Seconds until enough old requests leave the window to make room for `excess`."""
        freed = 0
        for at, cost in events:
            freed += cost
            if freed >= excess:
                return max(1, math.ceil(at + self._window - now))
        return self._window  # the request alone is over the limit: it never fits
