"""Model gateway settings, read from the environment. The API key is not here: only
AzureLlmClient reads it, so it cannot leak through a settings object."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from reports_core.llm.types import ReasoningEffort

Mode = Literal["replay", "live", "record"]

DEFAULT_TPM_BUDGET = 8_000
DEFAULT_CASSETTE_DIR = "fixtures/synthetic/cassettes"


@dataclass(frozen=True)
class LlmSettings:
    mode: Mode = "replay"
    tpm_budget: int = DEFAULT_TPM_BUDGET
    endpoint: str | None = None
    deployment: str | None = None
    # None means "not set": replay then reads DEFAULT_CASSETTE_DIR, and record refuses to start,
    # so a recording always names its folder explicitly.
    cassette_dir: Path | None = None
    reasoning_effort: ReasoningEffort = "low"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "LlmSettings":
        """An empty or missing variable means "not set". A bad value is an error."""
        env = os.environ if env is None else env
        return cls(
            mode=_parse_mode(env.get("LLM_MODE") or "replay"),
            tpm_budget=_parse_budget(env.get("LLM_TPM_BUDGET") or str(DEFAULT_TPM_BUDGET)),
            endpoint=env.get("AZURE_OPENAI_ENDPOINT") or None,
            deployment=env.get("AZURE_OPENAI_DEPLOYMENT") or None,
            cassette_dir=_parse_dir(env.get("LLM_CASSETTE_DIR")),
            reasoning_effort=_parse_effort(env.get("LLM_REASONING_EFFORT") or "low"),
        )


def _parse_mode(value: str) -> Mode:
    if value == "replay":
        return "replay"
    if value == "live":
        return "live"
    if value == "record":
        return "record"
    raise ValueError("LLM_MODE must be 'replay', 'live' or 'record'")


def _parse_dir(value: str | None) -> Path | None:
    return Path(value) if value else None


def _parse_budget(value: str) -> int:
    try:
        budget = int(value)
    except ValueError:
        budget = 0
    if budget <= 0:
        raise ValueError("LLM_TPM_BUDGET must be a whole number above zero")
    return budget


def _parse_effort(value: str) -> ReasoningEffort:
    efforts: tuple[ReasoningEffort, ...] = ("none", "minimal", "low", "medium", "high")
    for effort in efforts:
        if value == effort:
            return effort
    raise ValueError("LLM_REASONING_EFFORT must be 'none', 'minimal', 'low', 'medium' or 'high'")
