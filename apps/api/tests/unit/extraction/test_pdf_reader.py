"""read_pdf runs the parser in a locked-down child process and maps every failure to a code."""

import io
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter

from reports_core.extraction import pdf_reader
from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.pdf_reader import read_pdf

CVS = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic" / "cvs"
PNG_MAGIC = b"\x89PNG"


def _cv(name: str) -> bytes:
    return (CVS / f"{name}.pdf").read_bytes()


def _code(data: bytes) -> str:
    with pytest.raises(ExtractionError) as info:
        read_pdf(data)
    return info.value.code


def test_text_cv_gives_one_text_per_page() -> None:
    content = read_pdf(_cv("multi-position"))
    assert len(content.pages) == 2
    assert all(isinstance(page, str) for page in content.pages)
    assert "Alex Sample" in content.pages[0]
    assert content.truncated is False


def test_scanned_cv_gives_png_images() -> None:
    content = read_pdf(_cv("scanned"))
    assert len(content.pages) == 2
    assert all(isinstance(p, bytes) and p.startswith(PNG_MAGIC) for p in content.pages)


def test_encrypted_file() -> None:
    assert _code(_cv("encrypted")) == "PDF_ENCRYPTED"


def test_corrupt_file() -> None:
    assert _code(_cv("corrupt")) == "PDF_UNREADABLE"


def test_not_a_pdf() -> None:
    assert _code(b"hello") == "PDF_UNREADABLE"


def test_file_over_5_mb_is_refused_before_the_child_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_child(*args: object, **kwargs: object) -> None:
        raise AssertionError("the child must not start")

    monkeypatch.setattr(subprocess, "run", no_child)
    assert _code(b"%PDF-" + b"0" * (2 * 1024 * 1024)) == "FILE_TOO_LARGE"


def _blank_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_more_than_7_pages() -> None:
    assert _code(_blank_pdf(8)) == "TOO_MANY_PAGES"


def test_image_pages_are_capped_at_5_and_flagged() -> None:
    content = read_pdf(_blank_pdf(7))
    assert len(content.pages) == 5
    assert content.truncated is True


def test_timeout_is_pdf_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_reader, "_CHILD_COMMAND", _fake_child("import time; time.sleep(60)"))
    monkeypatch.setattr(pdf_reader, "_TIMEOUT_SECONDS", 0.5)
    assert _code(b"x") == "PDF_UNREADABLE"


def test_crash_and_garbage_output_are_pdf_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_reader, "_CHILD_COMMAND", _fake_child("raise SystemExit(7)"))
    assert _code(b"x") == "PDF_UNREADABLE"
    monkeypatch.setattr(pdf_reader, "_CHILD_COMMAND", _fake_child("print('not json')"))
    assert _code(b"x") == "PDF_UNREADABLE"


def test_error_message_holds_the_code_only() -> None:
    with pytest.raises(ExtractionError) as info:
        read_pdf(_cv("corrupt"))
    assert str(info.value) == "PDF_UNREADABLE"


# The lock-down itself: run code in a child that has called lock_down().
def _locked(code: str) -> subprocess.CompletedProcess[str]:
    script = f"from reports_core.extraction._pdf_child import lock_down; lock_down()\n{code}"
    return subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, env={}, timeout=30
    )


@pytest.mark.parametrize(
    "code",
    [
        "import socket; socket.socket()",
        "import subprocess; subprocess.run(['true'])",
        "import os; os.system('true')",
        "open(__import__('os').environ.get('TMPDIR', '/tmp') + '/x', 'w')",
        "import os; os.open('/tmp/x', os.O_WRONLY | os.O_CREAT)",
    ],
)
def test_lock_down_blocks_network_processes_and_writes(code: str) -> None:
    result = _locked(code)
    assert result.returncode != 0
    assert "blocked" in result.stderr


def test_lock_down_still_allows_reading_and_stdout() -> None:
    result = _locked("open('/etc/hostname', 'rb').close(); print('fine')")
    assert result.returncode == 0
    assert "fine" in result.stdout


def _fake_child(code: str) -> list[str]:
    return [sys.executable, "-I", "-c", code]
