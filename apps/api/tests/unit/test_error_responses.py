"""Every error answer is {code, message, correlation_id}, and an unknown error leaks nothing."""

import logging
from uuid import UUID

import pytest
from fakes import make_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser
from reports_app.errors import MESSAGES, ErrorCode, unauthenticated

# Made-up personal data: it must never come back in an answer or a log line.
PERSONAL = "Jane Example jane.example@example.test"


class NoUsers:
    def validate(self, token: str) -> CurrentUser:
        raise unauthenticated()


@pytest.fixture
def app() -> FastAPI:
    app = make_app(NoUsers())

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError(f"could not process the CV of {PERSONAL}")

    return app


def test_an_app_error_has_the_code_its_message_and_a_correlation_id(app: FastAPI) -> None:
    response = TestClient(app).get("/me")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    body = response.json()
    assert set(body) == {"code", "message", "correlation_id"}
    assert body["code"] == "UNAUTHENTICATED"
    assert body["message"] == MESSAGES[ErrorCode.UNAUTHENTICATED]
    UUID(body["correlation_id"])


def test_a_valid_correlation_id_from_the_caller_is_kept(app: FastAPI) -> None:
    given = "6f1c2b8e-1d2a-4c3b-9e8f-0a1b2c3d4e5f"
    response = TestClient(app).get("/me", headers={"X-Correlation-ID": given})

    assert response.json()["correlation_id"] == given


def test_a_correlation_id_that_is_not_a_uuid_is_replaced(app: FastAPI) -> None:
    response = TestClient(app).get("/me", headers={"X-Correlation-ID": "<script>x</script>"})

    correlation_id = response.json()["correlation_id"]
    assert "script" not in response.text
    UUID(correlation_id)


def test_an_unknown_error_is_internal_and_leaks_nothing(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        response = TestClient(app).get("/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "INTERNAL"
    assert body["message"] == MESSAGES[ErrorCode.INTERNAL].replace(
        "{correlation_id}", body["correlation_id"]
    )
    for part in PERSONAL.split():
        assert part not in response.text
        assert part not in caplog.text
    assert "Traceback" not in caplog.text
    # The log keeps what is needed to find the failure: the type and the reference.
    assert "RuntimeError" in caplog.text
    assert body["correlation_id"] in caplog.text
