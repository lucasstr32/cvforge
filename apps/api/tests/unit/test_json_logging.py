"""Log lines are JSON with an allowlist of keys, bound context and no personal data."""

import io
import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest

from reports_app.observability.logging import (
    REDACTED,
    bind_log_context,
    clear_log_context,
    configure_logging,
)

FAKE_EMAIL = "jane.doe@example.com"
JOB_ID = "123e4567-e89b-12d3-a456-426614174000"


@pytest.fixture
def stream() -> Iterator[io.StringIO]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    configure_logging(stream=stream, service="worker")
    yield stream
    root.handlers, root.level = saved_handlers, saved_level
    clear_log_context()


def last_line(stream: io.StringIO) -> dict[str, Any]:
    return json.loads(stream.getvalue().strip().splitlines()[-1])  # type: ignore[no-any-return]


def test_each_line_is_json_with_the_base_fields(stream: io.StringIO) -> None:
    logging.getLogger("x").info("job_started")
    line = last_line(stream)
    assert line["event"] == "job_started"
    assert line["level"] == "INFO"
    assert line["service"] == "worker"
    assert line["timestamp"]


def test_bound_context_is_on_every_line(stream: io.StringIO) -> None:
    bind_log_context(correlation_id="c-1", job_id=JOB_ID)
    logging.getLogger("x").info("one")
    logging.getLogger("y").info("two")
    for text in stream.getvalue().splitlines():
        assert json.loads(text)["job_id"] == JOB_ID
        assert json.loads(text)["correlation_id"] == "c-1"


def test_clear_removes_the_bound_context(stream: io.StringIO) -> None:
    bind_log_context(job_id=JOB_ID)
    clear_log_context()
    logging.getLogger("x").info("after")
    assert "job_id" not in last_line(stream)


def test_allowed_extras_are_kept_and_unknown_ones_dropped(stream: io.StringIO) -> None:
    logging.getLogger("x").info(
        "done", extra={"error_code": "INTERNAL", "duration_ms": 12, "tokens": 40, "stray": "x"}
    )
    line = last_line(stream)
    assert (line["error_code"], line["duration_ms"], line["tokens"]) == ("INTERNAL", 12, 40)
    assert "stray" not in line


def test_event_extra_names_the_event(stream: io.StringIO) -> None:
    logging.getLogger("x").info("free text", extra={"event": "request"})
    assert last_line(stream)["event"] == "request"


def test_personal_data_is_redacted(stream: io.StringIO) -> None:
    logging.getLogger("x").warning("candidate %s failed", FAKE_EMAIL)
    assert FAKE_EMAIL not in stream.getvalue()
    assert REDACTED in last_line(stream)["event"]


def test_exception_is_logged_by_type_only(stream: io.StringIO) -> None:
    try:
        raise ValueError(FAKE_EMAIL)
    except ValueError:
        logging.getLogger("x").exception("failed")
    assert FAKE_EMAIL not in stream.getvalue()
    assert last_line(stream)["exception"] == "ValueError"
