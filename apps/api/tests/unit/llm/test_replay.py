"""Cassette key, ReplayLlmClient and RecordingLlmClient."""

import json
from pathlib import Path
from typing import Any

import pytest

from reports_core.llm.errors import LlmError
from reports_core.llm.replay import (
    CassetteMissingError,
    RecordingLlmClient,
    ReplayLlmClient,
    cassette_key,
)
from reports_core.llm.types import ImagePart, InputPart, LlmResult, TextPart, Usage

SCHEMA: dict[str, Any] = {"type": "object", "properties": {"name": {"type": "string"}}}
RESULT = LlmResult(
    data={"name": "Ana"},
    usage=Usage(input_tokens=10, output_tokens=5, total_tokens=15),
    request_id="resp_1",
    remaining_tokens=900,
)


def key(
    instructions: str = "Extract the name.",
    inputs: list[InputPart] | None = None,
    schema: dict[str, Any] | None = None,
    schema_name: str = "person",
) -> str:
    return cassette_key(
        instructions,
        inputs if inputs is not None else [TextPart("Ana is an engineer.")],
        schema if schema is not None else SCHEMA,
        schema_name,
    )


def ask(client: Any, **overrides: Any) -> LlmResult:
    request: dict[str, Any] = {
        "instructions": "Extract the name.",
        "inputs": [TextPart("Ana is an engineer.")],
        "schema": SCHEMA,
        "schema_name": "person",
        "max_output_tokens": 500,
    }
    result: LlmResult = client.structured(**{**request, **overrides})
    return result


class StubGateway:
    """Stands in for the real client: returns RESULT, or raises when told to."""

    def __init__(self, error: LlmError | None = None) -> None:
        self.calls = 0
        self._error = error

    def structured(self, **_: Any) -> LlmResult:
        self.calls += 1
        if self._error:
            raise self._error
        return RESULT


# --- cassette key ---------------------------------------------------------


def test_the_key_is_a_stable_sha256() -> None:
    assert key() == key()
    assert len(key()) == 64


def test_the_key_ignores_the_order_of_schema_properties() -> None:
    assert key(schema={"a": 1, "b": 2}) == key(schema={"b": 2, "a": 1})


@pytest.mark.parametrize(
    "change",
    [
        {"instructions": "Extract the surname."},
        {"inputs": [TextPart("Ben is a designer.")]},
        {"inputs": [TextPart("Ana is an engineer."), ImagePart(b"png-a")]},
        {"schema": {"type": "object"}},
        {"schema_name": "other"},
    ],
)
def test_any_change_to_the_request_changes_the_key(change: dict[str, Any]) -> None:
    assert key(**change) != key()


def test_different_images_have_different_keys() -> None:
    assert key(inputs=[ImagePart(b"png-a")]) != key(inputs=[ImagePart(b"png-b")])


# --- recording and replay -------------------------------------------------


def test_a_recorded_answer_is_replayed(tmp_path: Path) -> None:
    RecordingLlmClient(StubGateway(), tmp_path).structured(
        instructions="Extract the name.",
        inputs=[TextPart("Ana is an engineer.")],
        schema=SCHEMA,
        schema_name="person",
        max_output_tokens=500,
    )

    replayed = ask(ReplayLlmClient(tmp_path))

    assert replayed.data == RESULT.data
    assert replayed.usage == RESULT.usage
    assert replayed.request_id == RESULT.request_id


def test_recording_returns_the_real_result_unchanged(tmp_path: Path) -> None:
    assert ask(RecordingLlmClient(StubGateway(), tmp_path)) == RESULT


def test_a_cassette_holds_the_response_body_only(tmp_path: Path) -> None:
    ask(RecordingLlmClient(StubGateway(), tmp_path))

    (cassette,) = tmp_path.glob("*.json")
    assert cassette.name == f"{key()}.json"
    saved = json.loads(cassette.read_text(encoding="utf-8"))
    assert set(saved) == {"data", "usage", "request_id"}  # no headers, no remaining tokens
    assert "Ana is an engineer" not in cassette.read_text(encoding="utf-8")  # no prompt either


def test_a_failed_call_writes_no_cassette(tmp_path: Path) -> None:
    client = RecordingLlmClient(StubGateway(error=LlmError("AI_BUSY", 429)), tmp_path)
    with pytest.raises(LlmError):
        ask(client)
    assert list(tmp_path.iterdir()) == []


def test_recording_creates_the_cassette_folder(tmp_path: Path) -> None:
    folder = tmp_path / "cassettes" / "nested"
    ask(RecordingLlmClient(StubGateway(), folder))
    assert len(list(folder.glob("*.json"))) == 1


def test_a_missing_cassette_says_how_to_record_it(tmp_path: Path) -> None:
    with pytest.raises(CassetteMissingError, match="LLM_MODE=record npm run test:live"):
        ask(ReplayLlmClient(tmp_path))


# --- error injection ------------------------------------------------------


def test_injected_errors_are_raised_in_order_and_then_replay_resumes(tmp_path: Path) -> None:
    ask(RecordingLlmClient(StubGateway(), tmp_path))
    client = ReplayLlmClient(tmp_path)
    client.inject_error(LlmError("AI_BUSY", 429, retry_after=2.0))
    client.inject_error(LlmError("AI_BUSY", 503))

    with pytest.raises(LlmError) as first:
        ask(client)
    with pytest.raises(LlmError) as second:
        ask(client)
    third = ask(client)

    assert (first.value.status, first.value.retry_after) == (429, 2.0)
    assert second.value.status == 503
    assert third.data == RESULT.data
    assert client.calls == 3
