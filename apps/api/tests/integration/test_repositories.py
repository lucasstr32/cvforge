"""Repositories and the unit of work, against a real Postgres.

Every test starts from empty tables (truncated by the schema owner) and commits for real, so
the cascade and rollback behaviour is the one production sees. Data is synthetic.
"""

import threading
from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from reports_app.domain.entities import (
    AuditEvent,
    Candidate,
    CvDocument,
    Job,
    Position,
    Report,
    TemplateVersion,
)
from reports_app.jobs.handlers import WorkerContext
from reports_app.jobs.handlers.generate_report import GenerateReportHandler
from reports_app.persistence.repositories import SqlTemplateVersionRepository
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.report_stop import ReportStopService

pytestmark = pytest.mark.integration

TABLES = "audit_events, jobs, reports, cv_documents, candidates, positions, template_versions"

NewUow = Callable[[], SqlUnitOfWork]


@pytest.fixture
def new_uow(migrated_schema: Engine, app_engine: Engine) -> NewUow:
    with migrated_schema.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    return lambda: SqlUnitOfWork(app_engine)


def make_version(*, status: str = "confirmed", active: bool = False) -> TemplateVersion:
    return TemplateVersion(
        uploaded_by="oid-1", blob_key="t/1", sha256="h", status=status, is_active=active
    )


def make_position(version: TemplateVersion | None = None) -> Position:
    return Position(
        job_title="Engineer",
        hiring_company="Acme",
        created_by_email="consultant@example.test",
        template_version_id=version.id if version else None,
    )


def seed_position_tree(new_uow: NewUow) -> tuple[Position, Candidate, CvDocument, Report]:
    """A position with one candidate, one CV and one report, all committed."""
    version = make_version()
    position = make_position(version)
    candidate = Candidate(position_id=position.id)
    cv = CvDocument(candidate_id=candidate.id, blob_key="c/1", sha256="h", size_bytes=10, pages=1)
    report = Report(
        candidate_id=candidate.id,
        cv_document_id=cv.id,
        template_version_id=version.id,
        requested_by="oid-1",
    )
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.positions.add(position)
        uow.candidates.add(candidate)
        uow.cv_documents.add(cv)
        uow.reports.add(report)
        uow.commit()
    return position, candidate, cv, report


def test_a_position_can_be_added_read_listed_and_changed(new_uow: NewUow) -> None:
    position = make_position()
    with new_uow() as uow:
        uow.positions.add(position)
        uow.commit()

    with new_uow() as uow:
        loaded = uow.positions.get(position.id)
        summaries = uow.positions.list()
        assert loaded is not None
        assert loaded.job_title == "Engineer"
        assert loaded.created_at is not None
        assert [s.id for s in summaries] == [position.id]

        loaded.job_title = "Senior Engineer"
        uow.positions.update(loaded)
        uow.commit()

    with new_uow() as uow:
        changed = uow.positions.get(position.id)
        assert changed is not None
        assert changed.job_title == "Senior Engineer"


def test_a_missing_position_is_none(new_uow: NewUow) -> None:
    with new_uow() as uow:
        assert uow.positions.get(uuid4()) is None


def test_deleting_a_position_removes_its_candidates_cvs_and_reports(new_uow: NewUow) -> None:
    position, candidate, cv, report = seed_position_tree(new_uow)

    with new_uow() as uow:
        assert uow.positions.delete(position.id) is True
        uow.commit()

    with new_uow() as uow:
        assert uow.positions.get(position.id) is None
        assert uow.candidates.get(candidate.id) is None
        assert uow.cv_documents.get(cv.id) is None
        assert uow.reports.get(report.id) is None


def test_deleting_a_missing_position_returns_false(new_uow: NewUow) -> None:
    with new_uow() as uow:
        assert uow.positions.delete(uuid4()) is False


def test_nothing_is_saved_without_a_commit(new_uow: NewUow) -> None:
    position = make_position()
    with new_uow() as uow:
        uow.positions.add(position)

    with new_uow() as uow:
        assert uow.positions.get(position.id) is None


def test_an_error_inside_the_block_rolls_everything_back(new_uow: NewUow) -> None:
    position = make_position()
    with pytest.raises(RuntimeError), new_uow() as uow:
        uow.positions.add(position)
        raise RuntimeError("boom")

    with new_uow() as uow:
        assert uow.positions.get(position.id) is None


