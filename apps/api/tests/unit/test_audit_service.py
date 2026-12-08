"""AuditService: only the actor's oid is stored, and `details` cannot carry free text."""

from typing import Any
from uuid import uuid4

import pytest

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import AuditEvent
from reports_app.services.audit import AuditAction, AuditService, EntityType

ACTOR = CurrentUser("oid-1", "person@example.test", "Person One", frozenset({Role.MANAGER}))


class FakeAuditRepository:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def add(self, event: AuditEvent) -> None:
        self.events.append(event)


@pytest.fixture
def repo() -> FakeAuditRepository:
    return FakeAuditRepository()


def test_record_stores_the_oid_action_and_entity(repo: FakeAuditRepository) -> None:
    entity_id = uuid4()
    AuditService(repo).record(
        ACTOR, AuditAction.TEMPLATE_CONFIRM, EntityType.TEMPLATE_VERSION, entity_id
    )
    [event] = repo.events
    assert event.actor_oid == "oid-1"
    assert event.action == "template.confirm"
    assert event.entity_type == "template_version"
    assert event.entity_id == entity_id
    assert event.details == {}


def test_the_actor_name_and_email_are_not_stored(repo: FakeAuditRepository) -> None:
    AuditService(repo).record(ACTOR, AuditAction.REPORT_DOWNLOAD, EntityType.REPORT, uuid4())
    stored = repr(repo.events[0])
    assert "person@example.test" not in stored
    assert "Person One" not in stored


def test_details_accept_ints_bools_and_uuids(repo: FakeAuditRepository) -> None:
    other = uuid4()
    AuditService(repo).record(
        ACTOR,
        AuditAction.TEMPLATE_ACTIVATE,
        EntityType.TEMPLATE_VERSION,
        uuid4(),
        {"number": 2, "was_active": True, "previous": other},
    )
    # A UUID is stored as text, so the details are plain JSON.
    assert repo.events[0].details == {"number": 2, "was_active": True, "previous": str(other)}


@pytest.mark.parametrize("value", ["free text", "", 1.5, None, b"bytes", ["list"]])
def test_other_detail_types_are_rejected(repo: FakeAuditRepository, value: Any) -> None:
    with pytest.raises(TypeError):
        AuditService(repo).record(
            ACTOR, AuditAction.REPORT_DELETE, EntityType.REPORT, uuid4(), {"note": value}
        )
    assert repo.events == []


def test_the_error_names_the_key_but_not_the_value(repo: FakeAuditRepository) -> None:
    with pytest.raises(TypeError) as excinfo:
        AuditService(repo).record(
            ACTOR,
            AuditAction.CANDIDATE_DELETE,
            EntityType.CANDIDATE,
            uuid4(),
            {"candidate_name": "Ada Lovelace"},
        )
    assert "candidate_name" in str(excinfo.value)
    assert "Ada Lovelace" not in str(excinfo.value)
