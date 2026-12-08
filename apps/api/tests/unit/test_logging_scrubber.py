"""The log scrubber must redact personal data. All values here are fake."""

import io
import logging

import pytest

from reports_app.observability.logging import REDACTED, PiiScrubFilter, scrub_text

FAKE_EMAIL = "jane.doe@example.com"
FAKE_PHONE = "+1 555-010-0199"
FAKE_FILE = "jane_doe_cv.pdf"


@pytest.fixture
def stream() -> io.StringIO:
    return io.StringIO()


@pytest.fixture
def logger(stream: io.StringIO) -> logging.Logger:
    handler = logging.StreamHandler(stream)
    handler.addFilter(PiiScrubFilter())
    handler.setFormatter(
        logging.Formatter("%(message)s | %(file_name)s", defaults={"file_name": "-"})
    )
    log = logging.getLogger("test.scrubber")
    log.handlers = [handler]
    log.propagate = False
    log.setLevel(logging.INFO)
    return log


def test_redacts_email_in_message(logger: logging.Logger, stream: io.StringIO) -> None:
    logger.info("candidate %s uploaded", FAKE_EMAIL)
    assert FAKE_EMAIL not in stream.getvalue()
    assert REDACTED in stream.getvalue()


def test_redacts_phone_in_message(logger: logging.Logger, stream: io.StringIO) -> None:
    logger.info("call me on %s", FAKE_PHONE)
    assert FAKE_PHONE not in stream.getvalue()
    assert "555-010-0199" not in stream.getvalue()


def test_redacts_file_name_key(logger: logging.Logger, stream: io.StringIO) -> None:
    logger.info("upload received", extra={"file_name": FAKE_FILE})
    assert FAKE_FILE not in stream.getvalue()


def test_keeps_ids_and_error_codes(logger: logging.Logger, stream: io.StringIO) -> None:
    logger.info("job %s failed with %s", "job-123", "E_EXTRACT_TIMEOUT")
    out = stream.getvalue()
    assert "job-123" in out
    assert "E_EXTRACT_TIMEOUT" in out


def test_exception_logs_type_not_message(logger: logging.Logger, stream: io.StringIO) -> None:
    try:
        raise ValueError(f"bad content from {FAKE_EMAIL}")
    except ValueError:
        logger.exception("extraction failed")
    out = stream.getvalue()
    assert "ValueError" in out
    assert FAKE_EMAIL not in out
    assert "bad content" not in out


def test_scrub_text_is_idempotent() -> None:
    once = scrub_text(f"{FAKE_EMAIL} {FAKE_PHONE}")
    assert scrub_text(once) == once
