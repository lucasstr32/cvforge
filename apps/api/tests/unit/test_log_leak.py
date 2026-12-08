"""No personal data from a CV may reach a log line (docs/testing.md, the log-capture test).

It runs the whole report job through the worker on a synthetic CV, with the real gateway
wrapper around the recorded model answers, captures every log line, and looks for what the CV
and the extraction contain. The names, emails and phone numbers here are all synthetic.
"""

import io
import logging
import re
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from test_generate_report import FIXTURES, Case

from reports_app.domain.entities import Job
from reports_app.jobs.handlers import WorkerContext
from reports_app.jobs.worker import Worker
from reports_app.observability.logging import clear_log_context, configure_logging
from reports_core.llm.gateway import ResilientGateway
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.retry import RetryPolicy
from reports_core.llm.token_budget import TokenBudget


class OneJobQueue:
    def __init__(self, job: Job) -> None:
        self.waiting = [job]
        self.calls: list[str] = []

    def claim(self, worker_id: str, kinds: object) -> Job | None:
        return self.waiting.pop(0) if self.waiting else None

    def complete(self, job_id: UUID, worker_id: str) -> bool:
        self.calls.append("complete")
        return True

    def retry_later(self, *args: Any) -> bool:
        self.calls.append("retry_later")
        return True

    def mark_dead(self, *args: Any) -> bool:
        self.calls.append("mark_dead")
        return True


@pytest.fixture
def logs() -> Iterator[io.StringIO]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    stream = io.StringIO()
    configure_logging(stream=stream, service="worker")
    yield stream
    root.handlers, root.level = saved_handlers, saved_level
    clear_log_context()


def strings_in(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings_in(item)


def test_a_report_run_writes_no_cv_content_to_the_logs(logs: io.StringIO) -> None:
    case = Case("multi-position")
    gateway = ResilientGateway(
        ReplayLlmClient(FIXTURES / "cassettes"), TokenBudget(1_000_000), RetryPolicy()
    )
    queue = OneJobQueue(case.job)

    Worker(
        queue, [case.handler(gateway)], WorkerContext(worker_id="w1"), case.store.new_uow
    ).run_once()

    assert queue.calls == ["complete"]
    assert case.report.status == "ready"
    text = logs.getvalue()
    assert '"job_done"' in text and '"llm_call"' in text  # the run was in fact logged
    assert case.report.extraction is not None
    # Every value the model extracted, plus the name the app derived from it.
    secrets = [s for s in strings_in(case.report.extraction) if len(s) >= 5]
    secrets.append(case.candidate.display_name or "")
    assert len(secrets) > 3  # the check is not empty
    for secret in secrets:
        assert secret.lower() not in text.lower()
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)  # no email of any kind
