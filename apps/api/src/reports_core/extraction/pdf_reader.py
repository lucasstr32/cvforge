"""Reads a PDF in a locked-down child process.

The child gets the PDF bytes on stdin and answers with one JSON object on stdout:
`{"pages": [{"text": ...} | {"png": <base64>}], "truncated": bool}` or `{"error": <code>}`.
"""

import base64
import binascii
import json
import subprocess
import sys
from dataclasses import dataclass

from .errors import ExtractionError

MAX_BYTES = 2 * 1024 * 1024
_TIMEOUT_SECONDS = 30.0
_CHILD_COMMAND = [sys.executable, "-I", "-m", "reports_core.extraction._pdf_child"]
_CHILD_ERRORS = {"PDF_ENCRYPTED", "PDF_UNREADABLE", "TOO_MANY_PAGES"}


@dataclass(frozen=True)
class PdfContent:
    pages: list[str | bytes]  # a str is a text page, bytes is a PNG of a page without text
    truncated: bool  # some image pages were left out (over the image limit)


def read_pdf(data: bytes) -> PdfContent:
    if len(data) > MAX_BYTES:
        raise ExtractionError("FILE_TOO_LARGE")
    try:
        result = subprocess.run(
            _CHILD_COMMAND,
            input=data,
            capture_output=True,
            env={},  # nothing is inherited, so no secret reaches the child
            timeout=_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise ExtractionError("PDF_UNREADABLE") from None
    if result.returncode != 0:
        raise ExtractionError("PDF_UNREADABLE")
    return _parse(result.stdout)


def _parse(output: bytes) -> PdfContent:
    try:
        answer = json.loads(output)
        if "error" in answer:
            code = answer["error"]
            raise ExtractionError(code if code in _CHILD_ERRORS else "PDF_UNREADABLE")
        pages = [
            item["text"] if "text" in item else base64.b64decode(item["png"], validate=True)
            for item in answer["pages"]
        ]
        return PdfContent(pages=pages, truncated=bool(answer["truncated"]))
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise ExtractionError("PDF_UNREADABLE") from None
