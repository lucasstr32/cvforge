"""AzureLlmClient against a fake HTTP server. No network, no real key."""

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from reports_core.llm.azure_client import AzureLlmClient
from reports_core.llm.errors import LlmError
from reports_core.llm.types import ImagePart, TextPart

FAKE_KEY = "fake-key-for-tests"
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
    status: str = "completed",
    content: list[dict[str, Any]] | None = None,
    incomplete_reason: str | None = None,
    reasoning_tokens: int | None = None,
) -> dict[str, Any]:
    parts = content if content is not None else [{"type": "output_text", "text": text}]
    return {
        "id": "resp_123",
        "object": "response",
        "created_at": 0,
        "model": "test-deployment",
        "status": status,
        "incomplete_details": {"reason": incomplete_reason} if incomplete_reason else None,
        "output": [{"type": "message", "id": "msg_1", "role": "assistant", "content": parts}],
        "usage": {
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            **(
                {
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": reasoning_tokens},
                }
                if reasoning_tokens is not None
                else {}
            ),
        },
    }


def make_client(handler: Handler) -> AzureLlmClient:
    return AzureLlmClient(
        endpoint="https://example.test",
        deployment="test-deployment",
        api_key=FAKE_KEY,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def call(client: AzureLlmClient, inputs: list[TextPart | ImagePart] | None = None) -> Any:
    return client.structured(
        instructions="Extract the name.",
        inputs=inputs if inputs is not None else [TextPart("Ana is an engineer.")],
        schema=SCHEMA,
        schema_name="person",
        max_output_tokens=500,
    )


def reply(status_code: int = 200, **kwargs: Any) -> Handler:
    return lambda request: httpx2.Response(status_code, **kwargs)


# --- request shape --------------------------------------------------------


def test_request_asks_for_a_strict_stateless_low_effort_structured_response() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=response_body())

    call(make_client(handler), [TextPart("Ana is an engineer."), ImagePart(PNG)])

    (request,) = seen
    assert request.url.path == "/openai/v1/responses"
    body = json.loads(request.content)
    assert body["model"] == "test-deployment"
    assert body["store"] is False
    assert body["reasoning"] == {"effort": "low"}
    assert body["max_output_tokens"] == 500
    assert body["instructions"] == "Extract the name."
    assert body["text"]["format"] == {
        "type": "json_schema",
        "name": "person",
        "schema": SCHEMA,
        "strict": True,
    }
    assert "temperature" not in body  # reasoning models reject it


def test_request_sends_text_and_png_parts_in_order() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=response_body())

    call(make_client(handler), [TextPart("hello"), ImagePart(PNG)])

    (message,) = json.loads(seen[0].content)["input"]
    assert message["role"] == "user"
    text_part, image_part = message["content"]
    assert text_part == {"type": "input_text", "text": "hello"}
    assert image_part["type"] == "input_image"
    assert image_part["detail"] == "high"
    assert image_part["image_url"] == "data:image/png;base64," + base64.b64encode(PNG).decode()


# --- parsing a good reply -------------------------------------------------


def test_a_completed_reply_returns_the_parsed_json_usage_and_ids() -> None:
    headers = {"x-ratelimit-remaining-tokens": "4200"}
    client = make_client(reply(json=response_body(), headers=headers))

    result = call(client)

    assert result.data == {"name": "Ana"}
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 5)
    assert result.usage.total_tokens == 15
    assert result.request_id == "resp_123"
    assert result.remaining_tokens == 4200


@pytest.mark.parametrize("header", [None, "-1", "not a number"])
def test_remaining_tokens_is_none_when_the_header_is_missing_or_unusable(
    header: str | None,
) -> None:
    headers = {"x-ratelimit-remaining-tokens": header} if header else {}
    result = call(make_client(reply(json=response_body(), headers=headers)))
    assert result.remaining_tokens is None


# --- replies that are not usable -----------------------------------------


def test_a_refusal_is_rejected_content() -> None:
    content = [{"type": "refusal", "refusal": "I cannot help with that."}]
    client = make_client(reply(json=response_body(content=content)))
    with pytest.raises(LlmError) as error:
        call(client)
    assert error.value.code == "AI_REJECTED_CONTENT"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [("max_output_tokens", "INVALID_OUTPUT"), ("content_filter", "AI_REJECTED_CONTENT")],
)
def test_an_incomplete_reply_is_classified_by_its_reason(reason: str, expected: str) -> None:
    body = response_body(text="", status="incomplete", incomplete_reason=reason)
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.code == expected


