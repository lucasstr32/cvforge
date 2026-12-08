"""The fidelity checks, shared by the synthetic test and the reference test on real templates.

Each one compares a report with its template and fails with a message that names only block ids
and XPaths, never document text. See docs/testing.md, "Docx fidelity check".
"""

from lxml import etree

from reports_core.docx_safety import DocxPackage, open_safe
from reports_core.template.outline import normalised_parts, outline_of
from reports_core.template.runs import W
from reports_core.template.template_map import TemplateMap

P, RPR, SECT = f"{{{W}}}p", f"{{{W}}}rPr", f"{{{W}}}sectPr"


def _c14n(el: etree._Element) -> bytes:
    return etree.tostring(el, method="c14n")


def _paragraphs(doc: DocxPackage) -> list[etree._Element]:
    """Every paragraph of the content parts, after run normalisation, in document order."""
    return [p for root in normalised_parts(doc).values() for p in root.iter(P)]


def check_other_parts(template: bytes, report: bytes) -> None:
    """Every part that is not content is byte-identical, with the same entries in the same order."""
    before, after = open_safe(template), open_safe(report)
    content = set(before.content_parts())
    assert list(after.parts) == list(before.parts)
    for name, data in before.parts.items():
        if name not in content:
            assert after.parts[name] == data, name


def check_static(template: bytes, tmap: TemplateMap, report: bytes) -> None:
    """Every `static` and `consultant_prompt` paragraph is in the report, unchanged and in order.
    A template whose groups are all filled is needed: a removed section drops its heading."""
    outline = outline_of(normalised_parts(open_safe(template)))
    fixed = [
        (e.id, _c14n(outline.elements[e.id]))
        for e in tmap.blocks
        if e.role in ("static", "consultant_prompt")
    ]
    produced = iter(_c14n(p) for p in _paragraphs(open_safe(report)))
    for block_id, expected in fixed:
        assert any(expected == got for got in produced), (
            f"{block_id} changed: {outline.blocks[int(block_id[1:])].path}"
        )


def check_sections(template: bytes, report: bytes) -> None:
    def sect(data: bytes) -> list[bytes]:
        return [_c14n(e) for e in open_safe(data).xml("word/document.xml").iter(SECT)]

    assert sect(report) == sect(template)


def check_run_formatting(template: bytes, report: bytes) -> None:
    """Every `rPr` in the report already existed in the template."""
    known = {_c14n(r) for p in _paragraphs(open_safe(template)) for r in p.iter(RPR)}
    used = {_c14n(r) for p in _paragraphs(open_safe(report)) for r in p.iter(RPR)}
    assert used <= known


def check_all(template: bytes, tmap: TemplateMap, report: bytes) -> None:
    check_other_parts(template, report)
    check_static(template, tmap, report)
    check_sections(template, report)
    check_run_formatting(template, report)
