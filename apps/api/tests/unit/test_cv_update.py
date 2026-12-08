"""Replacing a candidate's CV: service level, in-memory rows and blobs."""

import io
from uuid import UUID, uuid4

import pytest
from fakes import FakeStore, InMemoryBlobStore, add_active_template

from reports_app.domain.entities import Candidate, CvDocument, Position, Report
from reports_app.errors import AppError, ErrorCode
from reports_app.services.candidates import CandidateService, CvUpload


def pdf(text: str) -> bytes:
    return b"%PDF-1.7 synthetic " + text.encode()


def upload(content: bytes) -> CvUpload:
    return CvUpload(io.BytesIO(content), "new.pdf")


class Setup:
    def __init__(self, status: str) -> None:
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.service = CandidateService(self.db.new_uow, self.blobs)
        add_active_template(self.db)
        position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y")
        self.db.positions[position.id] = position
        candidate = Candidate(position_id=position.id)
        self.db.candidates[candidate.id] = candidate
        self.candidate_id: UUID = candidate.id
        self.blobs.blobs["cvs/old"] = pdf("old")
        self.old_cv = CvDocument(candidate.id, "cvs/old", "sha", 10)
        self.db.cv_documents[self.old_cv.id] = self.old_cv
        self.report = Report(candidate.id, self.old_cv.id, "oid-1", status=status)
        self.db.reports[self.report.id] = self.report


@pytest.fixture
def ready() -> Setup:
    return Setup("ready")


def test_the_new_cv_becomes_current_and_the_old_blob_is_deleted(ready: Setup) -> None:
    ready.service.update_cv(ready.candidate_id, upload(pdf("new")))

    current = [cv for cv in ready.db.cv_documents.values() if cv.is_current]
    assert len(current) == 1 and current[0].id != ready.old_cv.id
    assert ready.old_cv.is_current is False
    assert "cvs/old" not in ready.blobs.blobs
    assert current[0].blob_key in ready.blobs.blobs


def test_the_latest_report_is_outdated_and_no_report_is_created(ready: Setup) -> None:
    ready.service.update_cv(ready.candidate_id, upload(pdf("new")))

    assert ready.report.is_outdated is True
    assert len(ready.db.reports) == 1
    assert ready.db.jobs == {}


@pytest.mark.parametrize("status", ["queued", "reading_cv", "extracting", "rendering"])
def test_a_report_in_progress_gives_409_and_changes_nothing(status: str) -> None:
    setup = Setup(status)

    with pytest.raises(AppError) as error:
        setup.service.update_cv(setup.candidate_id, upload(pdf("new")))

    assert error.value.code == ErrorCode.INVALID_STATE
    assert setup.old_cv.is_current and not setup.report.is_outdated
    assert list(setup.blobs.blobs) == ["cvs/old"]


def test_an_unknown_candidate_is_not_found(ready: Setup) -> None:
    with pytest.raises(AppError) as error:
        ready.service.update_cv(uuid4(), upload(pdf("new")))

    assert error.value.code == ErrorCode.NOT_FOUND


def test_a_bad_file_keeps_the_old_cv(ready: Setup) -> None:
    with pytest.raises(AppError) as error:
        ready.service.update_cv(ready.candidate_id, upload(b"not a cv"))

    assert error.value.code == ErrorCode.UNSUPPORTED_FILE
    assert ready.old_cv.is_current and "cvs/old" in ready.blobs.blobs


def test_a_failed_commit_removes_the_new_blob_and_keeps_the_old_one(ready: Setup) -> None:
    ready.db.fail_commit = True

    with pytest.raises(RuntimeError):
        ready.service.update_cv(ready.candidate_id, upload(pdf("new")))

    assert list(ready.blobs.blobs) == ["cvs/old"]  # the new blob is removed, the old one stays


def test_a_candidate_with_no_report_yet_is_updated_too(ready: Setup) -> None:
    ready.db.reports.clear()

    ready.service.update_cv(ready.candidate_id, upload(pdf("new")))

    assert ready.old_cv.is_current is False
