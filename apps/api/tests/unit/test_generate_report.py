"""The generate_report handler, on in-memory rows and blobs, with recorded model answers."""

from dataclasses import fields, replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeReports, FakeStore, FakeTemplateVersions, InMemoryBlobStore

from reports_app.domain.entities import (
    Candidate,
    CvDocument,
    Job,
    Position,
    Report,
    TemplateVersion,
)
from reports_app.errors import AppError, ErrorCode
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.jobs.handlers.generate_report import GenerateReportHandler
from reports_app.services.report_stop import ReportStopService
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import CallLimits
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.types import LlmResult
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[3].parent / "fixtures" / "synthetic"
CTX = WorkerContext(worker_id="w1")


class BusyGateway:
    def structured(self, **kwargs: Any) -> LlmResult:
        raise LlmError("AI_BUSY", status=429)


class Case:
    """One queued report with the base template in use."""

    def __init__(self, cv_name: str, *, active: bool = True) -> None:
        self.store = FakeStore()
        self.blobs = InMemoryBlobStore()
        template = (FIXTURES / "templates" / "base.docx").read_bytes()
        analysis = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes"))
        version = TemplateVersion(
            uploaded_by="m",
            blob_key="templates/t.docx",
            sha256="s",
            status="confirmed",
            template_map=analysis.template_map.model_dump(),
            extraction_schema=analysis.extraction_schema,
            is_active=active,
        )
        self.version = version
        self.store.template_versions[version.id] = version
        self.blobs.blobs[version.blob_key] = template

        self.position = Position(
            job_title="Data Engineer", hiring_company="Contoso", created_by_email="a@b.test"
        )
        self.candidate = Candidate(position_id=self.position.id)
        self.cv = CvDocument(
            candidate_id=self.candidate.id, blob_key="cvs/c.pdf", sha256="s", size_bytes=1
        )
        self.report = Report(
            candidate_id=self.candidate.id, cv_document_id=self.cv.id, requested_by="oid"
        )
        self.store.positions[self.position.id] = self.position
        self.store.candidates[self.candidate.id] = self.candidate
        self.store.cv_documents[self.cv.id] = self.cv
        self.store.reports[self.report.id] = self.report
        self.blobs.blobs[self.cv.blob_key] = (FIXTURES / "cvs" / f"{cv_name}.pdf").read_bytes()
        self.job = Job(kind="generate_report", subject_id=self.report.id, idempotency_key="k")

    def handler(
        self, gateway: Any = None, limits: CallLimits | None = None
    ) -> GenerateReportHandler:
        return GenerateReportHandler(
            self.store.new_uow,
            self.blobs,
            gateway or ReplayLlmClient(FIXTURES / "cassettes"),
            today=lambda: date(2026, 11, 15),
            **({"limits": limits} if limits else {}),
        )


def test_the_happy_path_stores_the_report_and_marks_it_ready() -> None:
    case = Case("multi-position")

    case.handler().handle(case.job, CTX)

    report = case.report
    assert report.status == "ready"
    assert report.blob_key == f"reports/{report.id}.docx"
    assert report.template_version_id == case.version.id
    assert report.extraction is not None
    assert case.blobs.blobs[report.blob_key].startswith(b"PK")  # a .docx is a zip
    assert case.cv.pages and case.cv.pages >= 1
    assert case.candidate.display_name
    assert case.position.template_version_id is None  # The position is not pinned


def test_a_report_uses_the_version_in_use_even_when_the_position_was_pinned_to_another() -> None:
    case = Case("multi-position")
    old = TemplateVersion(uploaded_by="m", blob_key="k", sha256="s", status="confirmed", number=1)
    case.store.template_versions[old.id] = old
    case.position.template_version_id = old.id  # a pin left over from the old pinning model

    case.handler().handle(case.job, CTX)

    assert case.report.template_version_id == case.version.id
    assert case.position.template_version_id == old.id  # the old column is left as it was


