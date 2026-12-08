"""The PDF child process. Run only through `pdf_reader`: `python -I -m ...._pdf_child`.

It imports pypdfium2 first, then locks itself down, then parses. Forms and JavaScript are never
initialised. Errors are reported as a code on stdout, never as a message or a traceback.
"""

import base64
import io
import json
import os
import resource
import sys
from typing import Any

import pypdfium2  # imported before lock_down, which blocks the loading work it needs
import pypdfium2.raw

MAX_PAGES = 7
MAX_IMAGES = 5
MIN_TEXT_CHARS = 30  # a page with fewer non-blank characters is treated as an image
IMAGE_SCALE = 1.5

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_BLOCKED_PREFIXES = ("socket.", "subprocess.", "os.exec", "os.spawn", "os.posix_spawn", "os.fork")


def lock_down() -> None:
    # Kernel limits: memory, CPU time, and no file writes at all (pipes still work).
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

    def audit(event: str, args: tuple[object, ...]) -> None:
        blocked = event.startswith(_BLOCKED_PREFIXES) or event == "os.system"
        if event == "open":
            mode, flags = args[1], args[2]
            writes_by_mode = isinstance(mode, str) and any(c in mode for c in "wax+")
            writes_by_flags = isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
            blocked = writes_by_mode or writes_by_flags
        if blocked:
            raise PermissionError(f"blocked: {event}")

    sys.addaudithook(audit)


def read_pages(data: bytes) -> dict[str, Any]:
    try:
        document = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        encrypted = error.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD
        return {"error": "PDF_ENCRYPTED" if encrypted else "PDF_UNREADABLE"}
    if len(document) > MAX_PAGES:
        return {"error": "TOO_MANY_PAGES"}
    pages: list[dict[str, str]] = []
    images = 0
    truncated = False
    for page in document:
        text = page.get_textpage().get_text_bounded()
        if len("".join(text.split())) >= MIN_TEXT_CHARS:
            pages.append({"text": text})
        elif images < MAX_IMAGES:
            images += 1
            buffer = io.BytesIO()
            page.render(scale=IMAGE_SCALE).to_pil().save(buffer, format="PNG")
            pages.append({"png": base64.b64encode(buffer.getvalue()).decode("ascii")})
        else:
            truncated = True
    return {"pages": pages, "truncated": truncated}


def main() -> None:
    data = sys.stdin.buffer.read()
    lock_down()
    try:
        answer = read_pages(data)
    except Exception:
        answer = {"error": "PDF_UNREADABLE"}
    sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
