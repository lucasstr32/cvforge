"""Fixtures for the browser test. It needs the whole local stack to be running already.

The stack: the compose database at the latest migration, the api and the web app in dev sign-in
mode, and the worker in replay mode. All of them use the same `_test` database and the same
blob folder. The test reads where they are from the environment and skips when it is not set:

    E2E_WEB_URL                the web app, such as http://localhost:3000
    E2E_BLOB_DIR               the blob folder the api and the worker share
    E2E_ARTIFACTS_DIR          optional: where a failing test saves its pages
    TEST_DATABASE_MIGRATIONS_URL (with DB_MIGRATIONS_PASSWORD)  the schema owner, `_test` only

The seed writes to the database, so the same `_test` guard as the integration tests applies.
"""

import io
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from browser_log import save_pages
from sqlalchemy import Engine, text

from reports_app.config import DbSettings, check_url
from reports_app.domain.entities import TemplateVersion
from reports_app.persistence.engine import make_engine
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.storage.local_blob_store import LocalBlobStore
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import analyze_template

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "fixtures" / "synthetic"
TABLES = "audit_events, jobs, reports, cv_documents, candidates, positions, template_versions"
URL_ENV = "TEST_DATABASE_MIGRATIONS_URL"

# The fidelity checks are shared with the tests in tests/fidelity.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fidelity"))


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} is not set: start the local stack first")
    return value


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    """A failing test saves its error, and a screenshot and the HTML of its open pages, before
    they close."""
    report = yield
    folder = os.environ.get("E2E_ARTIFACTS_DIR")
    if folder and report.failed and call.when == "call":
        save_pages(Path(folder), item.name)
        with (Path(folder) / "failures.txt").open("a", encoding="utf-8") as failures:
            failures.write(f"== {item.name}\n{report.longreprtext}\n{report.capstdout}\n")
    return report


@pytest.fixture(scope="session")
def web_url() -> str:
    return _required("E2E_WEB_URL").rstrip("/")


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = _required(URL_ENV)
    if not urlsplit(url).path.lstrip("/").endswith("_test"):
        pytest.fail(f"{URL_ENV} must name a database ending in _test", pytrace=False)
    check_url(url, url_env=URL_ENV, password_env="DB_MIGRATIONS_PASSWORD")
    engine = make_engine(
        DbSettings(url=url, auth="password", password_env="DB_MIGRATIONS_PASSWORD")
    )
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def template_bytes() -> bytes:
    return (FIXTURES / "templates" / "base.docx").read_bytes()


@pytest.fixture(scope="session")
def template_in_use(engine: Engine, template_bytes: bytes) -> Iterator[TemplateVersion]:
    """The synthetic base template as the confirmed version in use, on empty tables. Its map
    comes from the recorded analysis, so the worker's replayed extraction answers fit it."""
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    analysis = analyze_template(template_bytes, ReplayLlmClient(FIXTURES / "cassettes"))
    version = TemplateVersion(
        uploaded_by="e2e",
        blob_key="",
        sha256="e2e",
        status="confirmed",
        number=1,
        template_map=analysis.template_map.model_dump(),
        extraction_schema=analysis.extraction_schema,
        is_active=True,
    )
    version.blob_key = f"templates/{version.id}.docx"
    LocalBlobStore(Path(_required("E2E_BLOB_DIR"))).put(
        version.blob_key, io.BytesIO(template_bytes), "application/octet-stream"
    )
    with SqlUnitOfWork(engine) as uow:
        uow.template_versions.add(version)
        uow.commit()
    yield version
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} CASCADE"))
