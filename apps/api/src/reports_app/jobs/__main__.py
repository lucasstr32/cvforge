"""Starts the worker: `python -m reports_app.jobs`. The deployed worker runs this command in the
api image.

It reads the same database settings as the api and runs until SIGTERM, which Container Apps
sends before it stops a replica. The loop then finishes the job it is running and returns. The
worker's `terminationGracePeriodSeconds` (infra/modules/containerapps.bicep) is 10 minutes, so
one model call with its retries can finish. A job still running after that is cut off: its
lease runs out and another claim runs it again.

A user can stop a job: its lease is removed, no further model call is made (`StopCheck`) and the
job ends quietly. A model call in progress is not cut off, so the worker is free after it.

Before the loop starts, anything left without a job by an earlier crash is failed
(`jobs/reconcile.py`).

It runs `generate_report` and `analyze_template`.
"""

import dataclasses
import os
import signal
import socket
import uuid
from collections.abc import Callable, Mapping
from typing import Protocol

from reports_app.config import DbSettings, StorageSettings
from reports_app.domain.ports import UnitOfWork
from reports_app.jobs.handlers import JobHandler, WorkerContext
from reports_app.jobs.handlers.analyze_template import AnalyzeTemplateHandler
from reports_app.jobs.handlers.generate_report import GenerateReportHandler
from reports_app.jobs.queue import PostgresJobQueue
from reports_app.jobs.reconcile import fail_orphaned
from reports_app.jobs.stop_check import StopCheck
from reports_app.jobs.worker import Worker
from reports_app.observability.logging import configure_logging
from reports_app.persistence.credential import credential_for
from reports_app.persistence.engine import make_engine
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.storage.factory import make_blob_store
from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.llm.limits import CallLimits
from reports_core.template.analyzer import DEFAULT_BUDGET, AnalysisBudget


class Stoppable(Protocol):
    def stop(self) -> None: ...


def stop_on_sigterm(worker: Stoppable) -> None:
    signal.signal(signal.SIGTERM, lambda _signum, _frame: worker.stop())


def new_worker_id() -> str:
    """The host name tells replicas apart in the jobs table; the suffix tells restarts apart."""
    return f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"


def _analysis_budget(env: Mapping[str, str]) -> AnalysisBudget:
    value = env.get("TEMPLATE_ANALYSIS_MAX_CALLS")
    if not value:
        return DEFAULT_BUDGET
    try:
        max_calls = int(value)
    except ValueError:
        max_calls = 0
    if max_calls <= 0:
        raise ValueError("TEMPLATE_ANALYSIS_MAX_CALLS must be a whole number above zero")
    return dataclasses.replace(DEFAULT_BUDGET, max_calls=max_calls)


def make_handlers(
    env: Mapping[str, str],
    make_unit_of_work: Callable[[], UnitOfWork],
    before_call: Callable[[], None] | None = None,
) -> list[JobHandler]:
    """`before_call` runs before every model call of both gateways (see `StopCheck`)."""
    store = make_blob_store(StorageSettings.from_env(env), env.get("AZURE_CLIENT_ID"))
    settings = LlmSettings.from_env(env)
    gateway = make_gateway(settings, before_call)
    limits = CallLimits.from_settings(settings)
    budget = _analysis_budget(env)
    # A second model that reviews the template analysis. It is a gateway of its own, so it has
    # its own per-minute token budget (the quota of a Gemini model is per model anyway).
    reviewer = None
    if settings.provider == "gemini" and settings.gemini_review_model:
        reviewer = make_gateway(
            dataclasses.replace(settings, gemini_model=settings.gemini_review_model),
            before_call,
        )
    return [
        GenerateReportHandler(make_unit_of_work, store, gateway, limits=limits),
        AnalyzeTemplateHandler(
            make_unit_of_work, store, gateway, limits=limits, budget=budget, reviewer=reviewer
        ),
    ]


def main(env: Mapping[str, str] | None = None) -> None:
    env = os.environ if env is None else env
    configure_logging(service="worker")
    db = DbSettings.app(env)
    engine = make_engine(db, env, credential_for(db, env))

    def new_uow() -> UnitOfWork:
        return SqlUnitOfWork(engine)

    context = WorkerContext(worker_id=new_worker_id())
    stop_check = StopCheck(new_uow, context.worker_id)
    handlers = make_handlers(env, new_uow, stop_check.check)
    worker = Worker(PostgresJobQueue(engine), handlers, context, new_uow, stop_check=stop_check)
    stop_on_sigterm(worker)
    fail_orphaned(new_uow)
    worker.run()


if __name__ == "__main__":
    main()