def test_a_new_ready_report_supersedes_the_old_one_and_deletes_its_file() -> None:
    case = Case("multi-position")
    old = Report(case.candidate.id, case.cv.id, "oid", status="ready", blob_key="reports/old.docx")
    case.store.reports[old.id] = old
    case.blobs.blobs["reports/old.docx"] = b"old"

    case.handler().handle(case.job, CTX)

    assert case.report.status == "ready" and case.report.superseded_at is None
    assert old.superseded_at is not None and old.blob_key is None
    assert "reports/old.docx" not in case.blobs.blobs


def give_up(case: Case, code: str) -> None:
    """What the worker does: the handler writes in the unit of work, the worker commits."""
    with case.store.new_uow() as uow:
        case.handler().give_up(uow, case.job, code)
        uow.commit()


def test_a_failed_new_report_leaves_the_old_one_as_it_is() -> None:
    case = Case("multi-position")
    old = Report(case.candidate.id, case.cv.id, "oid", status="ready", blob_key="reports/old.docx")
    case.store.reports[old.id] = old
    case.blobs.blobs["reports/old.docx"] = b"old"

    give_up(case, "INTERNAL")

    assert old.superseded_at is None and old.blob_key == "reports/old.docx"
    assert "reports/old.docx" in case.blobs.blobs


def test_a_cv_that_is_not_a_cv_is_fatal() -> None:
    case = Case("not-a-cv")

    with pytest.raises(Fatal) as info:
        case.handler().handle(case.job, CTX)

    assert info.value.code == "NOT_A_CV"


def test_an_encrypted_pdf_is_fatal() -> None:
    case = Case("encrypted")

    with pytest.raises(Fatal) as info:
        case.handler().handle(case.job, CTX)

    assert info.value.code == "PDF_ENCRYPTED"


def test_a_busy_model_is_retryable_and_the_report_goes_back_to_queued() -> None:
    case = Case("multi-position")

    with pytest.raises(Retryable) as info:
        case.handler(BusyGateway()).handle(case.job, CTX)

    assert info.value.code == "AI_BUSY"
    assert case.report.status == "queued"


def test_without_a_template_in_use_the_job_is_fatal() -> None:
    case = Case("multi-position", active=False)

    with pytest.raises(Fatal) as info:
        case.handler().handle(case.job, CTX)

    assert info.value.code == "NO_TEMPLATE"


def test_give_up_marks_the_report_failed_with_the_code() -> None:
    case = Case("not-a-cv")

    give_up(case, "NOT_A_CV")

    assert case.report.status == "failed"
    assert case.report.error_code == "NOT_A_CV"


def test_a_report_that_is_already_final_is_left_alone() -> None:
    case = Case("multi-position")
    case.report.status = "ready"

    case.handler().handle(case.job, CTX)

    assert case.report.blob_key is None


def test_a_report_left_in_a_working_status_by_a_crash_runs_again() -> None:
    case = Case("multi-position")
    case.report.status = "extracting"

    case.handler().handle(case.job, CTX)

    assert case.report.status == "ready"


class HookedBlobs(InMemoryBlobStore):
    """Runs a hook just before the handler's first read of a key, or just after a put."""

    def __init__(self) -> None:
        super().__init__()
        self.before_open: dict[str, Any] = {}
        self.after_put: Any = None

    def open(self, key: str) -> Any:
        if hook := self.before_open.pop(key, None):
            hook()
        return super().open(key)

    def put(self, key: str, data: Any, content_type: str) -> None:
        super().put(key, data, content_type)
        if self.after_put:
            self.after_put()


def _delete_candidate(case: Case) -> None:
    """What a Manager's deletion does to the rows: the candidate and all that hangs on it."""
    del case.store.reports[case.report.id]
    del case.store.cv_documents[case.cv.id]
    del case.store.candidates[case.candidate.id]


def test_a_report_deleted_while_the_cv_is_read_ends_quietly() -> None:
    case = Case("multi-position")
    blobs = HookedBlobs()
    blobs.blobs = case.blobs.blobs
    case.blobs = blobs
    blobs.before_open[case.cv.blob_key] = lambda: _delete_candidate(case)

    case.handler().handle(case.job, CTX)  # no error

    assert not case.store.reports


