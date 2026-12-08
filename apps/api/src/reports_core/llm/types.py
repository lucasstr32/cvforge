"""Input parts a caller can send to the model."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol

ReasoningEffort = Literal["none", "minimal", "low", "medium", "high"]


@dataclass(frozen=True)
class TextPart:
    text: str


@dataclass(frozen=True)
class ImagePart:
    """A PNG image, as raw bytes."""

    png: bytes


InputPart = TextPart | ImagePart


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class LlmResult:
    data: dict[str, Any]
    usage: Usage
    request_id: str
    # Tokens the server says are left this minute, from `x-ratelimit-remaining-tokens`.
    # The token budget uses it to correct itself. None when the header is absent or -1.
    remaining_tokens: int | None = None


class LlmGateway(Protocol):
    """What callers depend on. Every client and the resilient wrapper satisfy it."""

    def structured(
        self,
        *,
        instructions: str,
        inputs: list[InputPart],
        schema: dict[str, Any],
        schema_name: str,
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None = None,  # None: the client's default
    ) -> LlmResult: ...
