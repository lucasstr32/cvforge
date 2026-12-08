"""Every route needs a role guard, and a role the route does not allow gets 403."""

import pytest
from fakes import make_app as make_fake_app
from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from reports_app.auth.guard import RoleGuard, require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import unauthenticated

# Routes that are open to anyone on purpose.
PUBLIC_ROUTES = {
    "/healthz",
    # Sign-in and account set-up: used before anyone has a token. Every /auth route
    # except /auth/logout, which needs a signed-in user.
    "/auth/setup",
    "/auth/login",
    "/auth/forgot-password",
    "/auth/set-password",
}

CONSULTANT = CurrentUser("oid-c", "c@example.test", "Consultant One", frozenset({Role.CONSULTANT}))
MANAGER = CurrentUser("oid-m", "m@example.test", "Manager One", frozenset({Role.MANAGER}))


class FakeValidator:
    """Stands in for JwtValidator: the token text names the user."""

    def validate(self, token: str) -> CurrentUser:
        users = {"consultant": CONSULTANT, "manager": MANAGER}
        if token not in users:
            raise unauthenticated()
        return users[token]


def bearer(name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {name}"}


def has_role_guard(route: APIRoute) -> bool:
    pending = list(route.dependant.dependencies)
    while pending:
        dependency = pending.pop()
        if isinstance(dependency.call, RoleGuard):
            return True
        pending.extend(dependency.dependencies)
    return False


def all_routes(app: FastAPI) -> list[APIRoute]:
    """Every APIRoute, also those inside included routers. This FastAPI version keeps an
    included router as one entry in `app.routes`, so a flat walk misses all of its routes.
    `original_router` is not public API: the test below fails if it stops working."""
    found: list[APIRoute] = []
    pending = list(app.routes)
    while pending:
        route = pending.pop()
        if isinstance(route, APIRoute):
            found.append(route)
        included = getattr(route, "original_router", None)
        if included is not None:
            pending.extend(included.routes)
    return found


def unguarded_routes(app: FastAPI) -> list[str]:
    return [
        route.path
        for route in all_routes(app)
        if route.path not in PUBLIC_ROUTES and not has_role_guard(route)
    ]


def make_app() -> FastAPI:
    app = make_fake_app(FakeValidator())

    @app.get("/manager-only", dependencies=[Depends(require_role(Role.MANAGER))])
    def manager_only() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_every_route_has_a_role_guard() -> None:
    assert unguarded_routes(make_app()) == []


def test_the_coverage_check_catches_an_unguarded_route() -> None:
    app = make_app()

    @app.get("/forgotten")
    def forgotten() -> dict[str, bool]:
        return {"ok": True}

    assert unguarded_routes(app) == ["/forgotten"]


def test_the_coverage_check_sees_the_routes_inside_routers() -> None:
    # Without this, a change in how FastAPI keeps included routers would make the check
    # above pass on routes it never looked at.
    paths = {route.path for route in all_routes(make_app())}
    assert {"/positions", "/accounts", "/auth/login", "/auth/logout"} <= paths


def test_logout_needs_a_role_guard() -> None:
    # Pinned by name, so a failure cannot be "fixed" by adding logout to the public list.
    [logout] = [route for route in all_routes(make_app()) if route.path == "/auth/logout"]
    assert logout.path not in PUBLIC_ROUTES
    assert has_role_guard(logout)


def test_consultant_gets_403_on_a_manager_route() -> None:
    response = TestClient(make_app()).get("/manager-only", headers=bearer("consultant"))
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_manager_gets_200_on_a_manager_route() -> None:
    response = TestClient(make_app()).get("/manager-only", headers=bearer("manager"))
    assert response.status_code == 200


def test_missing_token_gets_401() -> None:
    response = TestClient(make_app()).get("/manager-only")
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"
    assert response.headers["www-authenticate"] == "Bearer"


def test_bad_token_gets_401() -> None:
    response = TestClient(make_app()).get("/manager-only", headers=bearer("nobody"))
    assert response.status_code == 401


def test_a_header_that_is_not_bearer_gets_401() -> None:
    headers = {"Authorization": "Basic Zm9vOmJhcg=="}
    assert TestClient(make_app()).get("/manager-only", headers=headers).status_code == 401


def test_healthz_is_public() -> None:
    response = TestClient(make_app()).get("/healthz")
    assert response.status_code == 200


def test_healthz_shows_the_git_sha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_SHA", "abc1234")
    body = TestClient(make_app()).get("/healthz").json()
    assert body == {"status": "ok", "sha": "abc1234"}


def test_healthz_says_unknown_without_a_git_sha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GIT_SHA", raising=False)
    assert TestClient(make_app()).get("/healthz").json()["sha"] == "unknown"


def test_me_returns_the_user_for_both_roles() -> None:
    client = TestClient(make_app())
    consultant = client.get("/me", headers=bearer("consultant")).json()
    manager = client.get("/me", headers=bearer("manager")).json()
    assert consultant == {
        "oid": "oid-c",
        "email": "c@example.test",
        "display_name": "Consultant One",
        "roles": ["Consultant"],
    }
    assert manager["roles"] == ["Manager"]


def test_docs_can_be_switched_off() -> None:
    app = make_fake_app(FakeValidator(), enable_docs=False)
    assert TestClient(app).get("/docs").status_code == 404
    assert TestClient(make_fake_app(FakeValidator())).get("/docs").status_code == 200
