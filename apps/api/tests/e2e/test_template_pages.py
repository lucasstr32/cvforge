"""The template pages in a browser: the document is on the page, a choice shows its effect in it,
a template left during its analysis is found again, and an error never moves a form.

It needs the running stack described in conftest.py, so it runs only with `-m e2e`. The template is
synthetic and the worker replays recorded model answers, so no model is called.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from browser_log import watch
from playwright.sync_api import Locator, Page, expect, sync_playwright

from reports_app.domain.entities import TemplateVersion

pytestmark = pytest.mark.e2e

TEMPLATE = (
    Path(__file__).resolve().parents[4] / "fixtures" / "synthetic" / "templates" / "base.docx"
)
WAIT_MS = 120_000  # the worker analyses the template


@pytest.fixture
def page(web_url: str, template_in_use: TemplateVersion) -> Iterator[Page]:
    """A Manager, signed in, on a desktop screen."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = watch(browser.new_context(viewport={"width": 1280, "height": 800}))
        page = context.new_page()
        page.goto(f"{web_url}/signin")
        page.get_by_role("button", name="Sign in as Manager").click()
        page.wait_for_url(re.compile(r"/positions$"))
        yield page
        browser.close()


def _choice(page: Page, element: str, choice: str) -> Locator:
    group = page.get_by_role("group", name=f"If a CV has no value for {element}", exact=True)
    return group.get_by_role("radio", name=choice, exact=True)


def test_a_choice_shows_its_effect_in_the_document(page: Page, web_url: str) -> None:
    page.goto(f"{web_url}/templates")
    page.get_by_label("Template file").set_input_files(str(TEMPLATE))
    page.get_by_role("button", name="Upload and analyze").click()
    page.wait_for_url(re.compile(r"/templates/[0-9a-f-]{36}$"))
    expect(page.get_by_role("button", name="Use this template")).to_be_visible(timeout=WAIT_MS)

    # Playwright looks inside the shadow root the document is drawn in.
    document = page.get_by_role("region", name="Sample report preview")
    expect(document).to_contain_text("SAMPLE residence")
    expect(document).to_contain_text("SAMPLE publication item")

    # Hidden: the line goes. Left blank: its label stays, without the value.
    _choice(page, "Residence", "Hide").check()
    expect(document).not_to_contain_text("Residence", ignore_case=True)
    _choice(page, "Residence", "Leave blank").check()
    expect(document).to_contain_text("Residence")
    expect(document).not_to_contain_text("SAMPLE residence")

    # Everything else still has its value, and the full sample comes back.
    expect(document).to_contain_text("SAMPLE languages")
    page.get_by_role("button", name="With value", exact=True).click()
    expect(document).to_contain_text("SAMPLE residence")

    # A click in the document selects the element in the list.
    document.get_by_text("SAMPLE languages").first.click()
    expect(page.get_by_role("button", name="Languages", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )


def test_a_template_left_during_its_analysis_is_in_the_list_and_can_be_deleted(
    page: Page, web_url: str
) -> None:
    page.goto(f"{web_url}/templates")
    page.get_by_label("Template file").set_input_files(str(TEMPLATE))
    page.get_by_role("button", name="Upload and analyze").click()
    page.wait_for_url(re.compile(r"/templates/[0-9a-f-]{36}$"))
    review_url = page.url

    page.get_by_role("link", name="Positions", exact=True).click()
    page.wait_for_url(re.compile(r"/positions$"))
    page.get_by_role("link", name="Templates", exact=True).first.click()

    # Other tests leave templates waiting for review, so this one is found by its link.
    link = page.locator(f'a[href="{urlsplit(review_url).path}"]')
    waiting = page.get_by_role("region", name="Not in use yet").get_by_role("listitem")
    unfinished = waiting.filter(has=link)
    expect(unfinished).to_have_count(1)
    expect(unfinished).to_contain_text("Ready to review", timeout=WAIT_MS)  # without a reload
    unfinished.get_by_role("link", name="Review").click()
    page.wait_for_url(review_url)
    expect(page.get_by_role("button", name="Use this template")).to_be_visible()

    page.get_by_role("link", name="Templates", exact=True).first.click()
    unfinished.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Yes, delete").click()
    expect(unfinished).to_have_count(0)
    expect(page.get_by_text("The template was deleted.")).to_be_visible()


def test_an_error_does_not_move_the_form_or_lose_what_was_typed(page: Page) -> None:
    title = page.get_by_label("Job title")
    company = page.get_by_label("Hiring company")
    submit = page.get_by_role("button", name="Create position")
    title.fill("   ")  # passes the browser's check, refused by the API
    company.fill("Northwind Inc")
    before = [control.bounding_box() for control in (title, company, submit)]

    submit.click()
    expect(page.get_by_role("alert").filter(has_text="Enter a job title")).to_be_visible()

    assert [control.bounding_box() for control in (title, company, submit)] == before
    expect(company).to_have_value("Northwind Inc")
