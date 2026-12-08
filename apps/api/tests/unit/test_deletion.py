"""Deleting a candidate with everything that belongs to them."""

import logging
from uuid import uuid4

import pytest
from fakes import FakeCandidates, FakePositions, FakeStore, InMemoryBlobStore

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report
from reports_app.errors import AppError, ErrorCode
from reports_app.services.deletion import DeletionService

ACTOR = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class Setup:
    """One position, with a candidate who has an old and a current CV and two reports."""

    def __init__(self) -> None:
        self.db = FakeStore()
        self.blobs = InMemoryBlobStore()
        self.position = Position(job_title="Engineer", hiring_company="A", created_by_email="x@y")
        self.db.positions[self.position.id] = self.position
        self.candidate = self.add_candidate()
        self.service = DeletionService(self.db.new_uow, self.blobs)

    def add_candidate(self) -> Candidate:
        """A candidate with an old CV, a current CV, an old report and a ready report."""
        candidate = Candidate(position_id=self.position.id, display_name="Ada Example")
        self.db.candidates[candidate.id] = candidate
        old_cv = self.add_cv(candidate, is_current=False)
        cv = self.add_cv(candidate, is_current=True)
        self.add_report(candidate, old_cv, ready=True)
        self.add_report(candidate, cv, ready=True)
        return candidate

    def add_cv(self, candidate: Candidate, *, is_current: bool) -> CvDocument:
        key = f"cvs/{uuid4()}.pdf"
        cv = CvDocument(candidate.id, key, "sha", 10, is_current=is_current)
        self.db.cv_documents[cv.id] = cv
        self.blobs.blobs[key] = b"cv"
        return cv

    def add_report(self, candidate: Candidate, cv: CvDocument, *, ready: bool) -> Report:
        key = f"reports/{uuid4()}.docx" if ready else None
        report = Report(candidate.id, cv.id, "oid-1", status="ready" if ready else "failed")
        report.blob_key = key
        self.db.reports[report.id] = report
        if key:
            self.blobs.blobs[key] = b"report"
        return report


def test_deleting_a_candidate_removes_their_rows_and_blobs() -> None:
    setup = Setup()
    other = setup.add_candidate()  # must stay untouched

    summary = setup.service.delete_candidate(setup.candidate.id, ACTOR)

    assert set(setup.db.candidates) == {other.id}
    assert {cv.candidate_id for cv in setup.db.cv_documents.values()} == {other.id}
    assert {r.candidate_id for r in setup.db.reports.values()} == {other.id}
    assert len(setup.blobs.blobs) == 4  # the other candidate's 2 CVs and 2 reports
    assert (summary.candidates, summary.cvs, summary.reports) == (1, 2, 2)


def test_the_audit_event_has_only_ids_and_counts() -> None:
    setup = Setup()

    setup.service.delete_candidate(setup.candidate.id, ACTOR)

    [event] = setup.db.audit_events
    assert (event.actor_oid, event.action) == ("oid-m", "candidate.delete")
    assert (event.entity_type, event.entity_id) == ("candidate", setup.candidate.id)
    assert event.details == {
        "position_id": str(setup.position.id),
        "cv_count": 2,
        "report_count": 2,
    }
    assert "Ada" not in str(event)


def test_an_unknown_candidate_is_not_found_and_nothing_is_deleted() -> None:
    setup = Setup()

    with pytest.raises(AppError) as error:
        setup.service.delete_candidate(uuid4(), ACTOR)

    assert error.value.code == ErrorCode.NOT_FOUND
    assert len(setup.blobs.blobs) == 4 and not setup.db.audit_events


def test_when_the_database_fails_no_blob_is_deleted() -> None:
    setup = Setup()
    setup.db.fail_commit = True

    with pytest.raises(RuntimeError):
        setup.service.delete_candidate(setup.candidate.id, ACTOR)

    assert len(setup.blobs.blobs) == 4 and setup.candidate.id in setup.db.candidates


