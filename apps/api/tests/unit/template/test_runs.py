from pathlib import Path

from lxml import etree

from reports_core.docx_safety import open_safe
from reports_core.template.runs import W, normalize_runs

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"


def _doc(body: str) -> etree._Element:
    return etree.fromstring(f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')


def _runs(root: etree._Element) -> list[etree._Element]:
    return list(root.iter(f"{{{W}}}r"))


def _text(root: etree._Element) -> str:
    out = []
    for el in root.iter(f"{{{W}}}t", f"{{{W}}}tab"):
        out.append("\t" if el.tag.endswith("}tab") else el.text or "")
    return "".join(out)


def test_runs_with_identical_formatting_merge():
    root = _doc("<w:p><w:r><w:t>[Cli</w:t></w:r><w:r><w:t>ent]</w:t></w:r></w:p>")
    normalize_runs(root)
    assert len(_runs(root)) == 1
    assert _text(root) == "[Client]"


def test_runs_with_different_formatting_do_not_merge():
    root = _doc("<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>a</w:t></w:r><w:r><w:t>b</w:t></w:r></w:p>")
    normalize_runs(root)
    assert len(_runs(root)) == 2


def test_rsid_attributes_are_ignored():
    root = _doc(
        '<w:p><w:r w:rsidR="00AA0001"><w:t>a</w:t></w:r>'
        '<w:r w:rsidR="00BB0002"><w:t>b</w:t></w:r></w:p>'
    )
    normalize_runs(root)
    assert len(_runs(root)) == 1


def test_proof_errors_are_dropped_and_do_not_block_merging():
    root = _doc(
        '<w:p><w:r><w:t>a</w:t></w:r><w:proofErr w:type="spellStart"/>'
        '<w:r><w:t>b</w:t></w:r><w:proofErr w:type="spellEnd"/></w:p>'
    )
    normalize_runs(root)
    assert not list(root.iter(f"{{{W}}}proofErr"))
    assert len(_runs(root)) == 1
    assert _text(root) == "ab"


def test_tabs_merge_and_text_is_unchanged():
    root = _doc(
        "<w:p><w:r><w:t>Label:</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t> x</w:t></w:r></w:p>"
    )
    normalize_runs(root)
    assert len(_runs(root)) == 1
    assert _text(root) == "Label:\t x"


def test_leading_and_trailing_spaces_survive():
    root = _doc("<w:p><w:r><w:t>a </w:t></w:r><w:r><w:t> b</w:t></w:r></w:p>")
    normalize_runs(root)
    (t,) = root.iter(f"{{{W}}}t")
    assert t.text == "a  b"
    assert t.get("{http://www.w3.org/XML/1998/namespace}space") == "preserve"


def test_runs_with_other_content_are_not_merged():
    root = _doc(
        '<w:p><w:r><w:t>a</w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        "<w:r><w:t>b</w:t></w:r></w:p>"
    )
    normalize_runs(root)
    assert len(_runs(root)) == 3


def test_other_elements_break_adjacency():
    root = _doc(
        '<w:p><w:r><w:t>a</w:t></w:r><w:bookmarkStart w:id="0" w:name="x"/>'
        "<w:r><w:t>b</w:t></w:r></w:p>"
    )
    normalize_runs(root)
    assert len(_runs(root)) == 2


def test_runs_in_different_paragraphs_do_not_merge():
    root = _doc("<w:p><w:r><w:t>a</w:t></w:r></w:p><w:p><w:r><w:t>b</w:t></w:r></w:p>")
    normalize_runs(root)
    assert len(_runs(root)) == 2


def test_split_runs_template_gets_its_placeholder_back():
    package = open_safe((FIXTURES / "templates" / "split-runs.docx").read_bytes())
    root = package.xml("word/document.xml")
    before = _text(root)
    assert not any("[Client Name]" in _text(run) for run in _runs(root))
    normalize_runs(root)
    assert any("[Client Name]" in _text(run) for run in _runs(root))
    assert _text(root) == before
