"""The gateway callers use: any single-call client plus the token budget and the retries."""

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from reports_core.llm.azure_client import AzureLlmClient
from reports_core.llm.config import DEFAULT_CASSETTE_DIR, LlmSettings
from reports_core.llm.errors import LlmError
from reports_core.llm.replay import RecordingLlmClient, ReplayLlmClient
from reports_core.llm.retry import RetryPolicy
from reports_core.llm.token_budget import TokenBudget, estimate_tokens
from reports_core.llm.types import InputPart, LlmGateway, LlmResult, ReasoningEffort

logger = logging.getLogger(__name__)


class ResilientGateway:
    def __init__(
        self,
        inner: LlmGateway,
        budget: TokenBudget,
        policy: RetryPolicy,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inner = inner
        self._budget = budget
        self._policy = policy
        self._sleep = sleep

    def structured(
        self,
        *,
        instructions: str,
        inputs: list[InputPart],
        schema: dict[str, Any],
        schema_name: str,
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> LlmResult:
        estimate = estimate_tokens(instructions, inputs, schema, max_output_tokens)
        attempt = 0
        while True:
            reservation = self._budget.acquire(estimate)  # raises TOO_LARGE before any call
            started = time.perf_counter()
            try:
                result = self._inner.structured(
                    instructions=instructions,
                    inputs=inputs,
                    schema=schema,
                    schema_name=schema_name,
                    max_output_tokens=max_output_tokens,
                    reasoning_effort=reasoning_effort,
                )
            except LlmError as error:
                # A failed call has no usage to report, so give its tokens back.
                self._budget.reconcile(reservation, actual_tokens=0)
                attempt += 1
                delay = self._policy.delay(error, attempt)
                if delay is None:
                    raise
                self._sleep(delay)
                continue
            self._budget.reconcile(
                reservation,
                actual_tokens=result.usage.total_tokens,
                remaining_header=result.remaining_tokens,
            )
            # Numbers only: the answer and the prompt can hold a candidate's data.
            logger.info(
                "llm_call",
                extra={
                    "event": "llm_call",
                    "tokens": result.usage.total_tokens,
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
            return result


def make_gateway(settings: LlmSettings) -> LlmGateway:
    """Replay unless `LLM_MODE` is `live` or `record`. Both refuse to start without an endpoint,
    a deployment and a key, so a half-configured run fails here and not on the first call.
    `record` is live plus saving every answer as a cassette, and it needs an explicit cassette
    folder: `LLM_MODE=record` left in an env file must not quietly save an app or real-CV run
    into the committable synthetic folder."""
    if settings.mode == "replay":
        # No budget or retries: there is no quota to protect, and a wait would only slow tests.
        return ReplayLlmClient(settings.cassette_dir or Path(DEFAULT_CASSETTE_DIR))
    if settings.mode == "record" and settings.cassette_dir is None:
        raise ValueError("LLM_MODE=record needs an explicit cassette folder (LLM_CASSETTE_DIR)")
    if not settings.endpoint or not settings.deployment:
        raise ValueError(
            f"LLM_MODE={settings.mode} needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT"
        )
    client = AzureLlmClient(
        endpoint=settings.endpoint,
        deployment=settings.deployment,
        reasoning_effort=settings.reasoning_effort,
    )
    live = ResilientGateway(client, TokenBudget(settings.tpm_budget), RetryPolicy())
    if settings.mode == "record" and settings.cassette_dir is not None:
        return RecordingLlmClient(live, settings.cassette_dir)
    return live