def _position_with_three_candidates(setup: Setup) -> Position:
    """Three candidates and five reports, in a new position. Candidate one has an old CV."""
    position = Position(job_title="Analyst", hiring_company="B", created_by_email="x@y")
    setup.db.positions[position.id] = position
    setup.position = position
    first = setup.add_candidate()  # 2 CVs, 2 reports
    second = Candidate(position_id=position.id)
    setup.db.candidates[second.id] = second
    cv = setup.add_cv(second, is_current=True)
    setup.add_report(second, cv, ready=True)
    setup.add_report(second, cv, ready=False)  # failed: no blob
    third = Candidate(position_id=position.id)
    setup.db.candidates[third.id] = third
    third_cv = setup.add_cv(third, is_current=True)
    setup.add_report(third, third_cv, ready=False)
    assert first.position_id == position.id
    return position


def test_deleting_a_position_removes_every_candidate_cv_report_and_blob() -> None:
    setup = Setup()
    other_position, other_candidate = setup.position, setup.candidate  # must stay
    position = _position_with_three_candidates(setup)

    summary = setup.service.delete_position(position.id, ACTOR)

    assert set(setup.db.positions) == {other_position.id}
    assert set(setup.db.candidates) == {other_candidate.id}
    assert {cv.candidate_id for cv in setup.db.cv_documents.values()} == {other_candidate.id}
    assert {r.candidate_id for r in setup.db.reports.values()} == {other_candidate.id}
    assert len(setup.blobs.blobs) == 4  # only the other position's 2 CVs and 2 reports
    assert (summary.candidates, summary.cvs, summary.reports) == (3, 4, 5)


def test_the_position_audit_event_has_only_ids_and_counts() -> None:
    setup = Setup()
    position = _position_with_three_candidates(setup)

    setup.service.delete_position(position.id, ACTOR)

    [event] = setup.db.audit_events
    assert (event.actor_oid, event.action) == ("oid-m", "position.delete")
    assert (event.entity_type, event.entity_id) == ("position", position.id)
    assert event.details == {"candidate_count": 3, "cv_count": 4, "report_count": 5}
    assert "Analyst" not in str(event)


def test_an_unknown_position_is_not_found_and_nothing_is_deleted() -> None:
    setup = Setup()

    with pytest.raises(AppError) as error:
        setup.service.delete_position(uuid4(), ACTOR)

    assert error.value.code == ErrorCode.NOT_FOUND
    assert len(setup.blobs.blobs) == 4 and not setup.db.audit_events


class FailingStore(InMemoryBlobStore):
    """A store that cannot delete the blobs whose key it was given."""

    def __init__(self, broken: set[str]) -> None:
        super().__init__()
        self.broken = broken

    def delete(self, key: str) -> None:
        if key in self.broken:
            raise OSError("storage down: private text that must not be logged")
        super().delete(key)


def test_a_failed_blob_delete_still_completes_and_logs_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setup = Setup()
    broken_key = next(k for k in setup.blobs.blobs if k.startswith("reports/"))
    store = FailingStore({broken_key})
    store.blobs = setup.blobs.blobs
    service = DeletionService(setup.db.new_uow, store)

    with caplog.at_level(logging.WARNING):
        summary = service.delete_candidate(setup.candidate.id, ACTOR)

    assert setup.candidate.id not in setup.db.candidates  # the rows are gone
    assert summary.reports == 2
    assert set(store.blobs) == {broken_key}  # the others were still tried and deleted
    [line] = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert broken_key.removesuffix(".docx") in line  # the folder and the ID, not the extension
    assert "OSError" in line and "private text" not in line


def test_a_deletion_that_lost_the_race_gives_404_and_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another Manager deleted the row between our read and our DELETE: 0 rows were deleted."""
    setup = Setup()
    monkeypatch.setattr(FakeCandidates, "delete", lambda self, id: False)
    monkeypatch.setattr(FakePositions, "delete", lambda self, id: False)

    for delete, id in (
        (setup.service.delete_candidate, setup.candidate.id),
        (setup.service.delete_position, setup.position.id),
    ):
        with pytest.raises(AppError) as error:
            delete(id, ACTOR)
        assert error.value.code == ErrorCode.NOT_FOUND

    assert not setup.db.audit_events and len(setup.blobs.blobs) == 4
