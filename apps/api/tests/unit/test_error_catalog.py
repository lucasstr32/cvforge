"""The error catalog matches docs/error-handling.md, and every raised code has a message."""

import re
from pathlib import Path
from typing import get_args

from reports_app.errors import MESSAGES, ErrorCode
from reports_app.jobs.handlers import analyze_template, generate_report
from reports_core.extraction.errors import ExtractionErrorCode
from reports_core.template.analyzer import TemplateTooLarge

API_SRC = Path(__file__).resolve().parents[2] / "src"
DOC = Path(__file__).resolve().parents[4] / "docs" / "error-handling.md"
# A table row: | `CODE` | "Message" |
ROW = re.compile(r'^\| `([A-Z_]+)` +\| "(.+)" +\|$')


def documented_messages() -> dict[str, str]:
    section = DOC.read_text().split("## User-facing messages", 1)[1].split("\n## ", 1)[0]
    rows = (ROW.match(line) for line in section.splitlines())
    return {row[1]: row[2] for row in rows if row}


def test_the_catalog_has_exactly_the_documented_codes() -> None:
    assert set(ErrorCode) == set(documented_messages())


def test_every_code_has_the_documented_message() -> None:
    assert {code.value: text for code, text in MESSAGES.items()} == documented_messages()


def codes_raised_by_job_handlers() -> set[str]:
    handlers = API_SRC / "reports_app" / "jobs" / "handlers"
    pattern = re.compile(r'(?:Fatal|Retryable)\("([A-Z_]+)"\)')
    return {code for path in handlers.glob("*.py") for code in pattern.findall(path.read_text())}


def test_every_raised_code_is_in_the_catalog() -> None:
    raised = (
        codes_raised_by_job_handlers()
        | set(get_args(ExtractionErrorCode))  # passed through by generate_report
        | set(generate_report._MODEL_FATAL)
        | set(analyze_template._MODEL_FATAL)
        | {TemplateTooLarge.code}
    )
    assert raised  # the scan found something
    assert raised <= set(ErrorCode)
