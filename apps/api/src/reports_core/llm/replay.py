"""Record and replay model answers, so tests and CI never reach the network.

A cassette is a JSON file named after the request's key. It holds the response body only: no
headers, no key, no prompt.
"""

import hashlib
import json
from collections import deque
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from reports_core.llm.errors import LlmError
from reports_core.llm.types import (
    ImagePart,
    InputPart,
    LlmGateway,
    LlmResult,
    ReasoningEffort,
    Usage,
)


class CassetteMissingError(RuntimeError):
    """A test asked something never recorded. A test setup problem, not an LlmError."""


def cassette_key(
    instructions: str,
    inputs: Sequence[InputPart],
    schema: dict[str, Any],
    schema_name: str,
) -> str:
    """SHA-256 of the canonical request. `max_output_tokens` is left out on purpose: changing the
    limit does not change the answer worth replaying."""
    request = {
        "instructions": instructions,
        "inputs": [_canonical_part(part) for part in inputs],
        "schema": schema,
        "schema_name": schema_name,
    }
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _canonical_part(part: InputPart) -> dict[str, str]:
    if isinstance(part, ImagePart):
        return {"png_sha256": hashlib.sha256(part.png).hexdigest()}
    return {"text": part.text}


class ReplayLlmClient:
    """Answers from cassettes. It can also raise errors you inject, to test the retry code."""

    def __init__(self, cassette_dir: Path) -> None:
        self._dir = cassette_dir
        self._errors: deque[LlmError] = deque()
        self.calls = 0

    def inject_error(self, error: LlmError) -> None:
        """The next call raises `error`. Errors are raised in the order they were injected."""
        self._errors.append(error)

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
        self.calls += 1
        if self._errors:
            raise self._errors.popleft()
        key = cassette_key(instructions, inputs, schema, schema_name)
        path = self._dir / f"{key}.json"
        if not path.exists():
            raise CassetteMissingError(
                f"No cassette {key[:12]} in {self._dir}; "
                "record it with `LLM_MODE=record npm run test:live` (never set record in .env)."
            )
        saved = json.loads(path.read_text(encoding="utf-8"))
        return LlmResult(
            data=saved["data"],
            usage=Usage(**saved["usage"]),
            request_id=saved["request_id"],
        )


class RecordingLlmClient:
    """Wraps a real client and saves each successful answer as a cassette."""

    def __init__(self, inner: LlmGateway, cassette_dir: Path) -> None:
        self._inner = inner
        self._dir = cassette_dir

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
        result = self._inner.structured(
            instructions=instructions,
            inputs=inputs,
            schema=schema,
            schema_name=schema_name,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
        )
        body = {
            "data": result.data,
            "usage": {
                "input_tokens": result.usage.input_tokens,
                "output_tokens": result.usage.output_tokens,
                "total_tokens": result.usage.total_tokens,
            },
            "request_id": result.request_id,
        }
        self._dir.mkdir(parents=True, exist_ok=True)
        key = cassette_key(instructions, inputs, schema, schema_name)
        text = json.dumps(body, indent=2, ensure_ascii=False, sort_keys=True)
        (self._dir / f"{key}.json").write_text(text + "\n", encoding="utf-8")
        return result
