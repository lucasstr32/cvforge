"""The worker process: SIGTERM asks the loop to stop, and each process has its own id."""

import signal
import socket
from pathlib import Path
from typing import Any

import pytest

from reports_app.jobs.__main__ import make_handlers, new_worker_id, stop_on_sigterm
from reports_app.jobs.handlers.analyze_template import AnalyzeTemplateHandler
from reports_core.template.analyzer import DEFAULT_BUDGET


class FakeWorker:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


def test_sigterm_stops_the_worker() -> None:
    worker = FakeWorker()
    previous = signal.getsignal(signal.SIGTERM)
    try:
        stop_on_sigterm(worker)
        signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert worker.stopped


def test_worker_ids_name_the_host_and_differ_per_process() -> None:
    first, second = new_worker_id(), new_worker_id()
    assert first.startswith(socket.gethostname() + "-")
    assert first != second


def test_the_worker_runs_the_report_and_template_handlers(tmp_path: Path) -> None:
    env = {
        "ENV": "test",
        "STORAGE_BACKEND": "local",
        "BLOB_LOCAL_DIR": str(tmp_path),
        "LLM_MODE": "replay",
    }
    handlers = make_handlers(env, make_unit_of_work=lambda: None)  # type: ignore[arg-type, return-value]
    assert [handler.kind for handler in handlers] == ["generate_report", "analyze_template"]


def _template_handler(tmp_path: Path, **extra: str) -> AnalyzeTemplateHandler:
    env = {
        "ENV": "test",
        "STORAGE_BACKEND": "local",
        "BLOB_LOCAL_DIR": str(tmp_path),
        "LLM_MODE": "replay",
        **extra,
    }
    handlers = make_handlers(env, make_unit_of_work=lambda: None)  # type: ignore[arg-type, return-value]
    [handler] = [h for h in handlers if isinstance(h, AnalyzeTemplateHandler)]
    return handler


def test_the_analysis_budget_defaults_and_has_no_reviewer(tmp_path: Path) -> None:
    handler = _template_handler(tmp_path)

    assert handler._budget == DEFAULT_BUDGET
    assert handler._reviewer is None


def test_template_analysis_max_calls_sets_the_budget(tmp_path: Path) -> None:
    handler = _template_handler(tmp_path, TEMPLATE_ANALYSIS_MAX_CALLS="4")

    assert handler._budget.max_calls == 4
    assert handler._budget.rounds == DEFAULT_BUDGET.rounds


@pytest.mark.parametrize("value", ["0", "-2", "many", "2.5"])
def test_an_invalid_max_calls_stops_the_worker_at_start_up(tmp_path: Path, value: str) -> None:
    with pytest.raises(ValueError, match="TEMPLATE_ANALYSIS_MAX_CALLS"):
        _template_handler(tmp_path, TEMPLATE_ANALYSIS_MAX_CALLS=value)


def test_gemini_with_a_review_model_builds_a_reviewer_on_that_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[Any] = []

    def fake_make_gateway(settings: Any, before_call: Any = None) -> object:
        built.append(settings)
        return object()

    monkeypatch.setattr("reports_app.jobs.__main__.make_gateway", fake_make_gateway)

    handler = _template_handler(
        tmp_path, LLM_PROVIDER="gemini", GEMINI_MODEL="main-m", GEMINI_REVIEW_MODEL="review-m"
    )

    assert [s.gemini_model for s in built] == ["main-m", "review-m"]
    assert handler._reviewer is not None and handler._reviewer is not handler._gateway


@pytest.mark.parametrize(
    "extra",
    [
        {"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "main-m"},  # no review model
        {"LLM_PROVIDER": "azure", "GEMINI_REVIEW_MODEL": "review-m"},  # not Gemini
    ],
)
def test_there_is_no_reviewer_without_gemini_and_a_review_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: dict[str, str]
) -> None:
    monkeypatch.setattr(
        "reports_app.jobs.__main__.make_gateway", lambda settings, before_call=None: object()
    )

    assert _template_handler(tmp_path, **extra)._reviewer is None
