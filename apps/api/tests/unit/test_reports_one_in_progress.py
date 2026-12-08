"""A candidate has at most one report in progress, and `list_for_candidate` lists them all.

The fake repository mirrors the database index `one_working_report_per_candidate`, so a service
test fails if a service forgets to check first.
"""

from uuid import uuid4

import pytest
from fakes import FakeStore

from reports_app.domain.entities import Report


def make_report(candidate_id, status: str) -> Report:  # type: ignore[no-untyped-def]
    return Report(
        candidate_id=candidate_id, cv_document_id=uuid4(), requested_by="oid-1", status=status
    )


def save(store: FakeStore, *reports: Report) -> None:
    with store.new_uow() as uow:
        for report in reports:
            uow.reports.add(report)
        uow.commit()


@pytest.mark.parametrize("status", ["queued", "reading_cv", "extracting", "rendering"])
def test_a_second_report_in_progress_is_refused(status: str) -> None:
    store, candidate_id = FakeStore(), uuid4()
    save(store, make_report(candidate_id, status))

    with pytest.raises(RuntimeError, match="one_working_report_per_candidate"):
        save(store, make_report(candidate_id, "queued"))


def test_finished_reports_do_not_block_a_new_one() -> None:
    store, candidate_id = FakeStore(), uuid4()
    save(store, make_report(candidate_id, "ready"), make_report(candidate_id, "failed"))

    save(store, make_report(candidate_id, "queued"))

    assert len(store.reports) == 3


def test_another_candidate_can_have_a_report_in_progress() -> None:
    store = FakeStore()
    save(store, make_report(uuid4(), "queued"), make_report(uuid4(), "queued"))

    assert len(store.reports) == 2


def test_list_for_candidate_returns_only_that_candidates_reports() -> None:
    store, candidate_id = FakeStore(), uuid4()
    mine = make_report(candidate_id, "ready")
    save(store, mine, make_report(uuid4(), "ready"))

    with store.new_uow() as uow:
        assert uow.reports.list_for_candidate(candidate_id) == [mine]
