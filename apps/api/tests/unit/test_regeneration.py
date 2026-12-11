"""Generating a report again, and what happens to the old one."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fakes import FakeStore

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report, TemplateVersion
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


class OutdatedSetup:
    """A position whose reports were made with version 1, while version 2 is in use."""

    def __init__(self) -> None:
        self.db = FakeStore()
        self.old = TemplateVersion("oid-m", "t/1", "sha", number=1, status="confirmed")
        self.new = TemplateVersion(
            "oid-m", "t/2", "sha", number=2, status="confirmed", is_active=True
        )
        self.db.template_versions = {self.old.id: self.old, self.new.id: self.new}
        self.position = self.add_position()
        self.service = RegenerationService(self.db.new_uow)

    def add_position(self) -> Position:
        position = Position(job_title="Engineer", hiring_company="A", created_by_email="x@y")
        self.db.positions[position.id] = position
        return position

    def add_report(
        self,
        status: str,
        template: TemplateVersion,
        *,
        cv_replaced: bool = False,
        position: Position | None = None,
    ) -> Candidate:
        candidate = Candidate(position_id=(position or self.position).id)
        self.db.candidates[candidate.id] = candidate
        cv = CvDocument(candidate.id, f"cvs/{candidate.id}", "sha", 10)
        self.db.cv_documents[cv.id] = cv
        self.add_to(candidate, cv, status, template, cv_replaced)
        return candidate

    def add_to(
        self,
        candidate: Candidate,
        cv: CvDocument,
        status: str,
        template: TemplateVersion,
        cv_replaced: bool = False,
    ) -> None:
        report = Report(
            candidate.id,
            cv.id,
            "oid-1",
            status=status,
            template_version_id=template.id,
            is_outdated=cv_replaced,
        )
        self.db.reports[report.id] = report

    def regenerate(self) -> int:
        return self.service.regenerate_outdated(self.position.id, ACTOR)

    def queued_for(self) -> set[UUID]:
        return {r.candidate_id for r in self.db.reports.values() if r.status == "queued"}


def test_every_outdated_report_of_the_position_is_queued_again() -> None:
    setup = OutdatedSetup()
    other_template = setup.add_report("ready", setup.old)
    replaced_cv = setup.add_report("ready", setup.new, cv_replaced=True)

    assert setup.regenerate() == 2

    assert setup.queued_for() == {other_template.id, replaced_cv.id}
    queued = [r for r in setup.db.reports.values() if r.status == "queued"]
    assert {j.subject_id for j in setup.db.jobs.values()} == {r.id for r in queued}
    assert {r.requested_by for r in queued} == {"oid-c"}


def test_reports_that_are_up_to_date_failed_or_in_progress_are_left_alone() -> None:
    setup = OutdatedSetup()
    setup.add_report("ready", setup.new)
    setup.add_report("failed", setup.old)
    setup.add_report("extracting", setup.old)

    assert setup.regenerate() == 0
    assert len(setup.db.reports) == 3 and not setup.db.jobs


def test_only_the_latest_report_of_a_candidate_counts() -> None:
    setup = OutdatedSetup()
    candidate = setup.add_report("ready", setup.old)
    cv = next(iter(setup.db.cv_documents.values()))
    setup.add_to(candidate, cv, "ready", setup.new)

    assert setup.regenerate() == 0


def test_the_outdated_reports_of_another_position_are_left_alone() -> None:
    setup = OutdatedSetup()
    setup.add_report("ready", setup.old, position=setup.add_position())

    assert setup.regenerate() == 0


def test_asking_twice_queues_each_report_once() -> None:
    setup = OutdatedSetup()
    setup.add_report("ready", setup.old)

    assert setup.regenerate() == 1
    assert setup.regenerate() == 0
    assert len(setup.db.jobs) == 1


def test_regenerating_the_outdated_reports_of_an_unknown_position_is_not_found() -> None:
    with pytest.raises(AppError) as error:
        OutdatedSetup().service.regenerate_outdated(uuid4(), ACTOR)

    assert error.value.code == ErrorCode.NOT_FOUND
