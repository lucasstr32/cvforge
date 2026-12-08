from lxml import etree

from reports_core.docx_safety import DocxPackage
from reports_core.template.outline import (
    build_outline,
    normalised_parts,
    outline_of,
    paragraph_runs,
)
from reports_core.template.runs import W

NS = f'xmlns:w="{W}"'
RELS = (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="h" Type="x/header" Target="header1.xml"/></Relationships>'
)


def _package() -> DocxPackage:
    body = (
        "<w:p><w:r><w:t>Title</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>In a cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        # Two runs that look the same: normalisation merges them.
        "<w:p><w:r><w:t>Na</w:t></w:r><w:r><w:t>me</w:t></w:r></w:p>"
    )
    parts = {
        "word/document.xml": f"<w:document {NS}><w:body>{body}</w:body></w:document>",
        "word/header1.xml": f"<w:hdr {NS}><w:p><w:r><w:t>Header</w:t></w:r></w:p></w:hdr>",
        "word/_rels/document.xml.rels": RELS,
    }
    return DocxPackage({k: v.encode() for k, v in parts.items()})


def test_every_block_id_maps_to_its_paragraph() -> None:
    outline = outline_of(normalised_parts(_package()))
    assert [b.id for b in outline.blocks] == list(outline.elements)
    for block in outline.blocks:
        element = outline.elements[block.id]
        assert element.tag == f"{{{W}}}p"
        assert element.getroottree().getpath(element) == block.path


def test_elements_belong_to_the_normalised_roots() -> None:
    parts = normalised_parts(_package())
    outline = outline_of(parts)
    roots = {id(root) for root in parts.values()}
    for element in outline.elements.values():
        assert id(element.getroottree().getroot()) in roots
    merged = outline.elements["b2"]
    assert len(paragraph_runs(merged)) == 1  # "Na" + "me" became one run


def test_build_outline_gives_the_same_blocks() -> None:
    package = _package()
    assert build_outline(package).blocks == outline_of(normalised_parts(package)).blocks


def test_paragraph_runs_match_the_outline_runs() -> None:
    p = etree.fromstring(
        f"<w:p {NS}><w:r><w:t>a</w:t></w:r><w:r/>"
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:t>b</w:t></w:r></w:p>'
    )
    runs = paragraph_runs(p)
    # The empty bindable run is skipped. The field-code runs are kept and not bindable.
    assert [bindable for _, bindable in runs] == [True, False, False]
