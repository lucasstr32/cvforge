"""Reconciling at worker start: a report or template version with no live job is failed."""

import logging
from uuid import uuid4

import pytest
from fakes import FakeStore

from reports_app.domain.entities import Job, Report, TemplateVersion
from reports_app.jobs.reconcile import fail_orphaned


def add_report(db: FakeStore, status: str = "queued") -> Report:
    report = Report(candidate_id=uuid4(), cv_document_id=uuid4(), requested_by="oid", status=status)
    db.reports[report.id] = report
    return report


def add_version(db: FakeStore, status: str = "analyzing") -> TemplateVersion:
    version = TemplateVersion(uploaded_by="oid", blob_key="templates/t.docx", sha256="s")
    version.status = status
    db.template_versions[version.id] = version
    return version


def add_job(db: FakeStore, kind: str, subject_id, state: str, code: str | None = None) -> Job:
    job = Job(kind=kind, subject_id=subject_id, idempotency_key=f"{kind}:{uuid4()}", state=state)
    job.last_error_code = code
    db.jobs[job.id] = job
    return job


def test_a_report_whose_job_is_dead_fails_with_the_code_of_that_job() -> None:
    db = FakeStore()
    report = add_report(db, "extracting")
    add_job(db, "generate_report", report.id, "dead", "NOT_A_CV")

    assert fail_orphaned(db.new_uow) == 1

    assert (report.status, report.error_code) == ("failed", "NOT_A_CV")


def test_a_report_with_no_job_at_all_fails_as_internal() -> None:
    db = FakeStore()
    report = add_report(db)

    fail_orphaned(db.new_uow)

    assert (report.status, report.error_code) == ("failed", "INTERNAL")


@pytest.mark.parametrize("state", ["pending", "running"])
def test_a_report_with_a_live_job_is_left_alone(state: str) -> None:
    db = FakeStore()
    report = add_report(db, "reading_cv")
    add_job(db, "generate_report", report.id, state)

    assert fail_orphaned(db.new_uow) == 0

    assert (report.status, report.error_code) == ("reading_cv", None)


@pytest.mark.parametrize("status", ["ready", "failed"])
def test_a_final_report_is_left_alone(status: str) -> None:
    db = FakeStore()
    report = add_report(db, status)

    assert fail_orphaned(db.new_uow) == 0

    assert report.status == status


def test_a_report_is_not_kept_alive_by_the_job_of_another_kind_or_subject() -> None:
    db = FakeStore()
    report = add_report(db)
    add_job(db, "analyze_template", report.id, "running")
    add_job(db, "generate_report", uuid4(), "running")

    fail_orphaned(db.new_uow)

    assert report.status == "failed"


def test_a_template_version_whose_job_is_dead_fails_with_its_code_as_note() -> None:
    db = FakeStore()
    version = add_version(db)
    add_job(db, "analyze_template", version.id, "dead", "AI_UNAVAILABLE")

    assert fail_orphaned(db.new_uow) == 1

    assert (version.status, version.note) == ("failed", "AI_UNAVAILABLE")


def test_template_versions_with_a_live_job_or_past_analysis_are_left_alone() -> None:
    db = FakeStore()
    working = add_version(db)
    add_job(db, "analyze_template", working.id, "pending")
    waiting = add_version(db, "pending_review")
    confirmed = add_version(db, "confirmed")

    assert fail_orphaned(db.new_uow) == 0

    assert [working.status, waiting.status, confirmed.status] == [
        "analyzing",
        "pending_review",
        "confirmed",
    ]


def test_it_logs_how_many_were_failed_and_nothing_else(caplog: pytest.LogCaptureFixture) -> None:
    db = FakeStore()
    add_report(db)
    add_report(db)
    add_version(db)

    with caplog.at_level(logging.INFO):
        assert fail_orphaned(db.new_uow) == 3

    assert "reports=2" in caplog.text and "template_versions=1" in caplog.text


def test_a_failure_is_logged_by_type_and_does_not_stop_the_worker(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db = FakeStore()
    add_report(db)

    def broken() -> object:
        raise ConnectionError("secret detail")

    with caplog.at_level(logging.WARNING):
        assert fail_orphaned(broken) == 0  # type: ignore[arg-type]

    assert "error_type=ConnectionError" in caplog.text
    assert "secret detail" not in caplog.text
