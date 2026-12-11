"""The prepare-reports flow in a browser: sign in, create a position, upload three CVs, wait
until every report is ready, download each one and the zip, and check each report's fidelity.

It needs the running stack described in conftest.py, so it runs only with `-m e2e`. The CVs are
synthetic and the worker replays recorded model answers, so no model is called.
"""

import io
import re
import zipfile
from pathlib import Path

import checks
import pytest
from browser_log import watch
from docx import Document
from playwright.sync_api import Page, expect, sync_playwright

from reports_app.domain.entities import TemplateVersion

pytestmark = pytest.mark.e2e

CVS = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic" / "cvs"
CV_NAMES = ["multi-position", "missing-optional", "scanned"]
READY_TIMEOUT_MS = 120_000  # the worker handles the three reports one after the other


@pytest.fixture
def page() -> Page:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = watch(browser.new_context(accept_downloads=True))
        yield context.new_page()
        browser.close()


def _docx_text(data: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


def test_three_cvs_become_three_downloadable_reports(
    page: Page, web_url: str, template_in_use: TemplateVersion, template_bytes: bytes
) -> None:
    page.goto(f"{web_url}/signin")
    page.get_by_role("button", name="Sign in as Consultant").click()
    page.wait_for_url(re.compile(r"/positions$"))

    page.get_by_label("Job title").fill("Senior Data Engineer")
    page.get_by_label("Hiring company").fill("Northwind Inc")
    page.get_by_role("button", name="Create position").click()
    page.wait_for_url(re.compile(r"/positions/[0-9a-f-]{36}$"))

    page.locator('input[type="file"]').set_input_files([str(CVS / f"{n}.pdf") for n in CV_NAMES])

    ready = page.get_by_role("table").get_by_text("Ready", exact=True)
    expect(ready).to_have_count(3, timeout=READY_TIMEOUT_MS)

    links = page.get_by_role("link", name=re.compile(r"^Download report for "))
    assert links.count() == 3
    reports: list[bytes] = []
    for index in range(3):
        with page.expect_download() as download:
            links.nth(index).click()
        saved = download.value
        assert re.fullmatch(
            r"Candidate Report - .+ - Senior Data Engineer\.docx", saved.suggested_filename
        )
        reports.append(Path(saved.path()).read_bytes())

    for report in reports:
        checks.check_other_parts(template_bytes, report)
        checks.check_sections(template_bytes, report)
        checks.check_run_formatting(template_bytes, report)
        text = _docx_text(report)
        assert "Northwind Inc" in text and "Senior Data Engineer" in text

    with page.expect_download() as download:
        page.get_by_role("link", name="Download all").click()
    with zipfile.ZipFile(download.value.path()) as archive:
        assert sorted(archive.read(n) for n in archive.namelist()) == sorted(reports)
