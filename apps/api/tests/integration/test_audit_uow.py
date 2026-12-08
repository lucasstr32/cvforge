"""AuditService through a real unit of work: the entry is saved with the action, or not at all."""

from uuid import uuid4

import pytest
from sqlalchemy import Engine, text

from reports_app.auth.models import CurrentUser, Role
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.audit import AuditAction, AuditService, EntityType

pytestmark = pytest.mark.integration

ACTOR = CurrentUser("oid-1", "person@example.test", "Person One", frozenset({Role.MANAGER}))


@pytest.fixture
def clean_audit(migrated_schema: Engine, app_engine: Engine) -> Engine:
    with migrated_schema.begin() as connection:
        connection.execute(text("TRUNCATE audit_events"))
    return app_engine


def test_the_entry_is_saved_when_the_unit_of_work_commits(clean_audit: Engine) -> None:
    entity_id, other = uuid4(), uuid4()
    with SqlUnitOfWork(clean_audit) as uow:
        AuditService(uow.audit).record(
            ACTOR,
            AuditAction.TEMPLATE_ACTIVATE,
            EntityType.TEMPLATE_VERSION,
            entity_id,
            {"number": 2, "previous": other},
        )
        uow.commit()

    with clean_audit.connect() as connection:
        row = connection.execute(
            text("SELECT actor_oid, action, entity_type, entity_id, details FROM audit_events")
        ).one()
    assert row.actor_oid == "oid-1"
    assert row.action == "template.activate"
    assert row.entity_type == "template_version"
    assert row.entity_id == entity_id
    assert row.details == {"number": 2, "previous": str(other)}


def test_the_entry_is_not_saved_when_the_unit_of_work_rolls_back(clean_audit: Engine) -> None:
    with SqlUnitOfWork(clean_audit) as uow:
        AuditService(uow.audit).record(
            ACTOR, AuditAction.REPORT_DOWNLOAD, EntityType.REPORT, uuid4()
        )
        # No commit: leaving the block rolls the whole transaction back.

    with clean_audit.connect() as connection:
        count = connection.execute(text("SELECT count(*) FROM audit_events")).scalar_one()
    assert count == 0
