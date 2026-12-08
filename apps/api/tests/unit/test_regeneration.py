"""Generating a report again, and what happens to the old one."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fakes import FakeStore

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report
from reports_app.errors import AppError, ErrorCode
from reports_app.services.positions import PositionService
from reports_app.services.regeneration import RegenerationService, supersede_older

ACTOR = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))


class Setup:
    def __init__(self, status: str = "ready") -> None:
        self.db = FakeStore()
        self.position = Position(job_title="Engineer", hiring_company="A", created_by_email="x@y")
        self.db.positions[self.position.id] = self.position
        self.candidate = Candidate(position_id=self.position.id)
        self.db.candidates[self.candidate.id] = self.candidate
        self.cv = CvDocument(self.candidate.id, "cvs/c", "sha", 10)
        self.db.cv_documents[self.cv.id] = self.cv
        self.report = Report(self.candidate.id, self.cv.id, "oid-1", status=status)
        self.db.reports[self.report.id] = self.report
        self.service = RegenerationService(self.db.new_uow)


def test_regenerate_queues_a_report_on_the_current_cv_with_a_job() -> None:
    setup = Setup()

    result = setup.service.regenerate(setup.candidate.id, ACTOR)

    new = setup.db.reports[result.report_id]
    assert (new.status, new.cv_document_id, new.requested_by) == ("queued", setup.cv.id, "oid-c")
    assert [j.subject_id for j in setup.db.jobs.values()] == [new.id]
    assert result.candidate_id == setup.candidate.id


def test_the_old_report_is_left_alone_until_the_new_one_is_ready() -> None:
    setup = Setup()

    setup.service.regenerate(setup.candidate.id, ACTOR)

    assert setup.report.status == "ready" and setup.report.superseded_at is None


def test_a_second_regenerate_while_one_is_in_progress_gives_409() -> None:
    setup = Setup()
    setup.service.regenerate(setup.candidate.id, ACTOR)

    with pytest.raises(AppError) as error:
        setup.service.regenerate(setup.candidate.id, ACTOR)

    assert error.value.code == ErrorCode.INVALID_STATE
    assert len(setup.db.reports) == 2 and len(setup.db.jobs) == 1


def test_a_failed_report_can_be_generated_again() -> None:
    setup = Setup("failed")

    setup.service.regenerate(setup.candidate.id, ACTOR)

    assert len(setup.db.reports) == 2


def test_an_unknown_candidate_is_not_found() -> None:
    with pytest.raises(AppError) as error:
        Setup().service.regenerate(uuid4(), ACTOR)

    assert error.value.code == ErrorCode.NOT_FOUND


def test_a_ready_report_supersedes_the_older_ones_and_loses_its_file() -> None:
    setup = Setup()
    setup.report.blob_key = "reports/old.docx"
    new = Report(setup.candidate.id, setup.cv.id, "oid-1", status="ready", blob_key="reports/new")
    setup.db.reports[new.id] = new

    with setup.db.new_uow() as uow:
        keys = supersede_older(uow, new)
        uow.commit()

    assert keys == ["reports/old.docx"]
    assert setup.report.blob_key is None and setup.report.superseded_at is not None
    assert new.superseded_at is None and new.blob_key == "reports/new"


def test_download_report_id_is_the_newest_ready_one_that_is_not_superseded() -> None:
    setup = Setup()
    setup.report.blob_key = "reports/old.docx"
    working = Report(setup.candidate.id, setup.cv.id, "oid-1", status="extracting")
    setup.db.reports[working.id] = working

    row = PositionService(setup.db.new_uow).get_detail(setup.position.id).candidates[0]

    assert row.report_id == working.id  # the status column shows the newest
    assert row.download_report_id == setup.report.id  # the link keeps the old one

    setup.report.superseded_at = datetime.now(UTC)
    row = PositionService(setup.db.new_uow).get_detail(setup.position.id).candidates[0]
    assert row.download_report_id is None
