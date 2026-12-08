"""GeminiLlmClient against a fake HTTP server. No network, no real key."""

import base64
import json
import re
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from reports_core.llm.errors import LlmError
from reports_core.llm.gemini_client import GeminiLlmClient
from reports_core.llm.types import ImagePart, TextPart

FAKE_KEY = "fake-key-for-tests"
SECRET_MESSAGE = "echo of the candidate CV: Ana Perez"
SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}},
    "required": ["name"],
    "additionalProperties": False,
}
PNG = b"\x89PNG\r\n\x1a\nfake"

Handler = Callable[[httpx2.Request], httpx2.Response]


def response_body(
    text: str = '{"name": "Ana"}',
    *,
    finish_reason: str | None = "STOP",
    parts: list[dict[str, Any]] | None = None,
    prompt_feedback: dict[str, Any] | None = None,
    candidates: bool = True,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "usageMetadata": {
            "promptTokenCount": 10,
            "candidatesTokenCount": 5,
            "thoughtsTokenCount": 2,
            "totalTokenCount": 17,
        },
        "responseId": "resp_1",
        "modelVersion": "gemini-test",
    }
    if candidates:
        content = {"role": "model", "parts": parts if parts is not None else [{"text": text}]}
        candidate: dict[str, Any] = {"content": content}
        if finish_reason:
            candidate["finishReason"] = finish_reason
        body["candidates"] = [candidate]
    if prompt_feedback:
        body["promptFeedback"] = prompt_feedback
    return body


def wire(request: httpx2.Request) -> Any:
    """The JSON body, with keys in camelCase: the SDK mixes snake_case and camelCase."""

    def camel(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                re.sub(r"_(\w)", lambda m: m.group(1).upper(), k): camel(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [camel(v) for v in value]
        return value

    return camel(json.loads(request.content))


def error_body(code: int, status: str, details: list[dict[str, Any]] | None = None) -> dict:
    error = {"code": code, "message": SECRET_MESSAGE, "status": status}
    return {"error": {**error, "details": details or []}}


def quota(quota_id: str, retry_delay: str = "37s") -> list[dict[str, Any]]:
    violation = {"quotaMetric": "generativelanguage.googleapis.com/x", "quotaId": quota_id}
    return [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [violation]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay},
    ]


def make_client(handler: Handler, **kwargs: Any) -> GeminiLlmClient:
    return GeminiLlmClient(
        model="gemini-test",
        api_key=FAKE_KEY,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        **kwargs,
    )


def call(client: GeminiLlmClient, inputs: list[TextPart | ImagePart] | None = None) -> Any:
    return client.structured(
        instructions="Extract the name.",
        inputs=inputs if inputs is not None else [TextPart("Ana is an engineer.")],
        schema=SCHEMA,
        schema_name="person",
        max_output_tokens=500,
    )


def reply(status_code: int = 200, **kwargs: Any) -> Handler:
    return lambda request: httpx2.Response(status_code, **kwargs)


def recording(status_code: int = 200, **kwargs: Any) -> tuple[Handler, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(status_code, **kwargs)

    return handler, seen


# --- request shape --------------------------------------------------------


def test_request_asks_for_a_structured_response_with_the_schema_and_limits() -> None:
    handler, seen = recording(json=response_body())

    call(make_client(handler))

    (request,) = seen
    assert request.url.path.endswith("/models/gemini-test:generateContent")
    body = wire(request)
    assert body["systemInstruction"]["parts"] == [{"text": "Extract the name."}]
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == SCHEMA
    assert config["maxOutputTokens"] == 500
    assert config["thinkingConfig"] == {"thinkingLevel": "LOW"}


def test_request_sends_text_and_png_parts_in_order() -> None:
    handler, seen = recording(json=response_body())

    call(make_client(handler), [TextPart("hello"), ImagePart(PNG)])

    (content,) = wire(seen[0])["contents"]
    assert content["role"] == "user"
    text_part, image_part = content["parts"]
    assert text_part == {"text": "hello"}
    assert image_part["inlineData"]["mimeType"] == "image/png"
    assert base64.b64decode(image_part["inlineData"]["data"]) == PNG


@pytest.mark.parametrize(
    ("effort", "level"),
    [
        ("none", "MINIMAL"),
        ("minimal", "MINIMAL"),
        ("low", "LOW"),
        ("medium", "MEDIUM"),
        ("high", "HIGH"),
    ],
)
def test_the_effort_maps_to_a_thinking_level(effort: str, level: str) -> None:
    handler, seen = recording(json=response_body())
    call(make_client(handler, reasoning_effort=effort))
    assert wire(seen[0])["generationConfig"]["thinkingConfig"] == {"thinkingLevel": level}


def test_a_per_call_effort_overrides_the_client_default() -> None:
    handler, seen = recording(json=response_body())
    make_client(handler).structured(
        instructions="x",
        inputs=[TextPart("y")],
        schema=SCHEMA,
        schema_name="person",
        max_output_tokens=500,
        reasoning_effort="high",
    )
    assert wire(seen[0])["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}


def test_the_key_travels_in_a_header_only() -> None:
    handler, seen = recording(json=response_body())
    call(make_client(handler))
    (request,) = seen
    assert request.headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in str(request.url)
    assert FAKE_KEY.encode() not in request.content


# --- parsing a good reply -------------------------------------------------


def test_a_reply_returns_the_parsed_json_usage_and_id() -> None:
    result = call(make_client(reply(json=response_body())))

    assert result.data == {"name": "Ana"}
    # Thinking tokens are billed as output.
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 7)
    assert result.usage.total_tokens == 17
    assert result.request_id == "resp_1"
    assert result.remaining_tokens is None


def test_thought_parts_are_not_part_of_the_answer() -> None:
    parts = [
        {"text": "I should answer with {not json", "thought": True},
        {"text": '{"name": '},
        {"text": '"Ana"}'},
    ]
    result = call(make_client(reply(json=response_body(parts=parts))))
    assert result.data == {"name": "Ana"}


def test_missing_usage_counts_as_zero() -> None:
    body = response_body()
    del body["usageMetadata"]
    del body["responseId"]
    result = call(make_client(reply(json=body)))
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.total_tokens) == (
        0,
        0,
        0,
    )
    assert result.request_id == ""


# --- replies that are not usable -----------------------------------------


@pytest.mark.parametrize("text", ["not json", "", '["a", "list"]', '"a string"'])
def test_output_that_is_not_a_json_object_is_invalid_output(text: str) -> None:
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=response_body(text=text))))
    assert error.value.code == "INVALID_OUTPUT"


