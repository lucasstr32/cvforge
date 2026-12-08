"""The one error type extraction raises. Messages never hold CV text."""

from typing import Literal

ExtractionErrorCode = Literal[
    "EXTRACTION_INVALID",
    "FILE_TOO_LARGE",
    "MULTIPLE_CANDIDATES",
    "NOT_A_CV",
    "PDF_ENCRYPTED",
    "PDF_UNREADABLE",
    "TOO_MANY_PAGES",
]


class ExtractionError(Exception):
    def __init__(self, code: ExtractionErrorCode) -> None:
        super().__init__(code)
        self.code = code