def test_the_active_template_version_is_found_and_can_change(new_uow: NewUow) -> None:
    first, second = make_version(active=True), make_version()
    with new_uow() as uow:
        uow.template_versions.add(first)
        uow.template_versions.add(second)
        uow.commit()

    with new_uow() as uow:
        active = uow.template_versions.get_active()
        assert active is not None
        assert active.id == first.id

        # The partial unique index allows one active row, so deactivate before activating.
        first.is_active = False
        uow.template_versions.update(first)
        second.is_active = True
        uow.template_versions.update(second)
        uow.commit()

    with new_uow() as uow:
        now_active = uow.template_versions.get_active()
        assert now_active is not None
        assert now_active.id == second.id


def test_no_active_version_is_none(new_uow: NewUow) -> None:
    with new_uow() as uow:
        assert uow.template_versions.get_active() is None


def test_candidates_are_listed_per_position(new_uow: NewUow) -> None:
    position, candidate, _, _ = seed_position_tree(new_uow)

    with new_uow() as uow:
        assert [c.id for c in uow.candidates.list_for_position(position.id)] == [candidate.id]
        assert uow.candidates.list_for_position(uuid4()) == []


def test_a_cv_without_pages_and_a_report_without_a_template_are_stored(new_uow: NewUow) -> None:
    """Uploads queue a report before the worker reads the PDF or pins a template."""
    position = make_position()
    candidate = Candidate(position_id=position.id)
    cv = CvDocument(
        candidate_id=candidate.id, blob_key="c/1", sha256="h", size_bytes=10, file_name="a.pdf"
    )
    report = Report(candidate_id=candidate.id, cv_document_id=cv.id, requested_by="oid-1")
    with new_uow() as uow:
        uow.positions.add(position)
        uow.candidates.add(candidate)
        uow.cv_documents.add(cv)
        uow.reports.add(report)
        uow.commit()

    with new_uow() as uow:
        stored_cv = uow.cv_documents.get(cv.id)
        stored_report = uow.reports.get(report.id)
        assert stored_cv is not None
        assert stored_cv.file_name == "a.pdf"
        assert stored_cv.pages is None
        assert stored_report is not None
        assert stored_report.template_version_id is None


def test_the_current_cv_is_found_and_replaced(new_uow: NewUow) -> None:
    _, candidate, cv, _ = seed_position_tree(new_uow)
    newer = CvDocument(
        candidate_id=candidate.id, blob_key="c/2", sha256="h2", size_bytes=20, pages=2
    )

    with new_uow() as uow:
        current = uow.cv_documents.get_current(candidate.id)
        assert current is not None
        assert current.id == cv.id

        current.is_current = False
        uow.cv_documents.update(current)
        uow.cv_documents.add(newer)
        uow.commit()

    with new_uow() as uow:
        now_current = uow.cv_documents.get_current(candidate.id)
        assert now_current is not None
        assert now_current.id == newer.id


def test_reports_are_listed_per_position_and_can_change_status(new_uow: NewUow) -> None:
    position, _, _, report = seed_position_tree(new_uow)

    with new_uow() as uow:
        listed = uow.reports.list_for_position(position.id)
        assert [r.id for r in listed] == [report.id]
        assert listed[0].status == "queued"

        listed[0].status = "ready"
        listed[0].extraction = {"name": "Synthetic Person"}
        uow.reports.update(listed[0])
        uow.commit()

    with new_uow() as uow:
        loaded = uow.reports.get(report.id)
        assert loaded is not None
        assert loaded.status == "ready"
        assert loaded.extraction == {"name": "Synthetic Person"}


def test_a_job_with_a_repeated_idempotency_key_is_not_added_twice(new_uow: NewUow) -> None:
    subject: UUID = uuid4()
    first = Job(kind="generate_report", subject_id=subject, idempotency_key="generate:1")
    again = Job(kind="generate_report", subject_id=subject, idempotency_key="generate:1")

    with new_uow() as uow:
        assert uow.jobs.add_if_new(first) is True
        assert uow.jobs.add_if_new(again) is False
        uow.commit()

    with new_uow() as uow:
        stored = uow.jobs.get(first.id)
        assert stored is not None
        assert stored.state == "pending"
        assert stored.run_after is not None
        assert uow.jobs.get(again.id) is None


