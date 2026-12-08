"""More scrubber cases: nested data, key variants, file names, handler placement.

All values here are fake.
"""

import io
import logging
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from reports_app.observability.logging import REDACTED, PiiScrubFilter, configure_logging

FAKE_EMAIL = "jane.doe@example.com"
FAKE_NAME = "Jane Doe"
FAKE_FILE = "jane_doe_cv.pdf"


class Capture(logging.Handler):
    """Keeps records and formatted lines. The scrub filter is attached to it, as in production."""

    def __init__(self) -> None:
        super().__init__()
        self.addFilter(PiiScrubFilter())
        self.records: list[logging.LogRecord] = []
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)
        self.lines.append(self.format(record))


@pytest.fixture
def capture() -> Iterator[Capture]:
    """A handler on a parent logger. The tests log through a child logger."""
    handler = Capture()
    parent = logging.getLogger("test.coverage")
    parent.handlers = [handler]
    parent.propagate = False
    parent.setLevel(logging.INFO)
    yield handler
    parent.handlers = []


def log() -> logging.Logger:
    return logging.getLogger("test.coverage.child")


def test_handler_filter_scrubs_records_from_child_loggers(capture: Capture) -> None:
    log().info("mail %s", FAKE_EMAIL)
    assert FAKE_EMAIL not in capture.lines[0]


def test_exception_logs_type_only(capture: Capture) -> None:
    try:
        raise ValueError(f"bad content from {FAKE_EMAIL}")
    except ValueError:
        log().exception("extraction failed")
    assert "ValueError" in capture.lines[0]
    assert FAKE_EMAIL not in capture.lines[0]


def test_dict_args_redact_pii_keys(capture: Capture) -> None:
    log().info("cand %(name)s ref %(job_id)s", {"name": FAKE_NAME, "job_id": "job-123"})
    assert FAKE_NAME not in capture.lines[0]
    assert "job-123" in capture.lines[0]


@pytest.mark.parametrize(
    "file_name", [FAKE_FILE, "JANE_DOE_CV.PDF", "resume.docx", "notes.odt", "cv.DocX"]
)
def test_file_names_in_free_text_are_redacted(capture: Capture, file_name: str) -> None:
    log().info("parsed %s ok", file_name)
    assert file_name not in capture.lines[0]


def test_path_objects_are_redacted(capture: Capture) -> None:
    log().info("saved %s", Path("/uploads") / FAKE_FILE)
    assert FAKE_FILE not in capture.lines[0]


def test_path_with_spaces_is_fully_redacted(capture: Capture) -> None:
    log().info("saved %s", Path("/uploads") / "Jane Doe" / "my cv.docx")
    assert "Jane" not in capture.lines[0]


def test_dict_used_as_message_is_scrubbed(capture: Capture) -> None:
    log().info({"full_name": FAKE_NAME})  # type: ignore[arg-type]
    assert FAKE_NAME not in capture.lines[0]


@pytest.mark.parametrize(("message", "args"), [("%s %s", (1,)), ("n %d", (Decimal(3),))])
def test_bad_log_call_does_not_raise(
    capture: Capture, message: str, args: tuple[object, ...]
) -> None:
    log().info(message, *args)
    assert len(capture.lines) == 1


@pytest.mark.parametrize(
    "address",
    ["jane.doe%40example.com", "jane.doe%40EXAMPLE.com", "o'brien@example.com", "j@localhost"],
)
def test_odd_email_forms_are_redacted(capture: Capture, address: str) -> None:
    log().info("contact %s", address)
    local_part = address.split("@")[0].split("%40")[0]
    assert local_part not in capture.lines[0]


@pytest.mark.parametrize(
    "key", ["first_name", "user_email", "phone_number", "cv_path", "candidate_address"]
)
def test_pii_key_variants_are_redacted(capture: Capture, key: str) -> None:
    log().info("event", extra={key: "some value"})
    assert getattr(capture.records[0], key) == REDACTED


def test_nested_extra_data_is_scrubbed(capture: Capture) -> None:
    candidate: dict[str, Any] = {"email": FAKE_EMAIL, "name": FAKE_NAME, "job_id": "job-123"}
    log().info("event", extra={"candidate": candidate})
    scrubbed = capture.records[0].candidate  # type: ignore[attr-defined]
    assert scrubbed["email"] == REDACTED
    assert scrubbed["name"] == REDACTED
    assert scrubbed["job_id"] == "job-123"


def test_non_string_extra_objects_are_scrubbed(capture: Capture) -> None:
    log().info("event", extra={"target": Path("/x") / FAKE_FILE})
    assert FAKE_FILE not in str(capture.records[0].target)  # type: ignore[attr-defined]


def test_ids_codes_numbers_and_dates_survive(capture: Capture) -> None:
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    log().info("job %s took %d ms on %s code %s", uuid, 250, "2026-11-13", "E_EXTRACT_TIMEOUT")
    for kept in (uuid, "250", "2026-11-13", "E_EXTRACT_TIMEOUT"):
        assert kept in capture.lines[0]


def test_configure_logging_scrubs_any_logger() -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    try:
        configure_logging(stream=stream)
        logging.getLogger("some.third.party").warning("mail %s", FAKE_EMAIL)
    finally:
        root.handlers, root.level = saved_handlers, saved_level
    assert FAKE_EMAIL not in stream.getvalue()
    assert REDACTED in stream.getvalue()
