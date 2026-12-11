"""The error catalog. Codes and user messages are in docs/error-handling.md,
and a test keeps the two the same.

An AppError carries a stable code and an HTTP status, never a message built from user data.
`api/error_responses.py` turns it into the error response. Job failures store a code from this
catalog on the report or template version.
"""

from enum import StrEnum


class ErrorCode(StrEnum):
    # Upload and document checks
    UNSUPPORTED_FILE = "UNSUPPORTED_FILE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    TOO_MANY_PAGES = "TOO_MANY_PAGES"
    PDF_ENCRYPTED = "PDF_ENCRYPTED"
    PDF_UNREADABLE = "PDF_UNREADABLE"
    NOT_A_CV = "NOT_A_CV"
    MULTIPLE_CANDIDATES = "MULTIPLE_CANDIDATES"
    # The model
    AI_BUSY = "AI_BUSY"
    AI_DAILY_LIMIT = "AI_DAILY_LIMIT"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    AI_REJECTED_CONTENT = "AI_REJECTED_CONTENT"
    EXTRACTION_INVALID = "EXTRACTION_INVALID"
    # Templates
    TEMPLATE_REJECTED = "TEMPLATE_REJECTED"
    TEMPLATE_NOT_UNDERSTOOD = "TEMPLATE_NOT_UNDERSTOOD"
    TEMPLATE_TOO_LARGE = "TEMPLATE_TOO_LARGE"
    NO_TEMPLATE = "NO_TEMPLATE"
    INVALID_STATE = "INVALID_STATE"
    # Requests
    RATE_LIMITED = "RATE_LIMITED"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    INVALID_INPUT = "INVALID_INPUT"
    TOO_MANY_FILES = "TOO_MANY_FILES"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
    INTERNAL = "INTERNAL"
    # Stopped by a user: stored on the report or template version, never sent as an error
    STOPPED = "STOPPED"
    # Accounts
    INVALID_EMAIL = "INVALID_EMAIL"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_BLOCKED = "ACCOUNT_BLOCKED"
    ACCOUNT_EXISTS = "ACCOUNT_EXISTS"
    INVALID_LINK = "INVALID_LINK"
    WEAK_PASSWORD = "WEAK_PASSWORD"
    EMAIL_NOT_SENT = "EMAIL_NOT_SENT"
    SETUP_CLOSED = "SETUP_CLOSED"
    SETUP_CODE_INVALID = "SETUP_CODE_INVALID"
    ACCOUNT_NOT_FOUND = "ACCOUNT_NOT_FOUND"
    OWN_ACCOUNT = "OWN_ACCOUNT"
    LAST_MANAGER = "LAST_MANAGER"


# Fixed text only: a message never includes document content, file names or stack traces.
# `{correlation_id}` is filled in when the answer is built.
MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.UNSUPPORTED_FILE: "Only PDF files can be uploaded as CVs.",
    ErrorCode.FILE_TOO_LARGE: "This file is larger than 2 MB. Please upload a smaller PDF.",
    ErrorCode.TOO_MANY_PAGES: "This PDF has more than 7 pages. Please upload the CV only.",
    ErrorCode.PDF_ENCRYPTED: "This PDF is password-protected. Please upload an unprotected copy.",
    ErrorCode.PDF_UNREADABLE: (
        "We couldn't read this PDF. Try exporting it again from the original document."
    ),
    ErrorCode.NOT_A_CV: "This document doesn't look like a CV. Check the file and upload it again.",
    ErrorCode.MULTIPLE_CANDIDATES: (
        "This file seems to contain more than one CV. Please upload one CV per file."
    ),
    ErrorCode.AI_BUSY: (
        "The AI service is busy right now. Your report wasn't generated — "
        "try 'Generate again' in a few minutes."
    ),
    ErrorCode.AI_DAILY_LIMIT: "The daily AI limit has been reached. Try again tomorrow.",
    ErrorCode.AI_UNAVAILABLE: (
        "The AI service is unavailable. Please try again later; if it persists, contact support."
    ),
    ErrorCode.AI_REJECTED_CONTENT: (
        "The AI service declined to process this document. "
        "Please check the file or prepare this report manually."
    ),
    ErrorCode.EXTRACTION_INVALID: (
        "We couldn't extract the data reliably from this CV. Try 'Generate again'."
    ),
    ErrorCode.TEMPLATE_REJECTED: (
        "This template contains content we don't accept (for example macros or external links). "
        "Save it as a plain .docx and upload again."
    ),
    ErrorCode.TEMPLATE_NOT_UNDERSTOOD: (
        "We couldn't identify where the data goes in this template. Check it and upload again."
    ),
    ErrorCode.TEMPLATE_TOO_LARGE: (
        "This template is too long for us to read in one go. Try a shorter version."
    ),
    ErrorCode.NO_TEMPLATE: "No template in use — ask a Manager.",
    ErrorCode.INVALID_STATE: "This template is in use or has changed. Reload the page.",
    ErrorCode.RATE_LIMITED: "You're doing that too often. Please wait a few minutes and try again.",
    ErrorCode.UNAUTHENTICATED: "Your session has expired. Please sign in again.",
    ErrorCode.FORBIDDEN: "Your role doesn't allow this action.",
    ErrorCode.NOT_FOUND: "We couldn't find that file. Go back and try again.",
    ErrorCode.INVALID_INPUT: (
        "Check the form: a job title and a hiring company are needed, each up to 200 characters."
    ),
    ErrorCode.TOO_MANY_FILES: "Upload at most 10 files at a time.",
    ErrorCode.REQUEST_TOO_LARGE: (
        "This upload is too large. Upload at most 10 PDFs of up to 2 MB each."
    ),
    ErrorCode.STORAGE_UNAVAILABLE: "The file could not be saved. Please try again.",
    ErrorCode.INTERNAL: (
        "Something went wrong on our side. Please try again; reference: {correlation_id}."
    ),
    ErrorCode.STOPPED: "This was stopped before it finished. You can start it again.",
    ErrorCode.INVALID_EMAIL: "Enter a valid email address.",
    ErrorCode.INVALID_CREDENTIALS: "The email or password is not correct.",
    ErrorCode.ACCOUNT_BLOCKED: "This account is blocked. Ask a Manager to unblock it.",
    ErrorCode.ACCOUNT_EXISTS: "An account with this email address already exists.",
    ErrorCode.INVALID_LINK: "This link no longer works. Ask for a new one.",
    ErrorCode.WEAK_PASSWORD: (
        "Choose a password of 8 to 128 characters. It must not be your email address, "
        "a common password or a simple pattern such as 12345678."
    ),
    ErrorCode.EMAIL_NOT_SENT: "The email could not be sent. Please try again later.",
    ErrorCode.SETUP_CLOSED: "Setup is already done. Sign in, or ask a Manager for an invitation.",
    ErrorCode.SETUP_CODE_INVALID: "The setup code is not correct.",
    ErrorCode.ACCOUNT_NOT_FOUND: "We couldn't find that account. Reload the page.",
    ErrorCode.OWN_ACCOUNT: "You can't change or delete your own account.",
    ErrorCode.LAST_MANAGER: (
        "There must always be one active Manager. Make someone else a Manager first."
    ),
}


