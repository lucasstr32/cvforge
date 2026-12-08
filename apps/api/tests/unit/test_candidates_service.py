"""Adding candidates from uploaded CVs, with an in-memory unit of work and a local store."""

import hashlib
import io
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

import pytest
from fakes import FakeStore, add_active_template

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Position
from reports_app.errors import AppError, ErrorCode
from reports_app.services.candidates import CandidateService, CvUpload
from reports_app.storage.local_blob_store import LocalBlobStore

ACTOR = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))


def pdf(text: str = "a") -> bytes:
    return b"%PDF-1.7 synthetic " + text.encode()


def upload(content: bytes, name: str | None = "cv.pdf") -> CvUpload:
    return CvUpload(io.BytesIO(content), name)


def stored_blobs(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


@pytest.fixture
def db() -> FakeStore:
    return FakeStore()


@pytest.fixture
def position(db: FakeStore) -> Position:
    add_active_template(db)
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    db.positions[position.id] = position
    return position


@pytest.fixture
def service(db: FakeStore, tmp_path: Path) -> CandidateService:
    return CandidateService(db.new_uow, LocalBlobStore(tmp_path))


def test_three_files_make_three_candidates_reports_and_jobs(
    service: CandidateService, db: FakeStore, position: Position, tmp_path: Path
) -> None:
    files = [upload(pdf(str(i)), f"cv{i}.pdf") for i in range(3)]

    result = service.add_from_uploads(position.id, files, ACTOR)

    assert [a.index for a in result.accepted] == [0, 1, 2]
    assert result.rejected == []
    assert len(db.candidates) == len(db.cv_documents) == len(db.reports) == len(db.jobs) == 3
    assert len(stored_blobs(tmp_path)) == 3


def test_what_is_saved_for_one_file(
    service: CandidateService, db: FakeStore, position: Position
) -> None:
    content = pdf("one")
    [accepted] = service.add_from_uploads(
        position.id, [upload(content, "../Ana Silva.pdf")], ACTOR
    ).accepted

    candidate = db.candidates[accepted.candidate_id]
    report = db.reports[accepted.report_id]
    cv = db.cv_documents[report.cv_document_id]
    [job] = db.jobs.values()
    assert candidate.position_id == position.id
    assert candidate.display_name is None
    assert cv.file_name == "Ana Silva.pdf"
    assert cv.sha256 == hashlib.sha256(content).hexdigest()
    assert cv.size_bytes == len(content)
    assert (report.status, report.requested_by, report.template_version_id) == (
        "queued",
        "oid-c",
        None,
    )
    assert (job.kind, job.subject_id) == ("generate_report", report.id)
    assert job.idempotency_key == f"generate_report:{report.id}"


def test_a_non_pdf_is_rejected_by_index_and_the_others_are_accepted(
    service: CandidateService, db: FakeStore, position: Position, tmp_path: Path
) -> None:
    files = [upload(pdf("a")), upload(b"not a pdf", "evil.pdf"), upload(pdf("c"))]

    result = service.add_from_uploads(position.id, files, ACTOR)

    assert [a.index for a in result.accepted] == [0, 2]
    assert [(r.index, r.code) for r in result.rejected] == [(1, ErrorCode.UNSUPPORTED_FILE)]
    assert len(db.candidates) == 2
    assert len(stored_blobs(tmp_path)) == 2


class BrokenStore(LocalBlobStore):
    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        raise OSError("secret/path/Ana Silva.pdf")


def test_a_store_failure_rejects_that_file_with_a_plain_code(
    db: FakeStore, position: Position, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = CandidateService(db.new_uow, BrokenStore(tmp_path))

    result = service.add_from_uploads(position.id, [upload(pdf())], ACTOR)

    assert result.accepted == []
    assert [(r.index, r.code) for r in result.rejected] == [(0, ErrorCode.STORAGE_UNAVAILABLE)]
    assert db.candidates == {}
    assert "Ana Silva" not in caplog.text


def test_a_database_failure_removes_the_stored_blob_and_is_not_hidden(
    service: CandidateService, db: FakeStore, position: Position, tmp_path: Path
) -> None:
    db.fail_commit = True

    with pytest.raises(RuntimeError):
        service.add_from_uploads(position.id, [upload(pdf())], ACTOR)

    assert stored_blobs(tmp_path) == []
    assert db.candidates == {}


def test_no_files_and_too_many_files_refuse_the_request(
    service: CandidateService, position: Position, tmp_path: Path
) -> None:
    with pytest.raises(AppError) as none:
        service.add_from_uploads(position.id, [], ACTOR)
    assert none.value.code == ErrorCode.INVALID_INPUT

    with pytest.raises(AppError) as many:
        service.add_from_uploads(position.id, [upload(pdf()) for _ in range(11)], ACTOR)
    assert many.value.code == ErrorCode.TOO_MANY_FILES
    assert stored_blobs(tmp_path) == []


def test_ten_files_are_accepted(service: CandidateService, position: Position) -> None:
    result = service.add_from_uploads(position.id, [upload(pdf(str(i))) for i in range(10)], ACTOR)
    assert len(result.accepted) == 10


def test_an_unknown_position_stores_nothing(service: CandidateService, tmp_path: Path) -> None:
    with pytest.raises(AppError) as error:
        service.add_from_uploads(uuid4(), [upload(pdf())], ACTOR)
    assert error.value.status_code == 404
    assert stored_blobs(tmp_path) == []
