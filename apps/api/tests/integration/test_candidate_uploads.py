"""Three uploaded CVs become three candidates, reports and jobs, in a real database."""

import io
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Position, TemplateVersion
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.candidates import CandidateService, CvUpload
from reports_app.storage.local_blob_store import LocalBlobStore

pytestmark = pytest.mark.integration

TABLES = "audit_events, jobs, reports, cv_documents, candidates, positions, template_versions"
ACTOR = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))

NewUow = Callable[[], SqlUnitOfWork]


def _empty_tables(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))


@pytest.fixture
def new_uow(migrated_schema: Engine, app_engine: Engine) -> Iterator[NewUow]:
    _empty_tables(migrated_schema)
    yield lambda: SqlUnitOfWork(app_engine)
    # This test commits a template in use. Leave nothing for tests that expect empty tables.
    _empty_tables(migrated_schema)


def test_three_files_make_three_candidates_reports_and_jobs(
    new_uow: NewUow, tmp_path: Path
) -> None:
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    version = TemplateVersion(
        uploaded_by="oid-m",
        blob_key="templates/t.docx",
        sha256="h",
        status="confirmed",
        number=1,
        is_active=True,
    )
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.positions.add(position)
        uow.commit()
    uploads = [
        CvUpload(io.BytesIO(b"%PDF-1.7 synthetic " + bytes([65 + i])), f"cv{i}.pdf")
        for i in range(3)
    ]

    result = CandidateService(new_uow, LocalBlobStore(tmp_path)).add_from_uploads(
        position.id, uploads, ACTOR
    )

    assert len(result.accepted) == 3
    assert result.rejected == []
    with new_uow() as uow:
        candidates = uow.candidates.list_for_position(position.id)
        reports = [uow.reports.get(a.report_id) for a in result.accepted]
        cvs = [uow.cv_documents.get_current(c.id) for c in candidates]
    assert len(candidates) == 3
    assert all(r is not None and r.status == "queued" for r in reports)
    assert sorted(cv.file_name for cv in cvs if cv) == ["cv0.pdf", "cv1.pdf", "cv2.pdf"]
    assert len([p for p in tmp_path.rglob("*.pdf")]) == 3
