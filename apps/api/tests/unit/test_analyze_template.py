"""The analyze_template handler, on in-memory rows and blobs, with recorded model answers."""

from pathlib import Path
from typing import Any

import pytest
from fakes import FakeStore, InMemoryBlobStore

from reports_app.domain.entities import Job, TemplateVersion
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.jobs.handlers.analyze_template import AnalyzeTemplateHandler
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import CallLimits
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.types import LlmResult
from reports_core.template import analyzer
from reports_core.template.analyzer import AnalysisBudget

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
CTX = WorkerContext(worker_id="w1")


class BusyGateway:
    def structured(self, **kwargs: Any) -> LlmResult:
        raise LlmError("AI_BUSY", status=429)


class Case:
    """One uploaded template waiting for analysis."""

    def __init__(
        self, template: str = "base.docx", gateway: Any = None, limits: CallLimits | None = None
    ) -> None:
        self.store = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.version = TemplateVersion(uploaded_by="oid-m", blob_key="templates/t.docx", sha256="s")
        self.store.template_versions[self.version.id] = self.version
        self.blobs.blobs[self.version.blob_key] = (FIXTURES / "templates" / template).read_bytes()
        self.job = Job(
            kind="analyze_template",
            subject_id=self.version.id,
            idempotency_key=f"analyze_template:{self.version.id}",
        )
        self.handler = AnalyzeTemplateHandler(
            self.store.new_uow,
            self.blobs,
            gateway or ReplayLlmClient(FIXTURES / "cassettes"),
            **({"limits": limits} if limits else {}),
        )

    def saved(self) -> TemplateVersion:
        return self.store.template_versions[self.version.id]


def test_the_base_template_ends_in_pending_review_with_map_schema_and_warnings() -> None:
    case = Case()

    case.handler.handle(case.job, CTX)

    version = case.saved()
    assert version.status == "pending_review"
    assert version.template_map is not None and version.template_map["fields"]
    assert version.extraction_schema is not None
    assert version.analysis_warnings  # the base template has some, for the review page
    assert all(isinstance(warning, str) for warning in version.analysis_warnings)
    assert (version.number, version.is_active) == (None, False)


def test_a_stored_file_that_is_not_a_safe_docx_is_fatal() -> None:
    case = Case()
    case.blobs.blobs[case.version.blob_key] = b"not a docx"

    with pytest.raises(Fatal) as error:
        case.handler.handle(case.job, CTX)

    assert error.value.code == "TEMPLATE_REJECTED"


def give_up(case: Case, code: str) -> None:
    """What the worker does: the handler writes in the unit of work, the worker commits."""
    with case.store.new_uow() as uow:
        case.handler.give_up(uow, case.job, code)
        uow.commit()


def test_giving_up_fails_the_version_and_keeps_the_error_code() -> None:
    case = Case()

    give_up(case, "TEMPLATE_NOT_UNDERSTOOD")

    version = case.saved()
    assert (version.status, version.note) == ("failed", "TEMPLATE_NOT_UNDERSTOOD")


@pytest.mark.parametrize("status", ["cancelled", "pending_review", "confirmed"])
def test_giving_up_changes_nothing_on_a_version_that_is_not_analyzing(status: str) -> None:
    case = Case()
    case.version.status = status

    give_up(case, "INTERNAL")

    assert (case.saved().status, case.saved().note) == (status, None)


def test_a_version_cancelled_while_the_model_works_stays_cancelled() -> None:
    class CancellingGateway:
        """Answers like the recorded model, but the Manager cancels during the call."""

        def __init__(self, case: Case) -> None:
            self.case = case
            self.replay = ReplayLlmClient(FIXTURES / "cassettes")

        def structured(self, **kwargs: Any) -> LlmResult:
            result = self.replay.structured(**kwargs)
            self.case.store.template_versions[self.case.version.id].status = "cancelled"
            return result

    case = Case()
    case.handler._gateway = CancellingGateway(case)  # type: ignore[attr-defined]

    case.handler.handle(case.job, CTX)

    version = case.saved()
    assert version.status == "cancelled"
    assert version.template_map is None and version.extraction_schema is None


def test_a_busy_model_is_retryable_and_the_version_stays_analyzing() -> None:
    case = Case(gateway=BusyGateway())

    with pytest.raises(Retryable) as error:
        case.handler.handle(case.job, CTX)

    assert error.value.code == "AI_BUSY"
    assert case.saved().status == "analyzing"


def test_a_version_that_is_not_analyzing_is_left_alone() -> None:
    case = Case(gateway=BusyGateway())  # a model call would raise
    case.version.status = "cancelled"

    case.handler.handle(case.job, CTX)

    assert case.saved().status == "cancelled"


def test_a_daily_limit_is_fatal_and_never_retried() -> None:
    class DailyLimitGateway:
        def structured(self, **kwargs: Any) -> LlmResult:
            raise LlmError("AI_DAILY_LIMIT")

    case = Case(gateway=DailyLimitGateway())

    with pytest.raises(Fatal) as error:
        case.handler.handle(case.job, CTX)

    assert not isinstance(error.value, Retryable)
    assert error.value.code == "AI_DAILY_LIMIT"


def test_the_handler_passes_its_limits_to_the_analysis() -> None:
    class RecordingGateway:
        def __init__(self) -> None:
            self.max_output: list[int] = []

        def structured(self, **kwargs: Any) -> LlmResult:
            self.max_output.append(kwargs["max_output_tokens"])
            raise LlmError("AI_BUSY", status=429)

    gateway = RecordingGateway()
    case = Case(gateway=gateway, limits=CallLimits(100_000, max_output_tokens=7_777))

    with pytest.raises(Retryable):
        case.handler.handle(case.job, CTX)

    assert gateway.max_output == [7_777]


def test_the_budget_and_the_reviewer_reach_the_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    real = analyzer.analyze_template

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr("reports_app.jobs.handlers.analyze_template.analyze_template", spy)
    case = Case()
    budget, reviewer = AnalysisBudget(max_calls=4), ReplayLlmClient(FIXTURES / "cassettes")
    case.handler = AnalyzeTemplateHandler(
        case.store.new_uow, case.blobs, case.handler._gateway, budget=budget, reviewer=reviewer
    )

    case.handler.handle(case.job, CTX)

    assert seen["budget"] is budget
    assert seen["reviewer"] is reviewer