def test_an_incomplete_reply_carries_a_safe_detail() -> None:
    body = response_body(text="", status="incomplete", incomplete_reason="max_output_tokens")
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.detail == "status=incomplete reason=max_output_tokens output_tokens=5"
    assert "max_output_tokens" in str(error.value)


def test_the_detail_includes_reasoning_tokens_when_reported() -> None:
    body = response_body(
        text="", status="incomplete", incomplete_reason="max_output_tokens", reasoning_tokens=4
    )
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=body)))
    assert error.value.detail == (
        "status=incomplete reason=max_output_tokens output_tokens=5 reasoning_tokens=4"
    )


def test_a_failed_reply_is_invalid_output() -> None:
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=response_body(text="", status="failed"))))
    assert error.value.code == "INVALID_OUTPUT"


@pytest.mark.parametrize("text", ["not json", "", '["a", "list"]', '"a string"'])
def test_output_that_is_not_a_json_object_is_invalid_output(text: str) -> None:
    with pytest.raises(LlmError) as error:
        call(make_client(reply(json=response_body(text=text))))
    assert error.value.code == "INVALID_OUTPUT"


# --- HTTP errors ----------------------------------------------------------


def test_429_is_busy_and_keeps_retry_after() -> None:
    body = {"error": {"message": "slow down"}}
    client = make_client(reply(429, json=body, headers={"retry-after": "7"}))
    with pytest.raises(LlmError) as error:
        call(client)
    assert (error.value.code, error.value.status, error.value.retry_after) == ("AI_BUSY", 429, 7.0)


def test_401_is_unavailable() -> None:
    client = make_client(reply(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(LlmError) as error:
        call(client)
    assert error.value.code == "AI_UNAVAILABLE"


def test_400_content_filter_is_rejected_content() -> None:
    body = {"error": {"code": "content_filter", "message": "filtered"}}
    with pytest.raises(LlmError) as error:
        call(make_client(reply(400, json=body)))
    assert error.value.code == "AI_REJECTED_CONTENT"


def test_any_other_400_is_internal() -> None:
    body = {"error": {"code": "invalid_json_schema", "message": "bad schema"}}
    with pytest.raises(LlmError) as error:
        call(make_client(reply(400, json=body)))
    assert error.value.code == "INTERNAL"


def test_a_connection_failure_is_busy_without_a_status() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection reset", request=request)

    with pytest.raises(LlmError) as error:
        call(make_client(handler))
    assert (error.value.code, error.value.status) == ("AI_BUSY", None)


def test_the_client_makes_exactly_one_call_because_retries_belong_to_the_gateway() -> None:
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(503, json={"error": {"message": "down"}})

    with pytest.raises(LlmError):
        call(make_client(handler))
    assert len(calls) == 1


# --- secrets --------------------------------------------------------------


def test_repr_does_not_show_the_key() -> None:
    client = make_client(reply(json=response_body()))
    assert FAKE_KEY not in repr(client)
    assert FAKE_KEY not in str(client)


def test_an_error_does_not_carry_the_key() -> None:
    client = make_client(reply(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(LlmError) as error:
        call(client)
    assert FAKE_KEY not in str(error.value)
    assert FAKE_KEY not in repr(error.value)


def test_a_missing_key_fails_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="API key"):
        AzureLlmClient(endpoint="https://example.test", deployment="d")


def test_the_reasoning_effort_is_sent_as_configured() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=response_body())

    client = AzureLlmClient(
        endpoint="https://example.test",
        deployment="test-deployment",
        api_key=FAKE_KEY,
        reasoning_effort="minimal",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )
    call(client)
    assert json.loads(seen[0].content)["reasoning"] == {"effort": "minimal"}


def test_a_per_call_effort_overrides_the_client_default() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=response_body())

    client = make_client(handler)  # the default effort is low
    client.structured(
        instructions="x",
        inputs=[TextPart("y")],
        schema=SCHEMA,
        schema_name="person",
        max_output_tokens=500,
        reasoning_effort="none",
    )
    assert json.loads(seen[0].content)["reasoning"] == {"effort": "none"}