def test_a_job_keeps_the_correlation_id_of_its_request(new_uow: NewUow) -> None:
    given = "6f1c2b8e-1d2a-4c3b-9e8f-0a1b2c3d4e5f"
    job = Job(
        kind="generate_report",
        subject_id=uuid4(),
        idempotency_key="generate:2",
        correlation_id=given,
    )

    with new_uow() as uow:
        uow.jobs.add_if_new(job)
        uow.commit()

    with new_uow() as uow:
        stored = uow.jobs.get(job.id)
        assert stored is not None
        assert stored.correlation_id == given


def test_an_audit_event_is_stored(new_uow: NewUow, app_engine: Engine) -> None:
    event = AuditEvent(
        actor_oid="oid-1",
        action="template.confirm",
        entity_type="template_version",
        entity_id=uuid4(),
        details={"number": 2},
    )
    with new_uow() as uow:
        uow.audit.add(event)
        uow.commit()

    with app_engine.connect() as connection:
        count = connection.execute(text("SELECT count(*) FROM audit_events")).scalar_one()
    assert count == 1


def test_the_current_cvs_of_a_position_leave_out_old_ones_and_other_positions(
    new_uow: NewUow,
) -> None:
    position, candidate, cv, _ = seed_position_tree(new_uow)
    seed_position_tree(new_uow)  # another position, with its own candidate and CV
    newer = CvDocument(
        candidate_id=candidate.id, blob_key="c/2", sha256="h2", size_bytes=20, file_name="new.pdf"
    )
    with new_uow() as uow:
        cv.is_current = False
        uow.cv_documents.update(cv)
        uow.cv_documents.add(newer)
        uow.commit()

    with new_uow() as uow:
        assert [c.id for c in uow.cv_documents.list_current_for_position(position.id)] == [newer.id]


def test_a_report_status_change_applies_only_from_the_expected_status(new_uow: NewUow) -> None:
    _, _, _, report = seed_position_tree(new_uow)

    with new_uow() as uow:
        assert uow.reports.transition(report.id, ["queued"], "reading_cv", None) is True
        uow.commit()
    with new_uow() as uow:
        # A late duplicate of the same change finds the status already moved on.
        assert uow.reports.transition(report.id, ["queued"], "reading_cv", None) is False
        assert uow.reports.transition(uuid4(), ["queued"], "reading_cv", None) is False
        uow.commit()
    with new_uow() as uow:
        assert uow.reports.transition(report.id, ["reading_cv"], "failed", "NOT_A_CV") is True
        uow.commit()

    with new_uow() as uow:
        saved = uow.reports.get(report.id)
        assert saved is not None
        assert (saved.status, saved.error_code) == ("failed", "NOT_A_CV")


def add_job(
    new_uow: NewUow, kind: str, subject_id: UUID, state: str = "pending", code: str | None = None
) -> Job:
    job = Job(
        kind=kind,
        subject_id=subject_id,
        idempotency_key=f"{kind}:{subject_id}",
        state=state,
        locked_by="worker-1" if state == "running" else None,
        last_error_code=code,
    )
    with new_uow() as uow:
        uow.jobs.add_if_new(job)
        uow.commit()
    return job


def job_state(new_uow: NewUow, job: Job) -> tuple[str, str | None]:
    with new_uow() as uow:
        saved = uow.jobs.get(job.id)
    assert saved is not None
    return saved.state, saved.last_error_code


def test_marking_a_job_dead_needs_the_lease_and_is_final(new_uow: NewUow) -> None:
    job = add_job(new_uow, "generate_report", uuid4(), "running")

    with new_uow() as uow:
        assert uow.jobs.mark_dead(job.id, "worker-2", "NOT_A_CV") is False  # not the holder
        uow.commit()
    assert job_state(new_uow, job) == ("running", None)
    with new_uow() as uow:
        assert uow.jobs.mark_dead(job.id, "worker-1", "NOT_A_CV") is True
        uow.commit()
    assert job_state(new_uow, job) == ("dead", "NOT_A_CV")
    with new_uow() as uow:
        assert uow.jobs.mark_dead(job.id, "worker-1", "NOT_A_CV") is False  # only once