def test_a_report_deleted_during_extraction_ends_quietly() -> None:
    case = Case("multi-position")
    replay = ReplayLlmClient(FIXTURES / "cassettes")

    class DeletingGateway:
        def structured(self, **kwargs: Any) -> LlmResult:
            result = replay.structured(**kwargs)
            _delete_candidate(case)
            return result

    case.handler(DeletingGateway()).handle(case.job, CTX)  # no error

    assert not case.store.reports
    assert not [k for k in case.blobs.blobs if k.startswith("reports/")]


def test_a_report_deleted_while_rendering_leaves_no_file_behind() -> None:
    case = Case("multi-position")
    blobs = HookedBlobs()
    blobs.blobs = case.blobs.blobs
    case.blobs = blobs
    blobs.after_put = lambda: _delete_candidate(case)

    case.handler().handle(case.job, CTX)  # no error

    assert not [k for k in blobs.blobs if k.startswith("reports/")]


def test_a_report_is_finished_even_if_its_template_is_deleted_during_extraction() -> None:
    """Another version was put in use meanwhile, so a Manager could delete this one."""
    case = Case("multi-position")
    replay = ReplayLlmClient(FIXTURES / "cassettes")

    class DeletingGateway:
        def structured(self, **kwargs: Any) -> LlmResult:
            result = replay.structured(**kwargs)
            case.blobs.blobs.pop(case.version.blob_key, None)
            return result

    case.handler(DeletingGateway()).handle(case.job, CTX)

    assert case.report.status == "ready"


def test_a_candidate_deleted_before_the_start_ends_quietly() -> None:
    """The report row is still visible, but the candidate under it is already gone."""
    case = Case("multi-position")
    del case.store.candidates[case.candidate.id]

    case.handler().handle(case.job, CTX)  # no LookupError

    assert case.report.status == "queued"  # nothing moved


def test_a_daily_limit_is_fatal_and_never_retried() -> None:
    class DailyLimitGateway:
        def structured(self, **kwargs: Any) -> LlmResult:
            raise LlmError("AI_DAILY_LIMIT")

    case = Case("multi-position")

    with pytest.raises(Fatal) as error:
        case.handler(DailyLimitGateway()).handle(case.job, CTX)

    assert not isinstance(error.value, Retryable)
    assert error.value.code == "AI_DAILY_LIMIT"


def test_the_handler_passes_its_limits_to_the_extraction() -> None:
    class RecordingGateway:
        def __init__(self) -> None:
            self.max_output: list[int] = []

        def structured(self, **kwargs: Any) -> LlmResult:
            self.max_output.append(kwargs["max_output_tokens"])
            raise LlmError("AI_BUSY", status=429)

    gateway = RecordingGateway()
    case = Case("multi-position")

    with pytest.raises(Retryable):
        case.handler(gateway, CallLimits(100_000, max_output_tokens=7_777)).handle(case.job, CTX)

    assert gateway.max_output == [7_777]


# Stopping a report.


def _stop(case: Case) -> None:
    ReportStopService(case.store.new_uow).stop(case.report.id)


def _old_ready_report(case: Case) -> Report:
    old = Report(case.candidate.id, case.cv.id, "oid", status="ready", blob_key="reports/old.docx")
    case.store.reports[old.id] = old
    case.blobs.blobs["reports/old.docx"] = b"old"
    return old


def test_a_report_stopped_during_extraction_saves_nothing_more() -> None:
    case = Case("multi-position")
    old = _old_ready_report(case)
    replay = ReplayLlmClient(FIXTURES / "cassettes")

    class StoppedDuringCall:
        def structured(self, **kwargs: Any) -> LlmResult:
            result = replay.structured(**kwargs)
            _stop(case)  # the user clicks Stop while the model works
            return result

    case.handler(StoppedDuringCall()).handle(case.job, CTX)  # no error

    report = case.report
    assert (report.status, report.error_code) == ("failed", "STOPPED")
    assert report.extraction is None and report.blob_key is None
    assert case.candidate.display_name is None
    assert not [k for k in case.blobs.blobs if k == f"reports/{report.id}.docx"]
    assert old.status == "ready" and old.superseded_at is None  # still downloadable
    assert case.blobs.blobs["reports/old.docx"] == b"old"


