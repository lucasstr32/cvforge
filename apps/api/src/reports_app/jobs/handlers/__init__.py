"""What a job handler is, and the two ways it can fail. The handlers are `generate_report`
and `analyze_template`."""

from dataclasses import dataclass
from typing import Protocol

from reports_app.domain.entities import Job
from reports_app.domain.ports import UnitOfWork


class Retryable(Exception):
    """Worth trying again later, such as a busy model. Carries an error code from the catalog."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Fatal(Exception):
    """Trying again would give the same result, such as a PDF that is not a CV."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class WorkerContext:
    """What a handler gets besides the job. Each handler is built with its own unit-of-work
    factory, blob store and model gateway."""

    worker_id: str


class JobHandler(Protocol):
    kind: str

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        """Raises `Retryable` or `Fatal`. Any other error is treated as Fatal."""
        ...

    def give_up(self, uow: UnitOfWork, job: Job, error_code: str) -> None:
        """The job will not run again: mark what it works on (a report, a template) as failed.
        It writes through `uow` and does not commit: the worker commits it together with the
        job's own `dead` state, so the two happen together or not at all."""
        ...
