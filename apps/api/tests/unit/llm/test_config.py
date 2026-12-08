"""LlmSettings.from_env: replay by default, strict about bad values."""

from pathlib import Path

import pytest

from reports_core.llm.config import LlmSettings


def test_an_empty_environment_gives_replay_with_the_default_budget() -> None:
    settings = LlmSettings.from_env({})

    assert settings.mode == "replay"
    assert settings.tpm_budget == 8_000
    assert settings.endpoint is None
    assert settings.deployment is None
    assert settings.cassette_dir is None  # replay falls back to the synthetic folder


def test_every_value_is_read_from_the_environment() -> None:
    settings = LlmSettings.from_env(
        {
            "LLM_MODE": "live",
            "LLM_TPM_BUDGET": "4000",
            "AZURE_OPENAI_ENDPOINT": "https://example.test",
            "AZURE_OPENAI_DEPLOYMENT": "my-deployment",
            "LLM_CASSETTE_DIR": "somewhere/else",
        }
    )

    assert settings.mode == "live"
    assert settings.tpm_budget == 4_000
    assert settings.endpoint == "https://example.test"
    assert settings.deployment == "my-deployment"
    assert settings.cassette_dir == Path("somewhere/else")


def test_an_empty_value_counts_as_not_set() -> None:
    empty = {"LLM_MODE": "", "LLM_TPM_BUDGET": "", "AZURE_OPENAI_ENDPOINT": ""}
    settings = LlmSettings.from_env(empty)

    assert settings.mode == "replay"
    assert settings.tpm_budget == 8_000
    assert settings.endpoint is None


@pytest.mark.parametrize("mode", ["recording", "LIVE", "true", "1"])
def test_an_unknown_mode_is_an_error_not_a_silent_default(mode: str) -> None:
    with pytest.raises(ValueError, match="LLM_MODE"):
        LlmSettings.from_env({"LLM_MODE": mode})


@pytest.mark.parametrize("budget", ["abc", "0", "-5", "1.5"])
def test_a_bad_budget_is_an_error(budget: str) -> None:
    with pytest.raises(ValueError, match="LLM_TPM_BUDGET"):
        LlmSettings.from_env({"LLM_TPM_BUDGET": budget})


def test_it_reads_the_process_environment_when_none_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_TPM_BUDGET", "1234")
    assert LlmSettings.from_env().tpm_budget == 1_234


def test_record_is_a_valid_mode() -> None:
    assert LlmSettings.from_env({"LLM_MODE": "record"}).mode == "record"


def test_reasoning_effort_defaults_to_low_and_can_be_set() -> None:
    assert LlmSettings.from_env({}).reasoning_effort == "low"
    assert LlmSettings.from_env({"LLM_REASONING_EFFORT": "minimal"}).reasoning_effort == "minimal"
    assert LlmSettings.from_env({"LLM_REASONING_EFFORT": ""}).reasoning_effort == "low"


@pytest.mark.parametrize("value", ["off", "MINIMAL", "fast"])
def test_an_unknown_reasoning_effort_is_an_error(value: str) -> None:
    with pytest.raises(ValueError, match="LLM_REASONING_EFFORT"):
        LlmSettings.from_env({"LLM_REASONING_EFFORT": value})


def test_none_is_a_valid_reasoning_effort() -> None:
    assert LlmSettings.from_env({"LLM_REASONING_EFFORT": "none"}).reasoning_effort == "none"


def test_the_provider_defaults_to_azure_and_can_be_gemini() -> None:
    assert LlmSettings.from_env({}).provider == "azure"
    assert LlmSettings.from_env({"LLM_PROVIDER": ""}).provider == "azure"
    assert LlmSettings.from_env({"LLM_PROVIDER": "gemini"}).provider == "gemini"
    assert LlmSettings.from_env({"LLM_PROVIDER": "azure"}).provider == "azure"


@pytest.mark.parametrize("value", ["openai", "Gemini", "1"])
def test_an_unknown_provider_is_an_error(value: str) -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        LlmSettings.from_env({"LLM_PROVIDER": value})


def test_the_gemini_model_is_read_and_empty_means_not_set() -> None:
    assert LlmSettings.from_env({}).gemini_model is None
    assert LlmSettings.from_env({"GEMINI_MODEL": ""}).gemini_model is None
    assert LlmSettings.from_env({"GEMINI_MODEL": "gemini-3-flash"}).gemini_model == "gemini-3-flash"


def test_the_gemini_review_model_is_optional_and_empty_means_not_set() -> None:
    assert LlmSettings.from_env({}).gemini_review_model is None
    assert LlmSettings.from_env({"GEMINI_REVIEW_MODEL": ""}).gemini_review_model is None
    settings = LlmSettings.from_env({"GEMINI_REVIEW_MODEL": "gemini-3-pro"})
    assert settings.gemini_review_model == "gemini-3-pro"
    assert settings.gemini_model is None  # the two are read independently


def test_max_output_tokens_is_optional_and_a_whole_number_above_zero() -> None:
    assert LlmSettings.from_env({}).max_output_tokens is None
    assert LlmSettings.from_env({"LLM_MAX_OUTPUT_TOKENS": ""}).max_output_tokens is None
    assert LlmSettings.from_env({"LLM_MAX_OUTPUT_TOKENS": "2000"}).max_output_tokens == 2_000


@pytest.mark.parametrize("value", ["abc", "0", "-5", "1.5"])
def test_a_bad_max_output_tokens_is_an_error(value: str) -> None:
    with pytest.raises(ValueError, match="LLM_MAX_OUTPUT_TOKENS"):
        LlmSettings.from_env({"LLM_MAX_OUTPUT_TOKENS": value})


def test_the_api_key_is_not_part_of_the_settings() -> None:
    settings = LlmSettings.from_env({"GEMINI_API_KEY": "k", "AZURE_OPENAI_API_KEY": "k"})
    assert "k" not in {str(v) for v in vars(settings).values()}
