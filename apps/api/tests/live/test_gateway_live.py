"""Live smoke test for the model gateway: strict structured outputs and image input
work on the real deployment. The developer runs it from the repo root:

    npm run test:live

That loads the git-ignored root .env for this one process only (uv run --env-file). It
needs LLM_MODE=live, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT and the API key.
The input is a generated solid-red square, so no real data is sent.
"""

import struct
import zlib

import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.llm.types import ImagePart, TextPart

pytestmark = pytest.mark.live


def solid_png(red: int, green: int, blue: int, size: int = 64) -> bytes:
    """A valid RGB PNG of one colour, built with the standard library only."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB
    row = b"\x00" + bytes([red, green, blue]) * size  # filter type 0, then the pixels
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * size))
        + chunk(b"IEND", b"")
    )


def test_structured_output_with_image_input() -> None:
    settings = LlmSettings.from_env()
    if settings.mode != "live":
        pytest.fail("Set LLM_MODE=live (in .env) to run the smoke test")

    gateway = make_gateway(settings)
    schema = {
        "type": "object",
        "properties": {"color": {"type": "string"}},
        "required": ["color"],
        "additionalProperties": False,
    }

    result = gateway.structured(
        instructions="Name the main colour of the image in one lowercase English word.",
        inputs=[TextPart("What colour is this image?"), ImagePart(solid_png(255, 0, 0))],
        schema=schema,
        schema_name="colour_answer",
        # Generous: reasoning can use up the limit before any visible output.
        max_output_tokens=1_000,
    )

    assert set(result.data) == {"color"}  # strict schema: exactly the declared key
    assert "red" in result.data["color"].lower()  # the image was really read
    assert result.usage.total_tokens > 0
    assert result.request_id
