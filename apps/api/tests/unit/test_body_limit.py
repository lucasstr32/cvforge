"""One middleware caps every request body, with or without a Content-Length header."""

from collections.abc import Iterator

from fakes import make_app
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from reports_app.api.body_limit import MAX_BODY_BYTES, BodyLimitMiddleware
from reports_app.auth.models import CurrentUser
from reports_app.errors import unauthenticated

LIMIT = 100


class FakeValidator:
    def validate(self, token: str) -> CurrentUser:
        raise unauthenticated()


def make_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=LIMIT)

    @app.post("/echo-size")
    async def echo_size(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    return TestClient(app)


def chunks(total: int) -> Iterator[bytes]:
    """A body sent in pieces, so there is no Content-Length header."""
    for _ in range(total // 10):
        yield b"x" * 10


def test_a_body_within_the_cap_passes() -> None:
    response = make_client().post("/echo-size", content=b"x" * LIMIT)
    assert response.status_code == 200
    assert response.json() == {"size": LIMIT}


def test_a_declared_length_over_the_cap_is_refused() -> None:
    response = make_client().post("/echo-size", content=b"x" * (LIMIT + 1))
    assert (response.status_code, response.json()["code"]) == (413, "REQUEST_TOO_LARGE")


def test_a_streamed_body_over_the_cap_is_refused() -> None:
    response = make_client().post("/echo-size", content=chunks(LIMIT * 3))
    assert (response.status_code, response.json()["code"]) == (413, "REQUEST_TOO_LARGE")


def test_a_streamed_body_within_the_cap_passes() -> None:
    response = make_client().post("/echo-size", content=chunks(LIMIT))
    assert response.status_code == 200


def test_the_real_app_uses_the_cap_for_ten_files() -> None:
    app = make_app(FakeValidator())
    caps = [m.kwargs["max_bytes"] for m in app.user_middleware if m.cls is BodyLimitMiddleware]
    assert caps == [MAX_BODY_BYTES]
    assert MAX_BODY_BYTES > 10 * 2 * 1024 * 1024