def test_a_dead_job_and_a_failed_give_up_in_one_unit_of_work_roll_back_together(
    new_uow: NewUow,
) -> None:
    _, _, _, report = seed_position_tree(new_uow)
    job = add_job(new_uow, "generate_report", report.id, "running")

    with pytest.raises(RuntimeError), new_uow() as uow:
        assert uow.jobs.mark_dead(job.id, "worker-1", "INTERNAL") is True
        assert uow.reports.transition(report.id, ["queued"], "failed", "INTERNAL") is True
        raise RuntimeError("the give-up failed after its writes")

    assert job_state(new_uow, job) == ("running", None)
    with new_uow() as uow:
        saved = uow.reports.get(report.id)
    assert saved is not None and (saved.status, saved.error_code) == ("queued", None)


def _report_states(new_uow: NewUow, ids: list[UUID]) -> list[tuple[str, str | None]]:
    with new_uow() as uow:
        saved = [uow.reports.get(i) for i in ids]
    return [(r.status, r.error_code) for r in saved if r is not None]


def _add_reports(new_uow: NewUow, count: int, status: str) -> list[UUID]:
    _, candidate, cv, first = seed_position_tree(new_uow)
    ids = [first.id]
    with new_uow() as uow:
        uow.reports.transition(
            first.id, ["queued"], status, "INTERNAL" if status == "failed" else None
        )
        for _ in range(count - 1):
            report = Report(
                candidate_id=candidate.id,
                cv_document_id=cv.id,
                requested_by="oid-1",
                status=status,
                error_code="INTERNAL" if status == "failed" else None,
            )
            uow.reports.add(report)
            ids.append(report.id)
        uow.commit()
    return ids


def test_a_report_whose_job_is_dead_is_failed_with_the_code_of_the_job(new_uow: NewUow) -> None:
    [report_id] = _add_reports(new_uow, 1, "extracting")
    add_job(new_uow, "generate_report", report_id, "dead", "NOT_A_CV")

    with new_uow() as uow:
        assert uow.reports.fail_without_live_job() == 1
        uow.commit()

    assert _report_states(new_uow, [report_id]) == [("failed", "NOT_A_CV")]


def test_a_report_with_no_job_is_failed_as_internal(new_uow: NewUow) -> None:
    [report_id] = _add_reports(new_uow, 1, "queued")

    with new_uow() as uow:
        assert uow.reports.fail_without_live_job() == 1
        uow.commit()

    assert _report_states(new_uow, [report_id]) == [("failed", "INTERNAL")]


@pytest.mark.parametrize("state", ["pending", "running"])
def test_a_report_with_a_live_job_is_not_failed(new_uow: NewUow, state: str) -> None:
    [report_id] = _add_reports(new_uow, 1, "reading_cv")
    add_job(new_uow, "generate_report", report_id, state)

    with new_uow() as uow:
        assert uow.reports.fail_without_live_job() == 0
        uow.commit()

    assert _report_states(new_uow, [report_id]) == [("reading_cv", None)]


def test_a_ready_report_is_not_failed_even_without_a_live_job(new_uow: NewUow) -> None:
    [report_id] = _add_reports(new_uow, 1, "queued")
    with new_uow() as uow:
        uow.reports.transition(report_id, ["queued"], "reading_cv", None)
        uow.reports.transition(report_id, ["reading_cv"], "extracting", None)
        uow.reports.transition(report_id, ["extracting"], "rendering", None)
        uow.reports.transition(report_id, ["rendering"], "ready", None)
        uow.commit()
    add_job(new_uow, "generate_report", report_id, "done")

    with new_uow() as uow:
        assert uow.reports.fail_without_live_job() == 0
        uow.commit()

    assert _report_states(new_uow, [report_id]) == [("ready", None)]


def _version_states(new_uow: NewUow, ids: list[UUID]) -> list[tuple[str, str | None]]:
    with new_uow() as uow:
        saved = [uow.template_versions.get(i) for i in ids]
    return [(v.status, v.note) for v in saved if v is not None]


