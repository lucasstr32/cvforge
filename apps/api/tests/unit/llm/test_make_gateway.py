"""make_gateway: replay unless live is asked for, and live refuses to start half-configured."""

from dataclasses import replace
from pathlib import Path

import pytest

from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import ResilientGateway, make_gateway
from reports_core.llm.gemini_client import GeminiLlmClient
from reports_core.llm.replay import CassetteMissingError, RecordingLlmClient, ReplayLlmClient
from reports_core.llm.types import TextPart


def live_settings(
    endpoint: str | None = "https://example.test",
    deployment: str | None = "my-deployment",
) -> LlmSettings:
    return LlmSettings(mode="live", endpoint=endpoint, deployment=deployment)


def test_the_default_is_a_replay_client_that_never_touches_the_network(tmp_path: Path) -> None:
    gateway = make_gateway(LlmSettings(cassette_dir=tmp_path))

    assert isinstance(gateway, ReplayLlmClient)
    with pytest.raises(CassetteMissingError):  # an empty cassette folder: nothing to answer with
        gateway.structured(
            instructions="x",
            inputs=[TextPart("y")],
            schema={},
            schema_name="s",
            max_output_tokens=10,
        )


def test_live_with_everything_set_gives_the_resilient_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    gateway = make_gateway(replace(live_settings(), reasoning_effort="minimal"))
    assert isinstance(gateway, ResilientGateway)
    assert gateway._inner._reasoning_effort == "minimal"  # type: ignore[attr-defined]


@pytest.mark.parametrize("missing", ["endpoint", "deployment"])
def test_live_without_an_endpoint_or_deployment_is_refused(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    with pytest.raises(ValueError, match="AZURE_OPENAI_ENDPOINT"):
        make_gateway(live_settings(**{missing: None}))


def test_live_without_a_key_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="API key"):
        make_gateway(live_settings())


def test_record_wraps_the_live_gateway_in_the_recorder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    settings = LlmSettings(
        mode="record", endpoint="https://example.test", deployment="d", cassette_dir=tmp_path
    )
    gateway = make_gateway(settings)
    assert isinstance(gateway, RecordingLlmClient)
    assert isinstance(gateway._inner, ResilientGateway)  # pyright: ignore[reportPrivateUsage]


def test_replay_without_a_cassette_folder_reads_the_synthetic_one() -> None:
    gateway = make_gateway(LlmSettings())
    assert isinstance(gateway, ReplayLlmClient)
    assert gateway._dir == Path("fixtures/synthetic/cassettes")  # pyright: ignore[reportPrivateUsage]


def test_record_without_an_explicit_cassette_folder_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # LLM_MODE=record left in an env file must not quietly save an app or real-CV run into
    # the committable synthetic folder: the recording command has to name its folder.
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    settings = LlmSettings(mode="record", endpoint="https://example.test", deployment="d")
    with pytest.raises(ValueError, match="cassette folder"):
        make_gateway(settings)


def test_record_without_a_key_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    settings = LlmSettings(
        mode="record", endpoint="https://example.test", deployment="d", cassette_dir=tmp_path
    )
    with pytest.raises(ValueError, match="API key"):
        make_gateway(settings)


def test_gemini_live_without_a_model_is_refused() -> None:
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        make_gateway(LlmSettings(mode="live", provider="gemini"))


def test_gemini_live_builds_a_gemini_client_with_a_token_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-tests")
    settings = LlmSettings(
        mode="live", provider="gemini", gemini_model="gemini-test", reasoning_effort="minimal"
    )

    gateway = make_gateway(settings)

    assert isinstance(gateway, ResilientGateway)
    assert isinstance(gateway._inner, GeminiLlmClient)  # pyright: ignore[reportPrivateUsage]
    assert gateway._count_input is not None  # pyright: ignore[reportPrivateUsage]
    assert gateway._inner._reasoning_effort == "minimal"  # type: ignore[attr-defined]


def test_the_azure_gateway_has_no_token_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    gateway = make_gateway(live_settings())
    assert isinstance(gateway, ResilientGateway)
    assert gateway._count_input is None  # pyright: ignore[reportPrivateUsage]


def test_the_azure_refusal_names_the_endpoint_and_the_deployment() -> None:
    with pytest.raises(ValueError, match="AZURE_OPENAI_DEPLOYMENT"):
        make_gateway(live_settings(deployment=None))


def test_a_live_gateway_runs_the_before_call_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key-for-tests")
    calls: list[str] = []

    def hook() -> None:
        calls.append("checked")
        raise RuntimeError("stop")

    gateway = make_gateway(live_settings(), before_call=hook)

    with pytest.raises(RuntimeError, match="stop"):
        gateway.structured(
            instructions="x", inputs=[], schema={}, schema_name="s", max_output_tokens=10
        )

    assert calls == ["checked"]  # raised before any request to the provider


def test_replay_needs_no_hook(tmp_path: Path) -> None:
    gateway = make_gateway(LlmSettings(cassette_dir=tmp_path), before_call=lambda: None)

    assert isinstance(gateway, ReplayLlmClient)
