"""Repositories and the unit of work, against a real Postgres.

Every test starts from empty tables (truncated by the schema owner) and commits for real, so
the cascade and rollback behaviour is the one production sees. Data is synthetic.
"""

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
from reports_app.persistence.uow import SqlUnitOfWork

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
