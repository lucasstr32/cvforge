"""Report status moves: only along the allowed paths, and a late duplicate is ignored."""

from uuid import uuid4

import pytest
from fakes import FakeReports

from reports_app.domain.entities import Report
from reports_app.services.report_status import move_report


def make_reports(status: str) -> tuple[FakeReports, Report]:
    report = Report(
        candidate_id=uuid4(), cv_document_id=uuid4(), requested_by="oid-1", status=status
    )
    return FakeReports({report.id: report}, {}), report


def test_the_normal_path_moves_forward_one_step_at_a_time() -> None:
    reports, report = make_reports("queued")

    for step in ("reading_cv", "extracting", "rendering", "ready"):
        assert move_report(reports, report.id, step) is True
        assert report.status == step


def test_a_late_duplicate_cannot_move_a_ready_report_back() -> None:
    reports, report = make_reports("ready")

    assert move_report(reports, report.id, "extracting") is False
    assert move_report(reports, report.id, "failed", "AI_BUSY") is False

    assert report.status == "ready"
    assert report.error_code is None


def test_a_duplicate_of_a_step_already_passed_changes_nothing() -> None:
    reports, report = make_reports("rendering")

    assert move_report(reports, report.id, "extracting") is False
    assert report.status == "rendering"


def test_failing_records_the_error_code_and_it_is_final() -> None:
    reports, report = make_reports("extracting")

    assert move_report(reports, report.id, "failed", "NOT_A_CV") is True
    assert (report.status, report.error_code) == ("failed", "NOT_A_CV")
    assert move_report(reports, report.id, "queued") is False


def test_a_working_report_can_go_back_to_queued_and_loses_nothing_else() -> None:
    reports, report = make_reports("extracting")

    assert move_report(reports, report.id, "queued") is True
    assert report.status == "queued"


def test_an_unknown_report_is_ignored() -> None:
    reports, _ = make_reports("queued")

    assert move_report(reports, uuid4(), "reading_cv") is False


def test_a_failure_needs_a_code_and_other_moves_must_not_have_one() -> None:
    reports, report = make_reports("queued")

    with pytest.raises(ValueError):
        move_report(reports, report.id, "failed")
    with pytest.raises(ValueError):
        move_report(reports, report.id, "reading_cv", "AI_BUSY")
    with pytest.raises(ValueError):
        move_report(reports, report.id, "archived")
