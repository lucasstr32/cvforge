"""What went wrong in the browser, printed as it happens: console errors, uncaught page errors,
and requests that failed or got an error status. pytest shows the printed lines under a failing
test, so a timeout comes with the reason the page did not get there. When a test fails, the
conftest also saves its open pages (see `save_pages`).

Only the path of a URL is printed, never its query or a body.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, ConsoleMessage, Page, Request, Response


def _path(url: str) -> str:
    return urlsplit(url).path


def _on_console(message: ConsoleMessage) -> None:
    if message.type == "error":
        print(f"[browser console] {message.text}")


def _on_response(response: Response) -> None:
    if response.status >= 400:
        print(f"[browser http] {response.request.method} {_path(response.url)} {response.status}")


def _on_failed(request: Request) -> None:
    print(f"[browser http] {request.method} {_path(request.url)} failed: {request.failure}")


_watched: list[BrowserContext] = []


def save_pages(folder: Path, test_name: str) -> None:
    """A screenshot and the HTML of every open page, so a failure can be looked at afterwards.
    The data in the tests is synthetic. A page that cannot be saved is skipped."""
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", test_name)
    pages = [page for context in _watched for page in _open_pages(context)]
    for index, page in enumerate(pages):
        stem = folder / f"{safe}-{index}"
        try:
            page.screenshot(path=f"{stem}.png", full_page=True)
            Path(f"{stem}.html").write_text(page.content(), encoding="utf-8")
        except Exception as error:  # a closed page or browser: nothing to save
            print(f"[browser log] could not save {stem.name}: {type(error).__name__}")


def _open_pages(context: BrowserContext) -> list[Page]:
    try:
        return [page for page in context.pages if not page.is_closed()]
    except Exception:  # the browser is already closed
        return []


def watch(context: BrowserContext) -> BrowserContext:
    """Prints the problems of every page of `context`, the ones opened later included, and
    keeps the context so `save_pages` can find its pages."""
    _watched.append(context)
    context.on("console", _on_console)
    context.on("weberror", lambda error: print(f"[browser page error] {error.error}"))
    context.on("response", _on_response)
    context.on("requestfailed", _on_failed)
    return context