def test_a_report_stopped_before_it_starts_is_not_run() -> None:
    case = Case("multi-position")
    _stop(case)

    case.handler(BusyGateway()).handle(case.job, CTX)  # a model call would raise

    assert (case.report.status, case.report.error_code) == ("failed", "STOPPED")
    assert case.cv.pages is None


def test_a_stop_between_the_load_and_the_first_save_is_not_undone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = Case("multi-position")

    # Like the database: a load gives a copy, and a save writes every field of it.
    def load_copy(self: Any, id: Any) -> Any:
        return replace(case.report) if id == case.report.id else None

    def save_all(self: Any, report: Report) -> None:
        for field in fields(report):
            setattr(case.report, field.name, getattr(report, field.name))

    real_get_active = FakeTemplateVersions.get_active

    def stop_then_get_active(self: Any) -> Any:
        _stop(case)  # the user clicks Stop after the report was loaded
        return real_get_active(self)

    monkeypatch.setattr(FakeReports, "get", load_copy)
    monkeypatch.setattr(FakeReports, "update", save_all)
    monkeypatch.setattr(FakeTemplateVersions, "get_active", stop_then_get_active)

    case.handler(BusyGateway()).handle(case.job, CTX)  # a model call would raise

    assert (case.report.status, case.report.error_code) == ("failed", "STOPPED")


def test_a_report_stopped_while_the_cv_is_read_saves_no_pages() -> None:
    case = Case("multi-position")
    blobs = HookedBlobs()
    blobs.blobs = case.blobs.blobs
    case.blobs = blobs
    blobs.before_open[case.cv.blob_key] = lambda: _stop(case)

    case.handler(BusyGateway()).handle(case.job, CTX)  # no model call is made

    assert case.cv.pages is None
    assert (case.report.status, case.report.error_code) == ("failed", "STOPPED")


def test_a_stop_at_the_moment_the_work_ends_leaves_a_stopped_report_and_no_new_file() -> None:
    case = Case("multi-position")
    old = _old_ready_report(case)
    blobs = HookedBlobs()
    blobs.blobs = case.blobs.blobs
    case.blobs = blobs
    blobs.after_put = lambda: _stop(case)  # the file is written, then the user stops

    case.handler().handle(case.job, CTX)

    report = case.report
    assert (report.status, report.error_code, report.blob_key) == ("failed", "STOPPED", None)
    assert f"reports/{report.id}.docx" not in blobs.blobs  # the file nobody owns is deleted
    assert old.status == "ready" and old.superseded_at is None  # supersede runs on success only
    assert "reports/old.docx" in blobs.blobs


def test_a_report_finished_by_another_worker_keeps_its_file() -> None:
    case = Case("multi-position")
    blobs = HookedBlobs()
    blobs.blobs = case.blobs.blobs
    case.blobs = blobs

    def other_worker_finishes() -> None:
        case.report.status, case.report.blob_key = "ready", f"reports/{case.report.id}.docx"

    blobs.after_put = other_worker_finishes  # same key: it would delete the other's file

    case.handler().handle(case.job, CTX)

    assert case.report.status == "ready"
    assert f"reports/{case.report.id}.docx" in blobs.blobs


def test_a_move_to_ready_that_works_supersedes_and_a_stop_after_it_is_409() -> None:
    case = Case("multi-position")
    case.handler().handle(case.job, CTX)

    with pytest.raises(AppError) as error:
        _stop(case)

    assert error.value.code == ErrorCode.INVALID_STATE
    assert case.report.status == "ready" and case.report.error_code is None
