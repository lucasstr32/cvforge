"""The `analyze_template` job: one uploaded template in, a map and a schema to review out.

The handler reads the blob, runs the template analysis and saves the result on the template
version, which then waits for the Manager in `pending_review`. Errors become the codes of
docs/error-handling.md. A busy model is `Retryable`; everything else known is `Fatal`, and
when the job is dead `give_up` marks the version `failed` with the code in `note`. Nothing from
the template is put in an error or a log line.
"""

from collections.abc import Callable
from uuid import UUID

from reports_app.domain.entities import Job
from reports_app.domain.ports import UnitOfWork
from reports_app.jobs.handlers import Fatal, Retryable, WorkerContext
from reports_app.storage.blob_store import BlobStore
from reports_core.docx_safety import UnsafeDocxError
from reports_core.llm.errors import LlmError
from reports_core.llm.limits import DEFAULT_LIMITS, CallLimits
from reports_core.llm.types import LlmGateway
from reports_core.template.analyzer import (
    TemplateAnalysisFailed,
    TemplateTooLarge,
    analyze_template,
)

# Model errors that are not worth another try. The rest (a bug of ours) become INTERNAL.
_MODEL_FATAL = ("AI_UNAVAILABLE", "AI_REJECTED_CONTENT", "AI_DAILY_LIMIT")


class AnalyzeTemplateHandler:
    kind = "analyze_template"

    def __init__(
        self,
        new_uow: Callable[[], UnitOfWork],
        store: BlobStore,
        gateway: LlmGateway,
        limits: CallLimits = DEFAULT_LIMITS,
    ) -> None:
        self._new_uow = new_uow
        self._store = store
        self._gateway = gateway
        self._limits = limits

    def handle(self, job: Job, ctx: WorkerContext) -> None:
        blob_key = self._blob_key_if_analyzing(job.subject_id)
        if blob_key is None:
            return  # cancelled, or already analyzed
        with self._store.open(blob_key) as stream:
            docx = stream.read()
        try:
            result = analyze_template(docx, self._gateway, self._limits)
        except LlmError as error:
            if error.code == "AI_BUSY":
                raise Retryable("AI_BUSY") from None
            raise Fatal(error.code if error.code in _MODEL_FATAL else "INTERNAL") from None
        except TemplateAnalysisFailed:
            raise Fatal("TEMPLATE_NOT_UNDERSTOOD") from None
        except TemplateTooLarge as error:
            raise Fatal(error.code) from None
        except UnsafeDocxError:
            raise Fatal("TEMPLATE_REJECTED") from None
        with self._new_uow() as uow:
            version = uow.template_versions.get(job.subject_id)
            if version is None or version.status != "analyzing":
                return  # cancelled while the model was working
            version.status = "pending_review"
            version.template_map = result.template_map.model_dump()
            version.extraction_schema = result.extraction_schema
            version.analysis_warnings = result.warnings
            uow.template_versions.update(version)
            uow.commit()

    def give_up(self, job: Job, error_code: str) -> None:
        with self._new_uow() as uow:
            version = uow.template_versions.get(job.subject_id)
            if version is not None and version.status == "analyzing":
                version.status = "failed"
                version.note = error_code
                uow.template_versions.update(version)
                uow.commit()

    def _blob_key_if_analyzing(self, version_id: UUID) -> str | None:
        with self._new_uow() as uow:
            version = uow.template_versions.get(version_id)
            if version is None or version.status != "analyzing":
                return None
            return version.blob_key
