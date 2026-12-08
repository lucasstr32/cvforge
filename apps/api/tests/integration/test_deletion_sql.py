"""Deleting a candidate in a real database: rows and blobs are gone, the audit row has only IDs."""

import io
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.deletion import DeletionService
from reports_app.storage.local_blob_store import LocalBlobStore

pytestmark = pytest.mark.integration

TABLES = "audit_events, jobs, reports, cv_documents, candidates, positions, template_versions"
ACTOR = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))

NewUow = Callable[[], SqlUnitOfWork]


def _empty_tables(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))


@pytest.fixture
def new_uow(migrated_schema: Engine, app_engine: Engine) -> Iterator[NewUow]:
    _empty_tables(migrated_schema)
    yield lambda: SqlUnitOfWork(app_engine)
    _empty_tables(migrated_schema)


def _add_candidate(uow: SqlUnitOfWork, store: LocalBlobStore, position: Position) -> Candidate:
    """A candidate with a CV and a ready report, both with a blob."""
    candidate = Candidate(position_id=position.id, display_name="Ada Example")
    uow.candidates.add(candidate)
    cv = CvDocument(candidate.id, f"cvs/{candidate.id}.pdf", "sha", 10)
    uow.cv_documents.add(cv)
    report = Report(candidate.id, cv.id, "oid-1", status="ready")
    report.blob_key = f"reports/{report.id}.docx"
    uow.reports.add(report)
    store.put(cv.blob_key, io.BytesIO(b"cv"), "application/pdf")
    store.put(report.blob_key, io.BytesIO(b"report"), "application/octet-stream")
    return candidate


def test_deleting_a_candidate_leaves_nothing_of_theirs(new_uow: NewUow, tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    with new_uow() as uow:
        uow.positions.add(position)
        gone = _add_candidate(uow, store, position)
        kept = _add_candidate(uow, store, position)
        uow.commit()

    DeletionService(new_uow, store).delete_candidate(gone.id, ACTOR)

    with new_uow() as uow:
        assert uow.candidates.get(gone.id) is None
        assert uow.candidates.get(kept.id) is not None
        assert uow.cv_documents.list_for_candidate(gone.id) == []
        assert uow.reports.list_for_candidate(gone.id) == []
    assert len(list(tmp_path.rglob("*.*"))) == 2  # the kept candidate's CV and report
    with new_uow() as uow:
        # The audit table has no read method, so look at it with the app's own connection.
        row = uow._session.execute(  # noqa: SLF001
            text("SELECT action, entity_id, details FROM audit_events")
        ).one()
    assert row.action == "candidate.delete"
    assert row.entity_id == gone.id
    assert row.details == {
        "position_id": str(position.id),
        "cv_count": 1,
        "report_count": 1,
    }


def test_deleting_a_position_leaves_no_row_or_blob_behind(new_uow: NewUow, tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    with new_uow() as uow:
        uow.positions.add(position)
        for _ in range(3):
            _add_candidate(uow, store, position)
        uow.commit()

    summary = DeletionService(new_uow, store).delete_position(position.id, ACTOR)

    assert (summary.candidates, summary.cvs, summary.reports) == (3, 3, 3)
    with new_uow() as uow:
        counts = uow._session.execute(  # noqa: SLF001
            text(
                "SELECT (SELECT count(*) FROM positions), (SELECT count(*) FROM candidates), "
                "(SELECT count(*) FROM cv_documents), (SELECT count(*) FROM reports)"
            )
        ).one()
        audit = uow._session.execute(  # noqa: SLF001
            text("SELECT action, entity_id, details FROM audit_events")
        ).one()
    assert tuple(counts) == (0, 0, 0, 0)
    assert list(tmp_path.rglob("*.*")) == []
    assert audit.action == "position.delete" and audit.entity_id == position.id
    assert audit.details == {"candidate_count": 3, "cv_count": 3, "report_count": 3}
