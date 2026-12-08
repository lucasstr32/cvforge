"""The positions routes, with an in-memory unit of work."""

from uuid import uuid4

import pytest
from fakes import FakeStore, make_app
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser, Role
from reports_app.domain.entities import Candidate, CvDocument, Position, Report, TemplateVersion
from reports_app.errors import unauthenticated

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class FakeValidator:
    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "manager": MANAGER}
        if token not in users:
            raise unauthenticated()
        return users[token]


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def client(store: FakeStore) -> TestClient:
    client = TestClient(make_app(FakeValidator(), store))
    client.headers["Authorization"] = "Bearer consultant"
    return client


def test_a_position_is_created_trimmed_and_saved(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        "/positions", json={"job_title": "  Data Engineer ", "hiring_company": " Acme  "}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["job_title"] == "Data Engineer"
    assert body["hiring_company"] == "Acme"
    [saved] = store.positions.values()
    assert str(saved.id) == body["id"]
    assert saved.created_by_email == "c@example.test"


@pytest.mark.parametrize(
    "body",
    [
        {"hiring_company": "Acme"},
        {"job_title": "Engineer"},
        {"job_title": "   ", "hiring_company": "Acme"},
        {"job_title": "x" * 201, "hiring_company": "Acme"},
        {"job_title": "Engineer", "hiring_company": "x" * 201},
        {"job_title": 7, "hiring_company": "Acme"},
    ],
)
def test_a_bad_position_is_refused_without_echoing_the_input(
    client: TestClient, store: FakeStore, body: dict[str, object]
) -> None:
    response = client.post("/positions", json=body)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"
    assert store.positions == {}


def test_a_title_of_exactly_200_characters_is_accepted(client: TestClient) -> None:
    response = client.post("/positions", json={"job_title": "x" * 200, "hiring_company": "Acme"})
    assert response.status_code == 201


def test_positions_are_listed(client: TestClient) -> None:
    assert client.get("/positions").json() == []
    client.post("/positions", json={"job_title": "Engineer", "hiring_company": "Acme"})

    [item] = client.get("/positions").json()
    assert item["job_title"] == "Engineer"


def test_a_position_is_read_by_id_and_an_unknown_or_malformed_id_is_refused(
    client: TestClient,
) -> None:
    created = client.post(
        "/positions", json={"job_title": "Engineer", "hiring_company": "Acme"}
    ).json()

    assert client.get(f"/positions/{created['id']}").json()["hiring_company"] == "Acme"
    missing = client.get(f"/positions/{uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "NOT_FOUND")
    malformed = client.get("/positions/not-an-id")
    assert (malformed.status_code, malformed.json()["code"]) == (400, "INVALID_INPUT")


def test_both_roles_can_use_the_routes_and_anonymous_callers_cannot(store: FakeStore) -> None:
    client = TestClient(make_app(FakeValidator(), store))
    payload = {"job_title": "Engineer", "hiring_company": "Acme"}

    assert client.post("/positions", json=payload).status_code == 401
    for token in ("consultant", "manager"):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/positions", json=payload, headers=headers).status_code == 201
        assert client.get("/positions", headers=headers).status_code == 200


def test_a_position_lists_its_candidates_with_the_latest_report_status(
    client: TestClient, store: FakeStore
) -> None:
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    other = Position(job_title="Other", hiring_company="Acme", created_by_email="x@y.test")
    store.positions.update({position.id: position, other.id: other})
    ana = add_candidate(
        store, position, "ana.pdf", [("failed", "PDF_UNREADABLE"), ("queued", None)]
    )
    bob = add_candidate(store, position, "bob.pdf", [("ready", None)], display_name="Bob Example")
    add_candidate(store, other, "elsewhere.pdf", [("queued", None)])

    candidates = client.get(f"/positions/{position.id}").json()["candidates"]

    assert [(c["id"], c["file_name"], c["display_name"]) for c in candidates] == [
        (str(ana.id), "ana.pdf", None),
        (str(bob.id), "bob.pdf", "Bob Example"),
    ]
    assert [(c["report_status"], c["error_code"]) for c in candidates] == [
        ("queued", None),
        ("ready", None),
    ]


def test_a_position_without_candidates_has_an_empty_list(client: TestClient) -> None:
    created = client.post(
        "/positions", json={"job_title": "Engineer", "hiring_company": "Acme"}
    ).json()
    detail = client.get(f"/positions/{created['id']}").json()
    assert detail["candidates"] == []
    # A position has no template version of its own.
    assert "template_number" not in detail and "current_template_number" not in detail


def test_the_reports_route_gives_one_compact_status_per_candidate(
    client: TestClient, store: FakeStore
) -> None:
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    store.positions[position.id] = position
    ana = add_candidate(
        store, position, "ana.pdf", [("failed", "PDF_UNREADABLE"), ("queued", None)]
    )
    bob = add_candidate(store, position, "bob.pdf", [("ready", None)], display_name="Bob Example")
    next(r for r in store.reports.values() if r.candidate_id == bob.id).is_outdated = True

    response = client.get(f"/positions/{position.id}/reports")

    assert response.status_code == 200
    reports = response.json()
    assert [
        (r["candidate_id"], r["status"], r["error_code"], r["is_outdated"]) for r in reports
    ] == [
        (str(ana.id), "queued", None, False),
        (str(bob.id), "ready", None, True),
    ]
    # Ids, status and error code only: no names, no file names, no CV content.
    assert set(reports[0]) == {
        "report_id",
        "candidate_id",
        "status",
        "error_code",
        "is_outdated",
        "download_report_id",
    }


def test_a_report_made_with_another_version_than_the_one_in_use_is_outdated(
    client: TestClient, store: FakeStore
) -> None:
    # A report is outdated when its version is not the one in use. A report that has no
    # version yet (it has not run) is not.
    v1 = TemplateVersion(uploaded_by="m", blob_key="k", sha256="s", status="confirmed", number=1)
    v2 = TemplateVersion(
        uploaded_by="m", blob_key="k", sha256="s", status="confirmed", number=2, is_active=True
    )
    store.template_versions.update({v1.id: v1, v2.id: v2})
    position = Position(job_title="Engineer", hiring_company="Acme", created_by_email="x@y.test")
    store.positions[position.id] = position
    old = add_candidate(store, position, "old.pdf", [("ready", None)])
    current = add_candidate(store, position, "current.pdf", [("ready", None)])
    waiting = add_candidate(store, position, "waiting.pdf", [("queued", None)])
    for candidate, version in ((old, v1), (current, v2)):
        report = next(r for r in store.reports.values() if r.candidate_id == candidate.id)
        report.template_version_id = version.id

    detail = client.get(f"/positions/{position.id}").json()["candidates"]
    reports = client.get(f"/positions/{position.id}/reports").json()

    expected = {str(old.id): True, str(current.id): False, str(waiting.id): False}
    assert {c["id"]: c["is_outdated"] for c in detail} == expected
    assert {r["candidate_id"]: r["is_outdated"] for r in reports} == expected


def test_the_reports_route_refuses_an_unknown_position_and_anonymous_callers(
    client: TestClient, store: FakeStore
) -> None:
    assert client.get(f"/positions/{uuid4()}/reports").status_code == 404
    anonymous = TestClient(make_app(FakeValidator(), store))
    assert anonymous.get(f"/positions/{uuid4()}/reports").status_code == 401
    manager = {"Authorization": "Bearer manager"}
    assert anonymous.get(f"/positions/{uuid4()}/reports", headers=manager).status_code == 404


def add_candidate(
    store: FakeStore,
    position: Position,
    file_name: str,
    reports: list[tuple[str, str | None]],
    display_name: str | None = None,
) -> Candidate:
    """A candidate with a current CV and one report per (status, error code), oldest first."""
    candidate = Candidate(position_id=position.id, display_name=display_name)
    cv = CvDocument(
        candidate_id=candidate.id, blob_key="k", sha256="h", size_bytes=1, file_name=file_name
    )
    store.candidates[candidate.id] = candidate
    store.cv_documents[cv.id] = cv
    for status, error_code in reports:
        report = Report(
            candidate_id=candidate.id,
            cv_document_id=cv.id,
            requested_by="oid",
            status=status,
            error_code=error_code,
        )
        store.reports[report.id] = report
    return candidate
