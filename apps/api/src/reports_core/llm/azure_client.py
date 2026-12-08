"""One call to the Azure OpenAI Responses API.

No retries and no budget here: ResilientGateway does those.
"""

from __future__ import annotations

import base64
import json
import os
from typing import TYPE_CHECKING, Any

import openai

from reports_core.llm.errors import LlmError, classify_http_error
from reports_core.llm.types import InputPart, LlmResult, ReasoningEffort, TextPart, Usage

if TYPE_CHECKING:
    import httpx2
    from openai.types.responses import (
        ResponseInputImageParam,
        ResponseInputParam,
        ResponseInputTextParam,
        ResponseTextConfigParam,
    )
    from openai.types.shared_params import Reasoning

API_KEY_ENV = "AZURE_OPENAI_API_KEY"
TIMEOUT_SECONDS = 60.0


class AzureLlmClient:
    def __init__(
        self,
        *,
        endpoint: str,
        deployment: str,
        api_key: str | None = None,
        timeout: float = TIMEOUT_SECONDS,
        reasoning_effort: ReasoningEffort = "low",
        http_client: httpx2.Client | None = None,
    ) -> None:
        key = api_key or os.environ.get(API_KEY_ENV)
        if not key:
            raise ValueError(f"No API key: set {API_KEY_ENV}")
        self._deployment = deployment
        self._reasoning_effort = reasoning_effort
        # The plain OpenAI client with Azure's v1 URL. SDK retries are off: one call per request.
        self._sdk = openai.OpenAI(
            api_key=key,
            base_url=f"{endpoint.rstrip('/')}/openai/v1/",
            max_retries=0,
            timeout=timeout,
            http_client=http_client,
        )

    def __repr__(self) -> str:
        return f"AzureLlmClient(deployment={self._deployment!r})"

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
        # Typed variables, so mypy checks the request shape against the SDK's own types.
        api_input: ResponseInputParam = [
            {"role": "user", "content": [_to_api_part(p) for p in inputs]}
        ]
        text_config: ResponseTextConfigParam = {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "schema": schema,
                "strict": True,
            }
        }
        reasoning: Reasoning = {"effort": reasoning_effort or self._reasoning_effort}
        try:
            raw = self._sdk.responses.with_raw_response.create(
                model=self._deployment,
                instructions=instructions,
                input=api_input,
                text=text_config,
                max_output_tokens=max_output_tokens,
                store=False,
                reasoning=reasoning,
            )
        except openai.APIStatusError as error:
            headers = error.response.headers
            raise classify_http_error(error.status_code, headers, error.code) from None
        except openai.APIConnectionError:  # includes timeouts: there is no reply to classify
            raise LlmError("AI_BUSY") from None

        response = raw.parse()
        if response.status != "completed":
            reason = response.incomplete_details.reason if response.incomplete_details else None
            if reason == "content_filter":
                raise LlmError("AI_REJECTED_CONTENT")
            usage = response.usage
            detail = (
                f"status={response.status} reason={reason} "
                f"output_tokens={usage.output_tokens if usage else 0}"
            )
            details = getattr(usage, "output_tokens_details", None)
            reasoning_tokens = getattr(details, "reasoning_tokens", None)
            if reasoning_tokens is not None:
                detail += f" reasoning_tokens={reasoning_tokens}"
            raise LlmError("INVALID_OUTPUT", detail=detail)

        data = _parse_json_object(_output_text(response))
        usage = response.usage
        return LlmResult(
            data=data,
            usage=Usage(
                input_tokens=usage.input_tokens if usage else 0,
                output_tokens=usage.output_tokens if usage else 0,
                total_tokens=usage.total_tokens if usage else 0,
            ),
            request_id=response.id,
            remaining_tokens=_remaining_tokens(raw.headers.get("x-ratelimit-remaining-tokens")),
        )


def _to_api_part(part: InputPart) -> ResponseInputTextParam | ResponseInputImageParam:
    if isinstance(part, TextPart):
        return {"type": "input_text", "text": part.text}
    encoded = base64.b64encode(part.png).decode("ascii")
    image_url = f"data:image/png;base64,{encoded}"
    return {"type": "input_image", "image_url": image_url, "detail": "high"}


def _output_text(response: Any) -> str:
    """The text of the answer. A refusal is a content part of its own, so `output_text` is empty."""
    texts: list[str] = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            if part.type == "refusal":
                raise LlmError("AI_REJECTED_CONTENT")
            if part.type == "output_text":
                texts.append(part.text)
    return "".join(texts)


def _parse_json_object(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise LlmError("INVALID_OUTPUT") from None
    if not isinstance(data, dict):
        raise LlmError("INVALID_OUTPUT")
    return data


def _remaining_tokens(header: str | None) -> int | None:
    """`-1` means the server does not report a limit."""
    try:
        value = int(header) if header is not None else None
    except ValueError:
        return None
    return value if value is not None and value >= 0 else None
