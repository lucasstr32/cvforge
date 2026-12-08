"""Confirming a template against a real database: the swap of the version in use is atomic.

The unit tests prove the logic with in-memory rows. Only Postgres can prove the two things the
swap depends on: that a failure half way leaves nothing behind, and that the unique indexes
(one active version, one number each) hold when two confirmations run at the same time.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Self
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import AuditEvent, TemplateVersion
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.templates import TemplateService
from reports_app.storage.local_blob_store import LocalBlobStore

pytestmark = pytest.mark.integration

TABLES = "audit_events, jobs, reports, cv_documents, candidates, positions, template_versions"
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))
# Only what the confirmation reads: the policies of one field and one section.
TEMPLATE_MAP = {
    "fields": [{"key": "residence", "when_missing": "keep_label_blank"}],
    "groups": [{"key": "career", "when_empty": "remove_section"}],
}

NewUow = Callable[[], SqlUnitOfWork]


class _AuditThatFails:
    def add(self, event: AuditEvent) -> None:
        raise RuntimeError("the audit write failed")


class _UowWithFailingAudit(SqlUnitOfWork):
    """A real unit of work whose audit write fails after the version rows were already changed,
    so the rollback has real work to undo."""

    def __enter__(self) -> Self:
        super().__enter__()
        self.audit = _AuditThatFails()  # type: ignore[assignment]
        return self


def _empty_tables(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))


@pytest.fixture
def new_uow(migrated_schema: Engine, app_engine: Engine) -> Iterator[NewUow]:
    _empty_tables(migrated_schema)
    yield lambda: SqlUnitOfWork(app_engine)
    # Leave nothing behind: other tests expect no template in use.
    _empty_tables(migrated_schema)


def _add(new_uow: NewUow, **fields: Any) -> UUID:
    version = TemplateVersion(
        uploaded_by="oid-m",
        blob_key=f"templates/{len(fields)}-{id(fields)}.docx",
        sha256="s",
        template_map=TEMPLATE_MAP,
        **fields,
    )
    with new_uow() as uow:
        uow.template_versions.add(version)
        uow.commit()
    return version.id


def _rows(engine: Engine) -> dict[UUID, Any]:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT id, status, number, is_active FROM template_versions")
        ).all()
    return {row.id: row for row in rows}


def _audit_actions(engine: Engine) -> list[str]:
    with engine.connect() as connection:
        return list(connection.scalars(text("SELECT action FROM audit_events ORDER BY id")))


def test_confirming_swaps_the_version_in_use_and_writes_the_audit_event(
    new_uow: NewUow, migrated_schema: Engine, tmp_path: Path
) -> None:
    first = _add(new_uow, status="confirmed", number=1, is_active=True)
    second = _add(new_uow, status="pending_review")

    TemplateService(new_uow, LocalBlobStore(tmp_path)).confirm(second, MANAGER)

    rows = _rows(migrated_schema)
    assert (rows[first].status, rows[first].number, rows[first].is_active) == (
        "confirmed",
        1,
        False,
    )
    assert (rows[second].status, rows[second].number, rows[second].is_active) == (
        "confirmed",
        2,
        True,
    )
    assert _audit_actions(migrated_schema) == ["template.confirm"]


def test_a_failure_half_way_leaves_the_old_version_in_use_and_nothing_else_changed(
    new_uow: NewUow, app_engine: Engine, migrated_schema: Engine, tmp_path: Path
) -> None:
    first = _add(new_uow, status="confirmed", number=1, is_active=True)
    second = _add(new_uow, status="pending_review")
    service = TemplateService(lambda: _UowWithFailingAudit(app_engine), LocalBlobStore(tmp_path))

    with pytest.raises(RuntimeError):
        service.confirm(second, MANAGER)

    rows = _rows(migrated_schema)
    assert (rows[first].status, rows[first].number, rows[first].is_active) == ("confirmed", 1, True)
    assert (rows[second].status, rows[second].number, rows[second].is_active) == (
        "pending_review",
        None,
        False,
    )
    assert _audit_actions(migrated_schema) == []


def test_two_confirmations_at_the_same_time_never_leave_two_versions_in_use(
    new_uow: NewUow, migrated_schema: Engine, tmp_path: Path
) -> None:
    _add(new_uow, status="confirmed", number=1, is_active=True)
    pending = [_add(new_uow, status="pending_review") for _ in range(2)]
    service = TemplateService(new_uow, LocalBlobStore(tmp_path))

    def confirm(version_id: UUID) -> bool:
        try:
            service.confirm(version_id, MANAGER)
        except IntegrityError:
            return False  # the database refused the second one: that is the guarantee
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(confirm, pending))

    rows = _rows(migrated_schema)
    confirmed = [r for r in rows.values() if r.status == "confirmed"]
    assert any(results)
    assert len([r for r in rows.values() if r.is_active]) == 1
    assert len({r.number for r in confirmed}) == len(confirmed)  # no number used twice
    assert len(confirmed) == 1 + sum(results)  # the old one, plus each that succeeded
    assert len(_audit_actions(migrated_schema)) == sum(results)


def test_activating_an_earlier_version_swaps_it_in(
    new_uow: NewUow, migrated_schema: Engine, tmp_path: Path
) -> None:
    first = _add(new_uow, status="confirmed", number=1)
    second = _add(new_uow, status="confirmed", number=2, is_active=True)
    service = TemplateService(new_uow, LocalBlobStore(tmp_path))

    service.activate(first, MANAGER)

    rows = _rows(migrated_schema)
    assert (rows[first].is_active, rows[second].is_active) == (True, False)
    assert _audit_actions(migrated_schema) == ["template.activate"]