def test_running_out_of_tokens_is_invalid_output_with_the_reason() -> None:
    body = response_body(text='{"name": "An', finish_reason="MAX_TOKENS")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.code == "INVALID_OUTPUT"
    assert error.value.detail == "finish_reason=MAX_TOKENS output_tokens=5 thoughts_tokens=2"


def test_another_unfinished_reason_is_invalid_output() -> None:
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=response_body(finish_reason="OTHER"))))
    assert error.value.code == "INVALID_OUTPUT"
    assert "finish_reason=OTHER" in str(error.value.detail)


@pytest.mark.parametrize(
    "reason", ["SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"]
)
def test_a_blocked_finish_reason_is_rejected_content(reason: str) -> None:
    body = response_body(text="", finish_reason=reason)
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.code == "AI_REJECTED_CONTENT"


def test_a_blocked_prompt_is_rejected_content() -> None:
    body = response_body(candidates=False, prompt_feedback={"blockReason": "SAFETY"})
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.code == "AI_REJECTED_CONTENT"


def test_a_reply_without_candidates_or_a_block_is_invalid_output() -> None:
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=response_body(candidates=False))))
    assert error.value.code == "INVALID_OUTPUT"


# --- HTTP errors ----------------------------------------------------------


def test_a_per_minute_429_is_busy_with_the_servers_delay_and_is_not_retried() -> None:
    quota_id = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    body = error_body(429, "RESOURCE_EXHAUSTED", quota(quota_id))
    handler, seen = recording(429, json=body)

    with pytest.raises(LlmError) as error:
        call(make_client(handler))

    assert (error.value.code, error.value.status, error.value.retry_after) == (
        "AI_BUSY",
        429,
        37.0,
    )
    assert len(seen) == 1


