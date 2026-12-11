"""Accessibility and layout in a browser: every page, as the roles that can see it, in both
themes at a phone width and a desktop width.

For each page it runs axe-core and fails on any serious or critical problem, and fails if the page
scrolls sideways. One position has a 150-character title and company, so long text is checked too.

It needs the running stack described in conftest.py, so it runs only with `-m e2e`. The data is
synthetic and the worker replays recorded model answers, so no model is called.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import pytest
from browser_log import watch
from playwright.sync_api import Browser, BrowserContext, Page, expect, sync_playwright

from reports_app.domain.entities import TemplateVersion

pytestmark = pytest.mark.e2e

Theme = Literal["light", "dark"]

ROOT = Path(__file__).resolve().parents[4]
CV = ROOT / "fixtures" / "synthetic" / "cvs" / "multi-position.pdf"
TEMPLATE = ROOT / "fixtures" / "synthetic" / "templates" / "base.docx"
AXE_FILES = [
    ROOT / "node_modules" / "axe-core" / "axe.min.js",
    ROOT / "apps" / "web" / "node_modules" / "axe-core" / "axe.min.js",
]
# WCAG 2.2 level AA, including the minimum size of a target.
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
BLOCKING = {"serious", "critical"}
LONG_TEXT = "W" * 150  # one long word: the hardest case for a layout
WAIT_MS = 120_000  # the worker analyses a template or reads a CV


@dataclass
class Seeded:
    position_path: str
    review_path: str


def _sign_in(page: Page, web_url: str, role: str) -> None:
    page.goto(f"{web_url}/signin")
    page.get_by_role("button", name=f"Sign in as {role}").click()
    page.wait_for_url(re.compile(r"/positions$"))


@pytest.fixture(scope="module")
def axe_source() -> str:
    for path in AXE_FILES:
        if path.exists():
            return path.read_text(encoding="utf-8")
    pytest.fail("axe-core is not installed: run `npm install` at the repo root", pytrace=False)


@pytest.fixture(scope="module")
def seeded(web_url: str, template_in_use: TemplateVersion) -> Seeded:
    """A position with long names and one ready report, and a template waiting for review."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = watch(browser.new_context()).new_page()
        _sign_in(page, web_url, "Manager")

        page.get_by_label("Job title").fill(LONG_TEXT)
        page.get_by_label("Hiring company").fill(LONG_TEXT)
        page.get_by_role("button", name="Create position").click()
        page.wait_for_url(re.compile(r"/positions/[0-9a-f-]{36}$"))
        position_path = urlsplit(page.url).path
        page.locator('input[type="file"]').set_input_files(str(CV))
        ready = page.get_by_role("table").get_by_text("Ready", exact=True)
        expect(ready).to_have_count(1, timeout=WAIT_MS)

        page.goto(f"{web_url}/templates")
        page.get_by_label("Template file").set_input_files(str(TEMPLATE))
        page.get_by_role("button", name="Upload and analyze").click()
        page.wait_for_url(re.compile(r"/templates/[0-9a-f-]{36}$"))
        expect(page.get_by_role("button", name="Use this template")).to_be_visible(timeout=WAIT_MS)
        review_path = urlsplit(page.url).path
        browser.close()
    return Seeded(position_path=position_path, review_path=review_path)


def _ours(violation: dict[str, Any]) -> list[dict[str, Any]]:
    """The elements of a violation that the app answers for. The colours inside the drawn Word
    document are the template's own, and the preview must show them as they are. The drawing is
    the only shadow root, and axe gives an element in one a nested target. Only contrast is
    left out: the other rules hold in the document too."""
    nodes: list[dict[str, Any]] = violation["nodes"]
    if violation["id"] != "color-contrast":
        return nodes
    return [node for node in nodes if not isinstance(node["target"][0], list)]


def _check(page: Page, where: str, axe_source: str, problems: list[str]) -> None:
    """Add what is wrong with the page as it is now to `problems`."""
    page.wait_for_load_state("networkidle")
    if page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"):
        problems.append(f"{where}: the page scrolls sideways")
    page.add_script_tag(content=axe_source)
    options = {"runOnly": {"type": "tag", "values": AXE_TAGS}}
    results = page.evaluate("options => axe.run(document, options)", options)
    for violation in results["violations"]:
        nodes = _ours(violation)
        if violation["impact"] in BLOCKING and nodes:
            targets = ", ".join(str(node["target"]) for node in nodes[:3])
            problems.append(
                f"{where}: {violation['id']} ({violation['impact']}) on "
                f"{len(nodes)} element(s), such as {targets}"
            )


def _visit(page: Page, web_url: str, path: str, where: str, axe: str, problems: list[str]) -> None:
    page.goto(f"{web_url}{path}")
    expect(page.locator("main").first).to_be_visible()
    _check(page, f"{where} {path}", axe, problems)


@pytest.fixture
def chromium() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def _context(browser: Browser, width: int, theme: Theme) -> BrowserContext:
    # bypass_csp lets axe be injected; the security headers are checked elsewhere.
    context = browser.new_context(
        viewport={"width": width, "height": 800}, color_scheme=theme, bypass_csp=True
    )
    context.add_init_script(f"try {{ localStorage.setItem('theme', '{theme}'); }} catch (e) {{}}")
    return watch(context)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [360, 1280])
def test_no_page_has_a_serious_accessibility_problem(
    chromium: Browser, web_url: str, seeded: Seeded, axe_source: str, width: int, theme: Theme
) -> None:
    where = f"[{theme}, {width}px]"
    problems: list[str] = []

    # Signed out: the public pages.
    page = _context(chromium, width, theme).new_page()
    for path in ["/signin", "/setup", "/forgot-password", "/set-password"]:
        _visit(page, web_url, path, where, axe_source, problems)

    # A Manager sees everything, including a dialog and the 404 page.
    page = _context(chromium, width, theme).new_page()
    _sign_in(page, web_url, "Manager")
    for path in ["/positions", "/templates", seeded.review_path, "/accounts", "/no-such-page"]:
        _visit(page, web_url, path, where, axe_source, problems)
    _visit(page, web_url, seeded.position_path, f"{where} Manager", axe_source, problems)
    page.get_by_role("button", name="Delete position").click()
    expect(page.get_by_role("alertdialog")).to_be_visible()
    _check(
        page, f"{where} {seeded.position_path} with the delete dialog open", axe_source, problems
    )
    page.keyboard.press("Escape")
    expect(page.get_by_role("alertdialog")).to_have_count(0)

    # A Consultant sees positions only.
    page = _context(chromium, width, theme).new_page()
    _sign_in(page, web_url, "Consultant")
    for path in ["/positions", seeded.position_path]:
        _visit(page, web_url, path, f"{where} Consultant", axe_source, problems)

    assert not problems, "\n" + "\n".join(problems)
