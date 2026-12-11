"""The API logs one `request` line per call and keeps one correlation ID per request."""

import json
import logging
from collections.abc import Iterator
from io import StringIO
from typing import Any
from uuid import UUID

import pytest
from fakes import make_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reports_app.auth.models import CurrentUser
from reports_app.errors import unauthenticated
from reports_app.observability.logging import clear_log_context, configure_logging

GIVEN = "6f1c2b8e-1d2a-4c3b-9e8f-0a1b2c3d4e5f"
SECRET_QUERY = "q=jane.example@example.test"


class NoUsers:
    def validate(self, token: str) -> CurrentUser:
        raise unauthenticated()


@pytest.fixture
def stream() -> Iterator[StringIO]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = StringIO()
    configure_logging(stream=stream, service="api")
    yield stream
    root.handlers, root.level = saved_handlers, saved_level
    clear_log_context()


@pytest.fixture
def client() -> TestClient:
    app: FastAPI = make_app(NoUsers())

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("could not process the CV")

    @app.get("/items/{item_id}")
    def item(item_id: str) -> dict[str, str]:
        logging.getLogger("test").info("inside the handler")
        return {"id": item_id}

    return TestClient(app, raise_server_exceptions=False)


def request_lines(stream: StringIO) -> list[dict[str, Any]]:
    lines = [json.loads(text) for text in stream.getvalue().splitlines()]
    return [line for line in lines if line["event"] == "request"]


def test_one_request_line_with_method_route_status_and_duration(
    client: TestClient, stream: StringIO
) -> None:
    client.get("/items/abc")

    [line] = request_lines(stream)
    assert (line["method"], line["status"]) == ("GET", 200)
    assert line["route"] == "/items/{item_id}"  # the template, not the raw path
    assert line["duration_ms"] >= 0


def test_no_raw_path_or_query_string_is_logged(client: TestClient, stream: StringIO) -> None:
    # Not hex letters: a random request id must never contain the path value by chance.
    client.get(f"/items/raw-path-value?{SECRET_QUERY}")

    # Only the API's own line: the test client logs its own URL too.
    text = json.dumps(request_lines(stream))
    assert "raw-path-value" not in text
    assert "jane" not in text


def test_an_unknown_path_is_logged_without_its_text(client: TestClient, stream: StringIO) -> None:
    client.get("/no/such/jane.example@example.test")

    [line] = request_lines(stream)
    assert line["status"] == 404
    assert "jane" not in json.dumps(line)


def test_a_caller_uuid_is_kept_echoed_and_logged(client: TestClient, stream: StringIO) -> None:
    response = client.get("/items/abc", headers={"X-Correlation-ID": GIVEN})

    assert response.headers["X-Correlation-ID"] == GIVEN
    assert request_lines(stream)[0]["correlation_id"] == GIVEN


def test_other_lines_of_the_request_carry_the_same_id(client: TestClient, stream: StringIO) -> None:
    client.get("/items/abc", headers={"X-Correlation-ID": GIVEN})

    inside = [json.loads(t) for t in stream.getvalue().splitlines()][0]
    assert inside["event"] == "inside the handler"
    assert inside["correlation_id"] == GIVEN


def test_a_missing_or_bad_id_is_replaced_by_one_new_uuid(
    client: TestClient, stream: StringIO
) -> None:
    response = client.get("/me", headers={"X-Correlation-ID": "<script>"})

    echoed = response.headers["X-Correlation-ID"]
    UUID(echoed)
    assert response.json()["correlation_id"] == echoed  # the same one in the error body
    assert request_lines(stream)[0]["correlation_id"] == echoed


def test_a_missing_id_gives_the_same_new_id_in_header_and_body(
    client: TestClient, stream: StringIO
) -> None:
    response = client.get("/me")

    assert response.json()["correlation_id"] == response.headers["X-Correlation-ID"]


def test_an_unhandled_error_is_logged_as_500_with_the_id(
    client: TestClient, stream: StringIO
) -> None:
    response = client.get("/boom")

    [line] = request_lines(stream)
    assert line["status"] == 500
    assert line["correlation_id"] == response.json()["correlation_id"]


def test_the_id_does_not_leak_into_the_next_request(client: TestClient, stream: StringIO) -> None:
    client.get("/items/a", headers={"X-Correlation-ID": GIVEN})
    client.get("/items/b")

    first, second = request_lines(stream)
    assert second["correlation_id"] != first["correlation_id"]
