"""The SQL unit of work: one session and one transaction per use case.

    with SqlUnitOfWork(engine) as uow:
        uow.positions.add(position)
        uow.commit()

Leaving the block without `commit()`, or with an exception, rolls everything back.
"""

from types import TracebackType
from typing import Self

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from reports_app.persistence import repositories as repos


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def __enter__(self) -> Self:
        # expire_on_commit=False: entities were already copied out, and nothing reloads on commit.
        self._session = Session(self._engine, expire_on_commit=False)
        self.template_versions = repos.SqlTemplateVersionRepository(self._session)
        self.positions = repos.SqlPositionRepository(self._session)
        self.candidates = repos.SqlCandidateRepository(self._session)
        self.cv_documents = repos.SqlCvDocumentRepository(self._session)
        self.reports = repos.SqlReportRepository(self._session)
        self.jobs = repos.SqlJobRepository(self._session)
        self.audit = repos.SqlAuditRepository(self._session)
        self.users = repos.SqlUserRepository(self._session)
        self.account_tokens = repos.SqlAccountTokenRepository(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._session.rollback()  # does nothing after a commit
        self._session.close()

    def commit(self) -> None:
        self._session.commit()
