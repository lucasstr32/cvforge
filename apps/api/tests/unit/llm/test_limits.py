"""CallLimits: what one model request may use."""

from dataclasses import FrozenInstanceError

import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.limits import CallLimits


def test_the_defaults_are_the_azure_budget_and_each_callers_own_output_size() -> None:
    assert CallLimits() == CallLimits(request_tokens=8_000, max_output_tokens=None)


def test_from_settings_takes_the_budget_and_the_max_output() -> None:
    settings = LlmSettings(tpm_budget=250_000, max_output_tokens=12_000)

    limits = CallLimits.from_settings(settings)

    assert (limits.request_tokens, limits.max_output_tokens) == (250_000, 12_000)


def test_from_settings_keeps_an_unset_max_output_unset() -> None:
    assert CallLimits.from_settings(LlmSettings()).max_output_tokens is None


def test_limits_cannot_be_changed() -> None:
    with pytest.raises(FrozenInstanceError):
        CallLimits().request_tokens = 1  # type: ignore[misc]
