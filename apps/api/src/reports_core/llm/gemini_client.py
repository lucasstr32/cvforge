"""One call to the Gemini Developer API.

No retries and no budget here: ResilientGateway does those.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

import httpx2
from google import genai
from google.genai import errors, types

from reports_core.llm.errors import LlmError, classify_gemini_error
from reports_core.llm.json_output import parse_json_object
from reports_core.llm.types import InputPart, LlmResult, ReasoningEffort, TextPart, Usage

if TYPE_CHECKING:
    from collections.abc import Sequence

try:
    from httpx import TransportError as _HttpxTransportError
except ImportError:  # httpx is optional: the SDK talks through httpx2 here
    _HttpxTransportError = httpx2.TransportError  # type: ignore[misc,assignment]

API_KEY_ENV = "GEMINI_API_KEY"
TIMEOUT_SECONDS = 60.0

_THINKING_LEVELS: dict[ReasoningEffort, types.ThinkingLevel] = {
    "none": types.ThinkingLevel.MINIMAL,  # Gemini 3 cannot switch thinking off
    "minimal": types.ThinkingLevel.MINIMAL,
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
}
# The model stopped on a policy decision, not because the answer was cut short.
_BLOCKED_FINISH_REASONS = {
    types.FinishReason.SAFETY,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.SPII,
    types.FinishReason.RECITATION,
    types.FinishReason.IMAGE_SAFETY,
    types.FinishReason.IMAGE_PROHIBITED_CONTENT,
}


class GeminiLlmClient:
    def __init__(
        self,
        *,
        model: str,
        api_key: str | None = None,
        timeout: float = TIMEOUT_SECONDS,
        reasoning_effort: ReasoningEffort = "low",
        http_client: httpx2.Client | None = None,
    ) -> None:
        key = api_key or os.environ.get(API_KEY_ENV)
        if not key:
            raise ValueError(f"No API key: set {API_KEY_ENV}")
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._sdk = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                httpx_client=http_client,
                timeout=int(timeout * 1000),  # the SDK counts milliseconds
                # One attempt: the SDK would otherwise retry connection errors on its own.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def __repr__(self) -> str:
        return f"GeminiLlmClient(model={self._model!r})"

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
        # `schema_name` is unused: Gemini does not name its schemas.
        config = types.GenerateContentConfig(
            system_instruction=instructions,
            response_mime_type="application/json",
            response_json_schema=schema,
            max_output_tokens=max_output_tokens,
            thinking_config=types.ThinkingConfig(
                thinking_level=_THINKING_LEVELS[reasoning_effort or self._reasoning_effort]
            ),
        )
        try:
            response = self._sdk.models.generate_content(
                model=self._model, contents=_to_contents(inputs), config=config
            )
        except errors.APIError as error:
            # Never str(error): it holds the whole reply, which can echo the prompt.
            raise classify_gemini_error(error.code, error.details) from None
        except (httpx2.TransportError, _HttpxTransportError):  # no reply to classify
            raise LlmError("AI_BUSY") from None

        usage = response.usage_metadata
        thoughts = (usage.thoughts_token_count if usage else None) or 0
        candidates_tokens = (usage.candidates_token_count if usage else None) or 0
        feedback = response.prompt_feedback
        if feedback is not None and feedback.block_reason is not None:
            raise LlmError("AI_REJECTED_CONTENT")
        if not response.candidates:
            raise LlmError("INVALID_OUTPUT", detail="no_candidates")
        candidate = response.candidates[0]
        reason = candidate.finish_reason
        if reason in _BLOCKED_FINISH_REASONS:
            raise LlmError("AI_REJECTED_CONTENT")
        if reason is not None and reason != types.FinishReason.STOP:
            detail = (
                f"finish_reason={reason.name} output_tokens={candidates_tokens} "
                f"thoughts_tokens={thoughts}"
            )
            raise LlmError("INVALID_OUTPUT", detail=detail)

        parts = candidate.content.parts if candidate.content and candidate.content.parts else []
        text = "".join(p.text for p in parts if p.text and not p.thought)
        return LlmResult(
            data=parse_json_object(text),
            usage=Usage(
                input_tokens=(usage.prompt_token_count if usage else None) or 0,
                output_tokens=candidates_tokens + thoughts,
                total_tokens=(usage.total_token_count if usage else None) or 0,
            ),
            request_id=response.response_id or "",
        )

    def count_input_tokens(self, instructions: str, inputs: list[InputPart]) -> int:
        """Tokens of the instructions and the inputs. The response schema is not counted.

        The Developer API rejects `system_instruction` on a count, so the instructions go in
        as one more text part.
        """
        contents = _to_contents([TextPart(instructions), *inputs])
        try:
            counted = self._sdk.models.count_tokens(model=self._model, contents=contents)
        except errors.APIError as error:
            raise classify_gemini_error(error.code, error.details) from None
        except (httpx2.TransportError, _HttpxTransportError):
            raise LlmError("AI_BUSY") from None
        return counted.total_tokens or 0


def _to_contents(inputs: Sequence[InputPart]) -> list[types.Content]:
    parts = [
        types.Part.from_text(text=p.text)
        if isinstance(p, TextPart)
        else types.Part.from_bytes(data=p.png, mime_type="image/png")
        for p in inputs
    ]
    return [types.Content(role="user", parts=parts)]
