"""The constraints of the baseline migration, checked against a real Postgres.

Each test runs in a transaction that is rolled back, so tests do not see each other's rows.
Rows are inserted with raw SQL on purpose: the check is on the schema, not on the models.
"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration


@pytest.fixture
def db(migrated_schema: Engine) -> Iterator[Connection]:
    with migrated_schema.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def add_version(db: Connection, *, status: str = "confirmed", active: bool = False) -> str:
    version_id = str(uuid4())
    db.execute(
        text(
            "INSERT INTO template_versions (id, status, blob_key, sha256, is_active, uploaded_by)"
            " VALUES (:id, :status, 'k', 'h', :active, 'oid-1')"
        ),
        {"id": version_id, "status": status, "active": active},
    )
    return version_id


def add_position(db: Connection) -> str:
    position_id = str(uuid4())
    db.execute(
        text(
            "INSERT INTO positions (id, job_title, hiring_company, created_by_email)"
            " VALUES (:id, 'Engineer', 'Acme', 'consultant@example.test')"
        ),
        {"id": position_id},
    )
    return position_id


def add_candidate(db: Connection) -> str:
    candidate_id = str(uuid4())
    db.execute(
        text("INSERT INTO candidates (id, position_id) VALUES (:id, :position)"),
        {"id": candidate_id, "position": add_position(db)},
    )
    return candidate_id


def add_cv(db: Connection, candidate_id: str, *, current: bool) -> str:
    cv_id = str(uuid4())
    db.execute(
        text(
            "INSERT INTO cv_documents (id, candidate_id, blob_key, sha256, size_bytes, pages,"
            " is_current) VALUES (:id, :candidate, 'k', 'h', 10, 1, :current)"
        ),
        {"id": cv_id, "candidate": candidate_id, "current": current},
    )
    return cv_id


def add_job(db: Connection, *, key: str, state: str = "pending") -> None:
    db.execute(
        text(
            "INSERT INTO jobs (id, kind, subject_id, state, idempotency_key)"
            " VALUES (:id, 'generate_report', :subject, :state, :key)"
        ),
        {"id": str(uuid4()), "subject": str(uuid4()), "state": state, "key": key},
    )


def test_only_one_template_version_can_be_active(db: Connection) -> None:
    add_version(db, active=True)

    with pytest.raises(IntegrityError, match="one_active"):
        add_version(db, active=True)


def test_many_inactive_versions_are_allowed(db: Connection) -> None:
    add_version(db)
    add_version(db)


def test_an_active_version_must_be_confirmed(db: Connection) -> None:
    with pytest.raises(IntegrityError, match="active_is_confirmed"):
        add_version(db, status="pending_review", active=True)


def test_a_version_status_outside_the_list_is_refused(db: Connection) -> None:
    with pytest.raises(IntegrityError, match="status"):
        add_version(db, status="draft")


def test_a_job_idempotency_key_is_unique(db: Connection) -> None:
    add_job(db, key="generate:1")

    with pytest.raises(IntegrityError, match="idempotency_key"):
        add_job(db, key="generate:1")


def test_a_job_state_outside_the_list_is_refused(db: Connection) -> None:
    with pytest.raises(IntegrityError, match="state"):
        add_job(db, key="generate:2", state="stuck")


def test_a_report_status_outside_the_list_is_refused(db: Connection) -> None:
    candidate = add_candidate(db)
    cv = add_cv(db, candidate, current=True)
    version = add_version(db)

    with pytest.raises(IntegrityError, match="status"):
        db.execute(
            text(
                "INSERT INTO reports (id, candidate_id, cv_document_id, template_version_id,"
                " status, requested_by) VALUES (:id, :c, :cv, :v, 'half_done', 'oid-1')"
            ),
            {"id": str(uuid4()), "c": candidate, "cv": cv, "v": version},
        )


def test_a_candidate_has_at_most_one_current_cv(db: Connection) -> None:
    candidate = add_candidate(db)
    add_cv(db, candidate, current=True)
    add_cv(db, candidate, current=False)

    with pytest.raises(IntegrityError, match="one_current"):
        add_cv(db, candidate, current=True)


def test_a_candidate_needs_an_existing_position(db: Connection) -> None:
    with pytest.raises(IntegrityError, match="position_id"):
        db.execute(
            text("INSERT INTO candidates (id, position_id) VALUES (:id, :position)"),
            {"id": str(uuid4()), "position": str(uuid4())},
        )


def test_the_app_role_can_add_audit_events_but_not_change_or_remove_them(
    migrated_schema: Engine, app_engine: Engine
) -> None:
    event_id = None
    with app_engine.begin() as connection:
        event_id = connection.execute(
            text(
                "INSERT INTO audit_events (actor_oid, action, entity_type, entity_id, details)"
                " VALUES ('oid-1', 'template.confirm', 'template_version', :entity, '{}')"
                " RETURNING id"
            ),
            {"entity": str(uuid4())},
        ).scalar_one()

    for statement in (
        "UPDATE audit_events SET action = 'x' WHERE id = :id",
        "DELETE FROM audit_events WHERE id = :id",
    ):
        with (
            pytest.raises((ProgrammingError, DBAPIError), match="permission denied"),
            app_engine.begin() as connection,
        ):
            connection.execute(text(statement), {"id": event_id})


def test_audit_events_have_only_the_agreed_columns(db: Connection) -> None:
    columns = db.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = 'audit_events'")
    ).scalars()

    # No column for a name, an email or free text: `details` is the only open field and the
    # code that writes it must keep personal data out.
    assert set(columns) == {
        "id",
        "at",
        "actor_oid",
        "action",
        "entity_type",
        "entity_id",
        "details",
    }


def test_index_and_constraint_names_carry_no_personal_data(db: Connection) -> None:
    names = db.execute(
        text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
            " UNION SELECT conname FROM pg_constraint"
            " WHERE connamespace = 'public'::regnamespace"
        )
    ).scalars()

    assert all("@" not in name and "email" not in name for name in names)


def test_a_candidate_has_at_most_one_report_in_progress(db: Connection) -> None:
    candidate = add_candidate(db)
    cv = add_cv(db, candidate, current=True)
    version = add_version(db)

    def add_report(status: str) -> None:
        db.execute(
            text(
                "INSERT INTO reports (id, candidate_id, cv_document_id, template_version_id,"
                " status, requested_by) VALUES (:id, :c, :cv, :v, :status, 'oid-1')"
            ),
            {"id": str(uuid4()), "c": candidate, "cv": cv, "v": version, "status": status},
        )

    add_report("ready")
    add_report("failed")
    add_report("rendering")

    with pytest.raises(IntegrityError, match="one_working_report"):
        add_report("queued")
