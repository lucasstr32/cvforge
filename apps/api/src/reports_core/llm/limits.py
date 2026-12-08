"""What one model request may use, set by the provider's budget."""

from dataclasses import dataclass

from reports_core.llm.config import LlmSettings


@dataclass(frozen=True)
class CallLimits:
    """One request may use at most `request_tokens`, the per-minute budget.
    `max_output_tokens` None means each caller's own default."""

    request_tokens: int = 8_000
    max_output_tokens: int | None = None

    @classmethod
    def from_settings(cls, settings: LlmSettings) -> "CallLimits":
        return cls(settings.tpm_budget, settings.max_output_tokens)


DEFAULT_LIMITS = CallLimits()
