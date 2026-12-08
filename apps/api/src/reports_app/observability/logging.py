"""Keeps personal data out of logs.

Logs carry IDs and error codes only. The filter redacts emails, phone numbers,
file names and values stored under personal-data keys (also when nested), and
logs exceptions by type only, because their messages can echo document content.

Attach the filter to a handler, not to a logger: a handler sees every record
that is sent through it, including records from child loggers.
`configure_logging()` does this for the root logger.
"""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import PurePath
from typing import IO, Any

REDACTED = "[REDACTED]"

_EMAIL_RE = re.compile(r"[\w.+'%-]+(?:@|%40)[\w-]+(?:\.[\w-]+)*", re.IGNORECASE)
_FILE_RE = re.compile(
    r"[^\s\"'<>|]+\.(?:pdf|docx?|dotx?|docm|odt|rtf|txt|pages|jpe?g|png|zip)(?!\w)",
    re.IGNORECASE,
)
# 7+ digits with optional separators. Not matched when glued to a word or dash (IDs, UUIDs).
_PHONE_RE = re.compile(r"(?<![\w-])\+?\(?\d[\d\s().-]{5,}\d(?![\w-])")
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

# A key holds personal data if it contains one of these words (first_name, cv_path, ...).
PII_KEY_WORDS = ("name", "email", "phone", "address", "file", "path", "cv", "resume", "content")

# The only keys a JSON log line may carry besides the base fields. Anything else is dropped.
ALLOWED_KEYS = (
    "correlation_id",
    "job_id",
    "report_id",
    "template_version_id",
    "error_code",
    "duration_ms",
    "tokens",
    "method",
    "route",
    "status",
)

# Fields bound once per request or job. The formatter copies them onto every line.
_log_context: ContextVar[dict[str, Any] | None] = ContextVar("log_context", default=None)

# Attributes every LogRecord has. Anything else came from `extra=`.
_STANDARD_ATTRS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message"}


def _redact_phone(match: re.Match[str]) -> str:
    text = match.group(0)
    is_date = _ISO_DATE_RE.fullmatch(text.strip())
    has_enough_digits = sum(c.isdigit() for c in text) >= 7
    return REDACTED if has_enough_digits and not is_date else text


def scrub_text(text: str) -> str:
    """Redact emails, file names and phone numbers in free text."""
    text = _EMAIL_RE.sub(REDACTED, text)
    text = _FILE_RE.sub(REDACTED, text)
    return _PHONE_RE.sub(_redact_phone, text)


def scrub_value(value: Any, key: str = "") -> Any:
    """Scrub any value. Dicts, lists and tuples are scrubbed item by item."""
    if any(word in key.lower() for word in PII_KEY_WORDS):
        return REDACTED
    if isinstance(value, PurePath):
        return REDACTED  # folder names can hold a person's name, even with spaces
    if isinstance(value, dict):
        return {k: scrub_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(scrub_value(v) for v in value)
    if value is None or isinstance(value, bool | int | float):
        return value
    return scrub_text(str(value))  # strings, Paths and any other object


class PiiScrubFilter(logging.Filter):
    """Scrubs each log record in place. Safe to run more than once on a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not isinstance(record.msg, str):
            record.msg = scrub_value(record.msg)  # e.g. a dict logged as the message
        if record.args:
            record.args = scrub_value(record.args)
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = str(record.msg)  # a bad log call must not crash the application
        record.msg = scrub_text(message)
        record.args = None

        for key in set(record.__dict__) - _STANDARD_ATTRS:
            setattr(record, key, scrub_value(getattr(record, key), key))

        if record.exc_info and record.exc_info[0]:
            record.exc_text = record.exc_info[0].__name__  # type only, never the message
            record.exc_info = None
        return True


def bind_log_context(**fields: Any) -> None:
    """Add fields (correlation_id, job_id, ...) to every log line until cleared."""
    _log_context.set({**(_log_context.get() or {}), **fields})


def current_correlation_id() -> str | None:
    """The correlation ID bound to this request, for storing on a job."""
    return (_log_context.get() or {}).get("correlation_id")


def clear_log_context() -> None:
    _log_context.set({})


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with allowlisted keys only. Run it after PiiScrubFilter."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "event": getattr(record, "event", None) or record.getMessage(),
        }
        fields = {**(_log_context.get() or {}), **record.__dict__}
        for key in ALLOWED_KEYS:
            if fields.get(key) is not None:
                line[key] = scrub_value(fields[key], key)
        if record.exc_text:
            line["exception"] = record.exc_text  # the type name, set by PiiScrubFilter
        return json.dumps(line, default=str)


def configure_logging(
    level: int = logging.INFO, stream: IO[str] | None = None, service: str = "api"
) -> None:
    """Send all logging through one handler that scrubs every record and writes JSON."""
    handler = logging.StreamHandler(stream)
    handler.addFilter(PiiScrubFilter())
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # Uvicorn installs its own plain-text handlers. Hand its loggers to the root handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
