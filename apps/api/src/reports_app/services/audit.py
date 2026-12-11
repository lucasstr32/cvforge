"""Write audit events for these actions: deletions, template changes, report downloads and
account changes.

Only the actor's oid is stored, never a name or email. `details` can hold ints, bools and UUIDs
only, so free text (names, file names, extracted values) cannot reach the log. The service adds
the event to the caller's unit of work and never commits, so the audit entry is saved together
with the action it describes, or not at all.
"""

from collections.abc import Mapping
from enum import StrEnum
from uuid import UUID

from reports_app.auth.models import CurrentUser
from reports_app.domain.entities import AuditEvent
from reports_app.domain.ports import AuditRepository


class AuditAction(StrEnum):
    TEMPLATE_UPLOAD = "template.upload"
    TEMPLATE_CONFIRM = "template.confirm"
    TEMPLATE_DELETE = "template.delete"
    TEMPLATE_ACTIVATE = "template.activate"
    TEMPLATE_RETRY = "template.retry"
    TEMPLATE_STOP = "template.stop"
    TEMPLATE_EDIT_DETAILS = "template.edit_details"
    REPORT_DOWNLOAD = "report.download"
    POSITION_DELETE = "position.delete"
    POSITION_UPDATE_TEMPLATE = "position.update_template"
    CANDIDATE_DELETE = "candidate.delete"
    CV_DELETE = "cv.delete"
    REPORT_DELETE = "report.delete"
    ACCOUNT_SETUP = "account.setup"
    ACCOUNT_INVITED = "account.invited"
    ACCOUNT_ACTIVATED = "account.activated"
    ACCOUNT_PASSWORD_RESET = "account.password_reset"
    ACCOUNT_BLOCKED = "account.blocked"
    ACCOUNT_UNBLOCKED = "account.unblocked"
    ACCOUNT_SIGNED_OUT = "account.signed_out"
    ACCOUNT_DELETED = "account.deleted"
    ACCOUNT_ROLE_CHANGED = "account.role_changed"


class EntityType(StrEnum):
    TEMPLATE_VERSION = "template_version"
    POSITION = "position"
    CANDIDATE = "candidate"
    CV_DOCUMENT = "cv_document"
    REPORT = "report"
    USER = "user"


AuditDetails = Mapping[str, int | bool | UUID]


class AuditService:
    def __init__(self, audit: AuditRepository) -> None:
        self._audit = audit

    def record(
        self,
        actor: CurrentUser,
        action: AuditAction,
        entity_type: EntityType,
        entity_id: UUID,
        details: AuditDetails | None = None,
    ) -> None:
        self._audit.add(
            AuditEvent(
                actor_oid=actor.oid,
                action=action.value,
                entity_type=entity_type.value,
                entity_id=entity_id,
                details=_checked(details or {}),
            )
        )


def _checked(details: AuditDetails) -> dict[str, int | bool | str]:
    """The type hint is not enough at runtime, so check each value. A UUID becomes text so the
    details are plain JSON. The error names the key, never the value."""
    checked: dict[str, int | bool | str] = {}
    for key, value in details.items():
        if isinstance(value, UUID):
            checked[key] = str(value)
        elif isinstance(value, int):  # includes bool
            checked[key] = value
        else:
            raise TypeError(f"audit detail '{key}' must be an int, a bool or a UUID")
    return checked