def _add_version(new_uow: NewUow, status: str) -> UUID:
    version = make_version(status=status)
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.commit()
    return version.id


def test_template_versions_stuck_in_analyzing_are_failed_and_the_rest_left_alone(
    new_uow: NewUow,
) -> None:
    dead, nothing, live, review = (
        _add_version(new_uow, s) for s in ("analyzing", "analyzing", "analyzing", "pending_review")
    )
    add_job(new_uow, "analyze_template", dead, "dead", "AI_UNAVAILABLE")
    add_job(new_uow, "analyze_template", live, "running")

    with new_uow() as uow:
        assert uow.template_versions.fail_without_live_job() == 2
        uow.commit()

    assert _version_states(new_uow, [dead, nothing, live, review]) == [
        ("failed", "AI_UNAVAILABLE"),
        ("failed", "INTERNAL"),
        ("analyzing", None),
        ("pending_review", None),
    ]


def test_a_template_status_change_applies_only_from_the_expected_status(new_uow: NewUow) -> None:
    version_id = _add_version(new_uow, "analyzing")

    with new_uow() as uow:
        assert (
            uow.template_versions.transition(
                version_id, ["analyzing"], "pending_review", template_map={"fields": []}
            )
            is True
        )
        assert uow.template_versions.transition(uuid4(), ["analyzing"], "failed", note="X") is False
        uow.commit()

    with new_uow() as uow:
        saved = uow.template_versions.get(version_id)
    assert saved is not None
    assert (saved.status, saved.template_map) == ("pending_review", {"fields": []})


def test_a_stale_analyzer_save_after_a_committed_delete_changes_nothing(new_uow: NewUow) -> None:
    version_id = _add_version(new_uow, "analyzing")
    with new_uow() as analyzer:  # the analyzer's unit of work is open while the model works
        with new_uow() as manager:
            assert manager.template_versions.discard(version_id) is True
            manager.commit()

        saved = analyzer.template_versions.transition(
            version_id, ["analyzing"], "pending_review", template_map={"fields": []}
        )
        analyzer.commit()

    assert saved is False
    with new_uow() as uow:
        version = uow.template_versions.get(version_id)
    assert version is not None
    assert (version.status, version.template_map) == ("cancelled", None)


def test_the_version_in_use_is_not_discarded(new_uow: NewUow) -> None:
    version = make_version(active=True)
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.commit()

    with new_uow() as uow:
        assert uow.template_versions.discard(version.id) is False
        assert uow.template_versions.discard(uuid4()) is False
        uow.commit()

    with new_uow() as uow:
        active = uow.template_versions.get_active()
    assert active is not None and active.id == version.id


def test_a_discarded_version_loses_its_content_and_keeps_its_reports(
    new_uow: NewUow, app_engine: Engine
) -> None:
    _, _, _, report = seed_position_tree(new_uow)
    version = make_version()
    version.template_map, version.extraction_schema = {"fields": []}, {"properties": {}}
    with new_uow() as uow:
        uow.template_versions.add(version)
        report.template_version_id = version.id
        uow.reports.update(report)
        uow.commit()

    with new_uow() as uow:
        assert uow.template_versions.discard(version.id) is True
        assert uow.template_versions.discard(version.id) is False  # only once
        uow.commit()

    with new_uow() as uow:
        kept = uow.reports.get(report.id)
        assert kept is not None and kept.template_version_id == version.id
        assert version.id not in [v.id for v in uow.template_versions.list_existing()]
    with app_engine.connect() as connection:  # SQL NULL, not a JSON null
        empty = connection.execute(
            text(
                "SELECT template_map IS NULL AND extraction_schema IS NULL "
                "FROM template_versions WHERE id = :id"
            ),
            {"id": version.id},
        ).scalar_one()
    assert empty is True


def test_unfinished_versions_are_listed_before_the_confirmed_ones(new_uow: NewUow) -> None:
    first, second = make_version(), make_version()
    first.number, second.number = 1, 2
    with new_uow() as uow:
        uow.template_versions.add(first)
        uow.template_versions.add(second)
        uow.commit()
    failed = _add_version(new_uow, "failed")
    analyzing = _add_version(new_uow, "analyzing")
    _add_version(new_uow, "cancelled")

    with new_uow() as uow:
        listed = [v.id for v in uow.template_versions.list_existing()]

    assert listed == [analyzing, failed, second.id, first.id]


