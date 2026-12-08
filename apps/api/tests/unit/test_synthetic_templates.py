"""The synthetic template generators are reproducible and each template has its feature."""

import importlib.util
import io
import zipfile
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"

CORE = [
    "base",
    "new-field",
    "reordered",
    "example-values",
    "instructions",
    "split-runs",
    "unsupported",
]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, FIXTURES / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def make_templates():
    return _load("make_templates")


@pytest.fixture(scope="module")
def make_unsafe():
    return _load("make_unsafe")


def _part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name).decode("utf-8")


@pytest.mark.parametrize("name", CORE)
def test_templates_are_reproducible(make_templates, name):
    assert make_templates.build(name) == make_templates.build(name)


def test_committed_files_match_the_generator(make_templates):
    for name in CORE:
        committed = FIXTURES / "templates" / f"{name}.docx"
        assert committed.read_bytes() == make_templates.build(name), name


def test_base_has_header_name_and_page_field(make_templates):
    data = make_templates.build("base")
    assert "[Candidate Name]" in _part(data, "word/header1.xml")
    assert "PAGE" in _part(data, "word/footer1.xml")


def test_base_has_masks_and_label_tab_lines(make_templates):
    xml = _part(make_templates.build("base"), "word/document.xml")
    assert "XXXX-XX" in xml and "Residence:" in xml and "<w:tab/>" in xml


def test_new_field_adds_nationality(make_templates):
    assert "Nationality:" in _part(make_templates.build("new-field"), "word/document.xml")
    assert "Nationality:" not in _part(make_templates.build("base"), "word/document.xml")


def test_reordered_puts_career_before_personal_details(make_templates):
    xml = _part(make_templates.build("reordered"), "word/document.xml")
    assert xml.index("Career") < xml.index("Residence:")


def test_example_values_replace_placeholders(make_templates):
    xml = _part(make_templates.build("example-values"), "word/document.xml")
    assert "Jane Example" in xml and "[Candidate Name]" not in xml


def test_instructions_have_grey_italic_hints(make_templates):
    xml = _part(make_templates.build("instructions"), "word/document.xml")
    assert "In chronological order" in xml and 'w:val="808080"' in xml


def test_split_runs_break_a_placeholder_across_runs(make_templates):
    xml = _part(make_templates.build("split-runs"), "word/document.xml")
    assert "[Client Name]" not in xml and "w:proofErr" in xml


def test_unsupported_has_text_box_and_content_control(make_templates):
    xml = _part(make_templates.build("unsupported"), "word/document.xml")
    assert "w:txbxContent" in xml and "<w:sdt>" in xml


@pytest.mark.parametrize(
    ("name", "check"),
    [
        ("macro.docm", lambda z: "word/vbaProject.bin" in z.namelist()),
        ("xxe.docx", lambda z: b"<!DOCTYPE" in z.read("word/document.xml")),
        (
            "zipbomb.docx",
            lambda z: max(i.file_size / max(i.compress_size, 1) for i in z.infolist()) > 100,
        ),
        (
            "external-rel.docx",
            lambda z: b'TargetMode="External"' in z.read("word/_rels/document.xml.rels"),
        ),
    ],
)
def test_unsafe_files_have_their_trap(make_unsafe, name, check):
    data = make_unsafe.build(name)
    assert make_unsafe.build(name) == data
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert check(z)
    assert (FIXTURES / "unsafe" / name).read_bytes() == data