def test_a_per_day_429_is_the_daily_limit() -> None:
    quota_id = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    body = error_body(429, "RESOURCE_EXHAUSTED", quota(quota_id))
    with pytest.raises(LlmError) as error:
        call(make_client(reply(429, json=body)))
    assert (error.value.code, error.value.status) == ("AI_DAILY_LIMIT", 429)


def test_403_is_unavailable() -> None:
    body = error_body(403, "PERMISSION_DENIED")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(403, json=body)))
    assert error.value.code == "AI_UNAVAILABLE"


def test_an_invalid_key_is_unavailable() -> None:
    info = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}
    body = error_body(400, "INVALID_ARGUMENT", [info])
    with pytest.raises(LlmError) as error:
        call(make_client(reply(400, json=body)))
    assert error.value.code == "AI_UNAVAILABLE"


def test_any_other_400_is_internal_with_status_words_only() -> None:
    body = error_body(400, "INVALID_ARGUMENT")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(400, json=body)))
    assert error.value.code == "INTERNAL"
    assert error.value.detail == "http=400 status=INVALID_ARGUMENT"


def test_500_is_busy() -> None:
    body = error_body(500, "INTERNAL")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(500, json=body)))
    assert (error.value.code, error.value.status) == ("AI_BUSY", 500)


def test_a_timeout_is_busy_and_makes_one_request() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(LlmError) as error:
        call(make_client(handler))
    assert (error.value.code, error.value.status) == ("AI_BUSY", None)
    assert len(seen) == 1  # the SDK's own retries are off


def test_a_connection_failure_is_busy_and_makes_one_request() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        raise httpx2.ConnectError("reset", request=request)

    with pytest.raises(LlmError) as error:
        call(make_client(handler))
    assert error.value.code == "AI_BUSY"
    assert len(seen) == 1


# --- secrets --------------------------------------------------------------


def test_repr_shows_the_model_and_not_the_key() -> None:
    client = make_client(reply(json=response_body()))
    assert "gemini-test" in repr(client)
    assert FAKE_KEY not in repr(client)
    assert FAKE_KEY not in str(client)


def test_an_error_carries_neither_the_key_nor_the_servers_message() -> None:
    body = error_body(400, "INVALID_ARGUMENT")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(400, json=body)))
    for text in (str(error.value), repr(error.value), str(error.value.detail)):
        assert FAKE_KEY not in text
        assert SECRET_MESSAGE not in text
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_a_missing_key_fails_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiLlmClient(model="gemini-test")


def test_the_key_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "key-from-env")
    handler, seen = recording(json=response_body())
    client = GeminiLlmClient(
        model="gemini-test",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )
    call(client)
    assert seen[0].headers["x-goog-api-key"] == "key-from-env"


# --- counting -------------------------------------------------------------


def test_count_input_tokens_counts_the_instructions_and_the_inputs() -> None:
    handler, seen = recording(json={"totalTokens": 42})

    total = make_client(handler).count_input_tokens(
        "Extract the name.", [TextPart("Ana"), ImagePart(PNG)]
    )

    assert total == 42
    (request,) = seen
    assert request.url.path.endswith("/models/gemini-test:countTokens")
    body = wire(request)
    parts = [p for content in _contents(body) for p in content["parts"]]
    assert parts[0] == {"text": "Extract the name."}
    assert parts[1] == {"text": "Ana"}
    assert parts[2]["inlineData"]["mimeType"] == "image/png"
    assert "systemInstruction" not in json.dumps(body)  # the Developer API rejects it


def _contents(body: dict[str, Any]) -> list[dict[str, Any]]:
    # The SDK may nest the request under "generateContentRequest".
    return body.get("contents") or body["generateContentRequest"]["contents"]


def test_count_input_tokens_maps_errors_like_structured() -> None:
    body = error_body(429, "RESOURCE_EXHAUSTED", quota("GenerateRequestsPerDayPerProjectPerModel"))
    with pytest.raises(LlmError) as error:
        make_client(reply(429, json=body)).count_input_tokens("x", [TextPart("y")])
    assert error.value.code == "AI_DAILY_LIMIT"