class AppError(Exception):
    def __init__(
        self, code: ErrorCode, status_code: int, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(code.value)
        self.code = code
        self.status_code = status_code
        self.headers = headers or {}


def unauthenticated() -> AppError:
    return AppError(ErrorCode.UNAUTHENTICATED, 401)


def forbidden() -> AppError:
    return AppError(ErrorCode.FORBIDDEN, 403)


def not_found() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, 404)


def invalid_input() -> AppError:
    return AppError(ErrorCode.INVALID_INPUT, 400)


def storage_unavailable() -> AppError:
    return AppError(ErrorCode.STORAGE_UNAVAILABLE, 503)


def unsupported_file() -> AppError:
    return AppError(ErrorCode.UNSUPPORTED_FILE, 400)


def file_too_large() -> AppError:
    return AppError(ErrorCode.FILE_TOO_LARGE, 400)


def too_many_files() -> AppError:
    return AppError(ErrorCode.TOO_MANY_FILES, 400)


def template_rejected() -> AppError:
    return AppError(ErrorCode.TEMPLATE_REJECTED, 400)


def no_template() -> AppError:
    return AppError(ErrorCode.NO_TEMPLATE, 409)


def rate_limited(retry_after_seconds: int) -> AppError:
    return AppError(ErrorCode.RATE_LIMITED, 429, {"Retry-After": str(retry_after_seconds)})


def invalid_policy() -> AppError:
    """A policy change that names an unknown key or a value the field or section cannot take."""
    return AppError(ErrorCode.INVALID_INPUT, 422)


def invalid_state() -> AppError:
    """The version is not in a state that allows this action, such as confirming it twice."""
    return AppError(ErrorCode.INVALID_STATE, 409)


def invalid_email() -> AppError:
    return AppError(ErrorCode.INVALID_EMAIL, 400)


def invalid_credentials() -> AppError:
    """One answer for an unknown email, a wrong password and an account not yet activated."""
    return AppError(ErrorCode.INVALID_CREDENTIALS, 401)


def account_blocked(status_code: int = 403) -> AppError:
    return AppError(ErrorCode.ACCOUNT_BLOCKED, status_code)


def account_exists() -> AppError:
    return AppError(ErrorCode.ACCOUNT_EXISTS, 409)


def invalid_link() -> AppError:
    """One answer for an unknown, used or expired link, so a guess learns nothing."""
    return AppError(ErrorCode.INVALID_LINK, 400)


def weak_password() -> AppError:
    return AppError(ErrorCode.WEAK_PASSWORD, 400)


def email_not_sent() -> AppError:
    return AppError(ErrorCode.EMAIL_NOT_SENT, 503)


def setup_closed() -> AppError:
    return AppError(ErrorCode.SETUP_CLOSED, 409)


def setup_code_invalid() -> AppError:
    return AppError(ErrorCode.SETUP_CODE_INVALID, 403)


def account_not_found() -> AppError:
    return AppError(ErrorCode.ACCOUNT_NOT_FOUND, 404)


def own_account() -> AppError:
    return AppError(ErrorCode.OWN_ACCOUNT, 409)


def last_manager() -> AppError:
    return AppError(ErrorCode.LAST_MANAGER, 409)
