import io
import zipfile
from pathlib import Path

import pytest

from reports_core import docx_safety
from reports_core.docx_safety import UnsafeDocxError, open_safe

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"


def _zip(entries: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize(
    ("file", "code"),
    [
        ("macro.docm", "macro"),
        ("xxe.docx", "doctype"),
        ("zipbomb.docx", "zip_bomb"),
        ("external-rel.docx", "external_relationship"),
    ],
)
def test_unsafe_files_are_rejected_with_their_code(file, code):
    data = (FIXTURES / "unsafe" / file).read_bytes()
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(data)
    assert err.value.code == code


def test_not_a_zip_is_rejected():
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(b"this is not a zip")
    assert err.value.code == "bad_zip"


def test_too_many_entries_is_rejected(monkeypatch):
    monkeypatch.setattr(docx_safety, "MAX_ENTRIES", 2)
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"a.xml": b"<a/>", "b.xml": b"<b/>", "c.xml": b"<c/>"}))
    assert err.value.code == "too_many_entries"


def test_too_much_uncompressed_data_is_rejected(monkeypatch):
    monkeypatch.setattr(docx_safety, "MAX_TOTAL_BYTES", 10)
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"a.bin": b"0123456789ABCDEF"}))
    assert err.value.code == "too_large"


def test_malformed_xml_is_rejected():
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/document.xml": b"<w:document"}))
    assert err.value.code == "bad_xml"


def test_hyperlink_relationships_are_allowed():
    rels = (
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" TargetMode="External" Target="https://example.test" '
        b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"/>'
        b"</Relationships>"
    )
    package = open_safe(_zip({"word/document.xml": b"<d/>", "word/_rels/document.xml.rels": rels}))
    assert "word/_rels/document.xml.rels" in package.parts


def _rels(rel_type: str, external: bool = False) -> bytes:
    mode = ' TargetMode="External"' if external else ""
    return (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel_type}" Target="x.bin"{mode}/>'
        "</Relationships>"
    ).encode()


OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
MS_REL = "http://schemas.microsoft.com/office/2006/relationships/"


def test_part_names_are_matched_without_case():
    # Part names in a package are case-insensitive, so `.RELS` is a relationships part too.
    rels = _rels(OFFICE_REL + "image", external=True)
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/document.xml": b"<d/>", "word/_rels/settings.xml.RELS": rels}))
    assert err.value.code == "external_relationship"


@pytest.mark.parametrize(
    "rel_type",
    [
        OFFICE_REL + "oleObject",
        OFFICE_REL + "aFChunk",
        OFFICE_REL + "subDocument",
        OFFICE_REL + "attachedTemplate",
        OFFICE_REL + "control",
        MS_REL + "vbaProject",
        MS_REL + "activeXControlBinary",
    ],
    ids=lambda t: t.rsplit("/", 1)[-1],
)
def test_blocked_relationship_types_are_rejected_even_when_internal(rel_type):
    rels = _rels(rel_type)
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/document.xml": b"<d/>", "word/_rels/document.xml.rels": rels}))
    assert err.value.code == "blocked_relationship"


def test_activex_parts_are_rejected():
    entries = {"word/document.xml": b"<d/>", "word/activeX/activeX1.xml": b"<a/>"}
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip(entries))
    assert err.value.code == "macro"


def test_a_macro_content_type_in_any_case_is_rejected():
    types = b'<Types><Override PartName="/word/document.xml" ContentType="MACROENABLED"/></Types>'
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/document.xml": b"<d/>", "[Content_Types].xml": types}))
    assert err.value.code == "macro"


@pytest.mark.parametrize(
    "name", ["../evil.xml", "word/../../evil.xml", "/evil.xml", "word\\evil.xml"]
)
def test_unsafe_entry_names_are_rejected(name):
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/document.xml": b"<d/>", name: b"<e/>"}))
    assert err.value.code == "bad_part_name"


@pytest.mark.parametrize("name", ["base", "new-field", "unsupported"])
def test_synthetic_templates_are_accepted(name):
    package = open_safe((FIXTURES / "templates" / f"{name}.docx").read_bytes())
    assert "word/document.xml" in package.parts


def test_content_parts_are_document_then_headers_then_footers():
    package = open_safe((FIXTURES / "templates" / "base.docx").read_bytes())
    assert package.content_parts() == [
        "word/document.xml",
        "word/header1.xml",
        "word/footer1.xml",
    ]


def test_xml_parses_a_part():
    package = open_safe((FIXTURES / "templates" / "base.docx").read_bytes())
    root = package.xml("word/document.xml")
    assert root.tag.endswith("}document")


# --- entries that break while being read, and a package with no main document --------------

_DOC = b"<document>" + b"text " * 200 + b"</document>"


def _patched(data: bytes, offset: int, value: int) -> bytes:
    out = bytearray(data)
    out[offset] = value
    return bytes(out)


def _data_offset(data: bytes) -> int:
    """Where the first entry's compressed bytes start, after its local file header."""
    name_len = int.from_bytes(data[26:28], "little")
    extra_len = int.from_bytes(data[28:30], "little")
    return 30 + name_len + extra_len


def _corrupt_deflate() -> bytes:
    data = _zip({"word/document.xml": _DOC})
    start = _data_offset(data)
    return data[:start] + b"\xff" * 8 + data[start + 8 :]  # not a valid deflate stream


def _crc_mismatch() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("word/document.xml", _DOC)
    data = out.getvalue()
    return _patched(data, _data_offset(data) + 20, ord("X"))  # same size, wrong checksum


def _central(data: bytes) -> int:
    return data.index(b"PK\x01\x02")


def _encrypted() -> bytes:
    data = _zip({"word/document.xml": _DOC})
    flags = _central(data) + 8
    return _patched(data, flags, data[flags] | 0x01)


def _unknown_method() -> bytes:
    data = _zip({"word/document.xml": _DOC})
    return _patched(data, _central(data) + 10, 99)  # 99 is AES, which zipfile cannot read


@pytest.mark.parametrize(
    "make", [_corrupt_deflate, _crc_mismatch, _encrypted, _unknown_method], ids=lambda f: f.__name__
)
def test_an_entry_that_cannot_be_read_is_a_bad_zip(make):
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(make())
    assert err.value.code == "bad_zip"


def test_a_package_without_the_main_document_is_rejected():
    with pytest.raises(UnsafeDocxError) as err:
        open_safe(_zip({"word/styles.xml": b"<styles/>"}))
    assert err.value.code == "no_document"
