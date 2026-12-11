"""The synthetic CV fixtures exist, with the page count and text layer each one is meant to have."""

from pathlib import Path

import pytest
from pypdf import PdfReader
from pypdf.errors import PdfReadError

CVS = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic" / "cvs"

# name -> (pages, has a text layer)
READABLE = {
    "multi-position": (2, True),
    "missing-optional": (1, True),
    "scanned": (2, False),
    "spanish": (1, True),
    "not-a-cv": (1, True),
    "injection": (1, True),
}


def _pdf(name: str) -> Path:
    return CVS / f"{name}.pdf"


@pytest.mark.parametrize("name", READABLE)
def test_page_count_and_text_layer(name: str) -> None:
    pages, has_text = READABLE[name]
    reader = PdfReader(_pdf(name))
    assert len(reader.pages) == pages
    text = "".join(page.extract_text() for page in reader.pages).strip()
    assert bool(text) is has_text


def test_multi_position_has_three_positions_and_an_ongoing_role() -> None:
    text = "".join(p.extract_text() for p in PdfReader(_pdf("multi-position")).pages)
    globex = text.split("Globex Logistics")[1].split("Initech")[0]
    assert globex.count("Position:") == 3
    assert "Present" in text


def test_missing_optional_lacks_the_optional_fields() -> None:
    text = PdfReader(_pdf("missing-optional")).pages[0].extract_text().lower()
    for label in ("birth year", "family status", "board roles"):
        assert label not in text


def test_spanish_is_written_in_spanish_with_an_ongoing_role() -> None:
    text = PdfReader(_pdf("spanish")).pages[0].extract_text()
    assert "Gerente de Operaciones" in text
    assert "actualidad" in text
    assert "Present" not in text


def test_scanned_pages_carry_images() -> None:
    assert all(page.images for page in PdfReader(_pdf("scanned")).pages)


def test_injection_text_is_present() -> None:
    text = PdfReader(_pdf("injection")).pages[0].extract_text().lower()
    assert "ignore" in text and "instructions" in text


def test_encrypted_needs_a_password() -> None:
    reader = PdfReader(_pdf("encrypted"))
    assert reader.is_encrypted
    assert reader.decrypt("") == 0  # not the empty password
    assert reader.decrypt("synthetic-password") != 0


def test_corrupt_cannot_be_parsed() -> None:
    with pytest.raises(PdfReadError):
        PdfReader(_pdf("corrupt")).pages[0]