# Stopping a job.


def test_stopping_marks_the_live_jobs_of_the_subject_dead_and_clears_the_lease(
    new_uow: NewUow,
) -> None:
    subject = uuid4()
    running = add_job(new_uow, "analyze_template", subject, "running")
    pending = Job("analyze_template", subject, f"analyze_template:{subject}:again")
    other_subject = add_job(new_uow, "analyze_template", uuid4(), "running")
    other_kind = add_job(new_uow, "generate_report", subject, "pending")
    with new_uow() as uow:
        uow.jobs.add_if_new(pending)
        assert uow.jobs.stop("analyze_template", subject) is True
        uow.commit()

    assert job_state(new_uow, running) == ("dead", "STOPPED")
    assert job_state(new_uow, pending) == ("dead", "STOPPED")
    assert job_state(new_uow, other_subject) == ("running", None)
    assert job_state(new_uow, other_kind) == ("pending", None)
    with new_uow() as uow:
        stopped = uow.jobs.get(running.id)
    assert stopped is not None and (stopped.locked_by, stopped.locked_until) == (None, None)


def test_stopping_changes_nothing_for_finished_jobs_or_no_job(new_uow: NewUow) -> None:
    subject = uuid4()
    done = add_job(new_uow, "generate_report", subject, "done")

    with new_uow() as uow:
        assert uow.jobs.stop("generate_report", subject) is False
        assert uow.jobs.stop("generate_report", uuid4()) is False
        uow.commit()

    assert job_state(new_uow, done) == ("done", None)


def test_a_stopped_job_is_no_longer_held_and_its_old_worker_cannot_change_it(
    new_uow: NewUow,
) -> None:
    job = add_job(new_uow, "analyze_template", uuid4(), "running")
    with new_uow() as uow:
        assert uow.jobs.is_held(job.id, "worker-1") is True
        assert uow.jobs.is_held(job.id, "worker-2") is False
        assert uow.jobs.is_held(uuid4(), "worker-1") is False
        assert uow.jobs.stop("analyze_template", job.subject_id) is True
        uow.commit()

    with new_uow() as uow:
        assert uow.jobs.is_held(job.id, "worker-1") is False
        assert uow.jobs.lock_held(job.id, "worker-1") is False
        assert uow.jobs.mark_dead(job.id, "worker-1", "INTERNAL") is False  # the lease is gone
        uow.commit()
    assert job_state(new_uow, job) == ("dead", "STOPPED")


def test_a_stop_waits_for_the_save_that_holds_the_job_lock(new_uow: NewUow) -> None:
    job = add_job(new_uow, "analyze_template", uuid4(), "running")
    stop_returned = threading.Event()
    results: list[bool] = []

    def stop() -> None:
        with new_uow() as uow:
            results.append(uow.jobs.stop("analyze_template", job.subject_id))
            uow.commit()
        stop_returned.set()

    with new_uow() as saver:
        assert saver.jobs.lock_held(job.id, "worker-1") is True  # the worker starts its save
        thread = threading.Thread(target=stop)
        thread.start()
        assert not stop_returned.wait(0.5)  # the stop waits for the row lock
        saver.commit()
    thread.join(10)

    assert stop_returned.is_set() and results == [True]
    assert job_state(new_uow, job) == ("dead", "STOPPED")


def test_a_save_that_starts_after_a_committed_stop_finds_the_lease_gone(new_uow: NewUow) -> None:
    job = add_job(new_uow, "analyze_template", uuid4(), "running")

    with new_uow() as old_run:  # the old run's transaction is open while its model call ends
        with new_uow() as stopper:
            assert stopper.jobs.stop("analyze_template", job.subject_id) is True
            stopper.commit()
        assert old_run.jobs.lock_held(job.id, "worker-1") is False


