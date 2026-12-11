"""The `generate_report` job: one CV in, one Word report out.

See docs/architecture.md and docs/error-handling.md.

The handler only orchestrates: take the template in use, read the CV, extract, render, store.
Reading, extraction and rendering live in `reports_core`. Each step has its own unit of work, so
the status the consultant sees is committed as soon as the step starts.

Errors become the codes of docs/error-handling.md. A busy model is `Retryable`: the report goes
back to `queued` and the worker runs the job again later. Everything else known is `Fatal`; anything
unknown reaches the worker as an unexpected error and is stored as `INTERNAL`. Nothing from the
CV or the extraction is ever put in an error or a log line.
"""

import io
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from reports_app.domain.entities import Job, Position, TemplateVersion
from reports_app.domain.ports import UnitOfWork
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.services.regeneration import supersede_older
from reports_app.services.render_values import build_render_values, candidate_name
from reports_app.services.report_status import move_report
from reports_app.storage.blob_store import BlobStore
from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.extractor import extract
from reports_core.extraction.pdf_reader import read_pdf
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import DEFAULT_LIMITS, CallLimits
from reports_core.llm.types import LlmGateway
from reports_core.rendering.errors import RenderError
from reports_core.rendering.renderer import render
from reports_core.template.template_map import TemplateMap

logger = logging.getLogger(__name__)

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_FINAL = ("ready", "failed")
# Model errors that are not worth another try. The rest (a bug of ours) become INTERNAL.
_MODEL_FATAL = ("AI_UNAVAILABLE", "AI_REJECTED_CONTENT", "AI_DAILY_LIMIT")


@dataclass(frozen=True)
class _Work:
    """What the later steps need, read once at the start."""

    position: Position
    template: TemplateVersion
    cv_blob_key: str
    cv_id: UUID


class GenerateReportHandler:
    kind = "generate_report"

    def __init__(
        self,
        new_uow: Callable[[], UnitOfWork],
        store: BlobStore,
        gateway: LlmGateway,
        today: Callable[[], date] = date.today,
        limits: CallLimits = DEFAULT_LIMITS,
    ) -> None:
        self._new_uow = new_uow
        self._store = store
        self._gateway = gateway
        self._today = today
        self._limits = limits

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        report_id = job.subject_id
        work = self._start(report_id)
        if work is None:
            return  # already final, or another worker is further along
        try:
            self._run(report_id, work)
        except LlmError as error:
            if error.code == "AI_BUSY":
                self._back_to_queued(report_id)
                raise Retryable("AI_BUSY") from None
            raise Fatal(error.code if error.code in _MODEL_FATAL else "INTERNAL") from None
        except ExtractionError as error:
            raise Fatal(error.code) from None
        except RenderError:
            raise Fatal("INTERNAL") from None

    def give_up(self, uow: UnitOfWork, job: Job, error_code: str) -> None:
        move_report(uow.reports, job.subject_id, "failed", error_code)

    def _start(self, report_id: UUID) -> _Work | None:
        """Pins the template and moves the report to `reading_cv`."""
        with self._new_uow() as uow:
            report = uow.reports.get(report_id)
            if report is None or report.status in _FINAL:
                return None
            candidate = uow.candidates.get(report.candidate_id)
            position = uow.positions.get(candidate.position_id) if candidate else None
            cv = uow.cv_documents.get(report.cv_document_id)
            if position is None or cv is None:
                return None  # a Manager deleted the candidate meanwhile
            # A report always uses the version in use. The position keeps no version.
            template = uow.template_versions.get_active()
            if template is None:
                raise Fatal("NO_TEMPLATE")
            if report.status != "queued":  # a crashed run: start again from the top
                move_report(uow.reports, report_id, "queued")
            if not move_report(uow.reports, report_id, "reading_cv"):
                return None  # stopped meanwhile
            # Read again after the move: `update` writes every field as loaded, so the report
            # loaded above could undo a stop that came in between.
            report = uow.reports.get(report_id)
            assert report is not None  # the move just worked in this transaction
            report.template_version_id = template.id
            uow.reports.update(report)
            uow.commit()
            return _Work(position, template, cv.blob_key, cv.id)

    def _run(self, report_id: UUID, work: _Work) -> None:
        template = work.template
        # Read now: if another version is put in use, this one may be deleted while the model works.
        template_docx = self._read(template.blob_key)
        pdf = read_pdf(self._read(work.cv_blob_key))
        # In each step the status moves first, and what the step produced is saved only if it
        # moved. A report that was stopped (or deleted) misses the move, so nothing is saved.
        with self._new_uow() as uow:
            if not move_report(uow.reports, report_id, "extracting"):
                return  # stopped or deleted meanwhile, or another worker is further along
            cv = uow.cv_documents.get(work.cv_id)
            if cv is None:
                return  # a Manager deleted the candidate meanwhile
            cv.pages = len(pdf.pages)
            uow.cv_documents.update(cv)
            uow.commit()

        assert template.extraction_schema is not None and template.template_map is not None
        extraction = extract(pdf, template.extraction_schema, self._gateway, self._limits).data
        with self._new_uow() as uow:
            if not move_report(uow.reports, report_id, "rendering"):
                return
            # Read after the move: `update` writes the columns as loaded, so a report loaded
            # before it would write the old status back.
            report = uow.reports.get(report_id)
            if report is None:
                return  # deleted meanwhile
            report.extraction = extraction
            uow.reports.update(report)
            candidate = uow.candidates.get(report.candidate_id)
            if candidate is not None and (name := candidate_name(extraction)):
                candidate.display_name = name
                uow.candidates.update(candidate)
            uow.commit()

        values = build_render_values(extraction, work.position, self._today())
        docx = render(template_docx, TemplateMap.model_validate(template.template_map), values)
        key = f"reports/{report_id}.docx"
        self._store.put(key, io.BytesIO(docx), DOCX)
        with self._new_uow() as uow:
            if not move_report(uow.reports, report_id, "ready"):
                # Stopped or deleted while rendering: the file just written has no owner. If
                # the report is `ready`, another worker finished it and wrote the same file.
                report = uow.reports.get(report_id)
                if report is None or report.status == "failed":
                    self._delete_quietly(key)
                return
            report = uow.reports.get(report_id)
            assert report is not None  # the move just worked in this transaction
            report.blob_key = key
            uow.reports.update(report)
            old_keys = supersede_older(uow, report)
            uow.commit()
        for old_key in old_keys:  # after the commit, best effort
            self._delete_quietly(old_key)

    def _delete_quietly(self, key: str) -> None:
        try:
            self._store.delete(key)
        except Exception as error:  # a failed clean-up must not fail a finished report
            logger.warning("report file clean-up failed: %s", type(error).__name__)

    def _back_to_queued(self, report_id: UUID) -> None:
        with self._new_uow() as uow:
            move_report(uow.reports, report_id, "queued")
            uow.commit()

    def _read(self, key: str) -> bytes:
        with self._store.open(key) as stream:
            return stream.read()
