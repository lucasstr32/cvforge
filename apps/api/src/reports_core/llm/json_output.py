"""Turning the model's text answer into a JSON object."""

import json
from typing import Any

from reports_core.llm.errors import LlmError


def parse_json_object(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise LlmError("INVALID_OUTPUT") from None
    if not isinstance(data, dict):
        raise LlmError("INVALID_OUTPUT")
    return data