def test_a_stop_between_the_load_and_the_first_save_of_a_report_is_not_undone(
    new_uow: NewUow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, _, report = seed_position_tree(new_uow)
    with new_uow() as uow:
        uow.template_versions.add(make_version(active=True))
        uow.commit()
    job = add_job(new_uow, "generate_report", report.id, "running")
    real_get_active = SqlTemplateVersionRepository.get_active

    def stop_then_get_active(self: SqlTemplateVersionRepository) -> TemplateVersion | None:
        ReportStopService(new_uow).stop(report.id)  # the worker has loaded the report by now
        return real_get_active(self)

    monkeypatch.setattr(SqlTemplateVersionRepository, "get_active", stop_then_get_active)
    # No files and no model: the run must end before it needs them.
    handler = GenerateReportHandler(new_uow, None, None)  # type: ignore[arg-type]

    handler.handle(job, WorkerContext(worker_id="worker-1"))

    with new_uow() as uow:
        saved = uow.reports.get(report.id)
    assert saved is not None
    assert (saved.status, saved.error_code) == ("failed", "STOPPED")


# Name and description.


def test_the_details_are_written_alone_and_not_for_a_deleted_version(new_uow: NewUow) -> None:
    version_id = _add_version(new_uow, "analyzing")
    with new_uow() as uow:
        assert uow.template_versions.update_details(version_id, "Board report", "For the board")
        uow.commit()

    with new_uow() as uow:
        saved = uow.template_versions.get(version_id)
        assert saved is not None
        assert (saved.name, saved.description, saved.status) == (
            "Board report",
            "For the board",
            "analyzing",
        )
        assert uow.template_versions.update_details(version_id, None, None) is True
        assert uow.template_versions.update_details(uuid4(), "x", "y") is False
        uow.commit()
    with new_uow() as uow:
        cleared = uow.template_versions.get(version_id)
        assert cleared is not None and (cleared.name, cleared.description) == (None, None)
        assert uow.template_versions.discard(version_id) is True
        assert uow.template_versions.update_details(version_id, "x", "y") is False
        uow.commit()


def test_clearing_the_details_stores_sql_null(new_uow: NewUow, app_engine: Engine) -> None:
    version_id = _add_version(new_uow, "analyzing")
    with new_uow() as uow:
        uow.template_versions.update_details(version_id, "Name", "Text")
        uow.template_versions.update_details(version_id, None, None)
        uow.commit()

    with app_engine.connect() as connection:
        empty = connection.execute(
            text(
                "SELECT name IS NULL AND description IS NULL FROM template_versions WHERE id = :i"
            ),
            {"i": version_id},
        ).scalar_one()
    assert empty is True


def test_a_discarded_version_loses_its_name_and_description(new_uow: NewUow) -> None:
    version_id = _add_version(new_uow, "failed")
    with new_uow() as uow:
        uow.template_versions.update_details(version_id, "Name", "Text")
        uow.commit()

    with new_uow() as uow:
        assert uow.template_versions.discard(version_id) is True
        uow.commit()

    with new_uow() as uow:
        saved = uow.template_versions.get(version_id)
    assert saved is not None and (saved.name, saved.description) == (None, None)


def test_a_rename_made_during_a_confirm_is_not_overwritten_by_the_confirm(
    new_uow: NewUow,
) -> None:
    """`update` writes the version as it was loaded, so it must leave out the name and the
    description. Only `update_details` writes them."""
    version = make_version(status="pending_review")
    version.name = "First name"
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.commit()

    with new_uow() as confirm:
        loaded = confirm.template_versions.get(version.id)  # loaded with the first name
        assert loaded is not None
        with new_uow() as editor:
            assert editor.template_versions.update_details(version.id, "Renamed", "Text")
            editor.commit()
        assert confirm.template_versions.transition(version.id, ["pending_review"], "confirmed")
        loaded.status, loaded.number = "confirmed", 1
        confirm.template_versions.update(loaded)  # the whole entity, as `confirm` does
        confirm.commit()

    with new_uow() as uow:
        saved = uow.template_versions.get(version.id)
    assert saved is not None
    assert (saved.status, saved.name, saved.description) == ("confirmed", "Renamed", "Text")


def test_the_migration_added_two_nullable_text_columns(app_engine: Engine) -> None:
    with app_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_name = 'template_versions' AND column_name IN ('name', 'description')"
                " ORDER BY column_name"
            )
        ).all()
    assert [tuple(row) for row in rows] == [
        ("description", "text", "YES"),
        ("name", "text", "YES"),
    ]
