from pathlib import Path

import pytest

from reports_core.docx_safety import DocxPackage, open_safe
from reports_core.template.outline import (
    Outline,
    build_outline,
    estimate_outline_tokens,
    to_prompt_text,
)
from reports_core.template.runs import W

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"
SNAPSHOTS = Path(__file__).parent / "snapshots"


def _outline(body: str, header: str | None = None, footer: str | None = None) -> Outline:
    ns = f'xmlns:w="{W}" xmlns:v="urn:schemas-microsoft-com:vml"'
    parts = {"word/document.xml": f"<w:document {ns}><w:body>{body}</w:body></w:document>"}
    rels = ""
    if header:
        parts["word/header1.xml"] = f"<w:hdr {ns}>{header}</w:hdr>"
        rels += '<Relationship Id="h" Type="x/header" Target="header1.xml"/>'
    if footer:
        parts["word/footer1.xml"] = f"<w:ftr {ns}>{footer}</w:ftr>"
        rels += '<Relationship Id="f" Type="x/footer" Target="footer1.xml"/>'
    parts["word/_rels/document.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels}</Relationships>"
    )
    return build_outline(DocxPackage({k: v.encode() for k, v in parts.items()}))


def _p(text: str, rpr: str = "", ppr: str = "") -> str:
    ppr_xml = f"<w:pPr>{ppr}</w:pPr>" if ppr else ""
    rpr_xml = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
    return f"<w:p>{ppr_xml}<w:r>{rpr_xml}<w:t>{text}</w:t></w:r></w:p>"


def _hints(body: str) -> list[str]:
    return _outline(body).blocks[0].hints


def test_ids_follow_body_then_headers_then_footers():
    outline = _outline(_p("body"), header=_p("head"), footer=_p("foot"))
    assert [(b.id, b.part) for b in outline.blocks] == [
        ("b0", "document"),
        ("b1", "header"),
        ("b2", "footer"),
    ]


def test_table_cell_paragraphs_become_blocks_with_in_table():
    body = "<w:tbl><w:tr><w:tc>" + _p("Cell") + "</w:tc></w:tr></w:tbl>"
    (block,) = _outline(body).blocks
    assert "in_table" in block.hints


def test_split_runs_are_normalised_before_the_outline():
    body = "<w:p><w:r><w:t>[Cli</w:t></w:r><w:r><w:t>ent]</w:t></w:r></w:p>"
    (block,) = _outline(body).blocks
    assert [r.text for r in block.runs] == ["[Client]"]


def test_mask_hint():
    assert "mask" in _hints(_p("XXXX-XX"))
    assert "mask" not in _hints(_p("Plain"))


def test_label_tab_hint():
    body = "<w:p><w:r><w:t>Label:</w:t></w:r><w:r><w:tab/></w:r></w:p>"
    assert "label_tab" in _hints(body)
    assert "label_tab" not in _hints(_p("No tab"))


def test_bracketed_hint():
    assert "bracketed" in _hints(_p("[Client Name]"))


@pytest.mark.parametrize(
    ("colour", "grey"),
    [("808080", True), ("A6A6A6", True), ("000000", False), ("FF0000", False), ("F2F2F2", False)],
)
def test_grey_flag(colour, grey):
    (block,) = _outline(_p("hint", rpr=f'<w:color w:val="{colour}"/>')).blocks
    assert block.runs[0].grey is grey


def test_bold_and_italic_flags():
    (block,) = _outline(_p("x", rpr="<w:b/><w:i/>")).blocks
    assert block.runs[0].bold and block.runs[0].italic


def test_heading_like_from_bottom_border():
    ppr = '<w:pBdr><w:bottom w:val="single" w:sz="6"/></w:pBdr>'
    assert "heading_like" in _hints(_p("Career", ppr=ppr))


def test_heading_like_from_keep_with_next_and_bold_or_size():
    assert "heading_like" in _hints(_p("A", rpr="<w:b/>", ppr="<w:keepNext/>"))
    assert "heading_like" in _hints(_p("A", rpr='<w:sz w:val="28"/>', ppr="<w:keepNext/>"))
    assert "heading_like" not in _hints(_p("A", ppr="<w:keepNext/>"))
    assert "heading_like" not in _hints(_p("A", rpr="<w:b/>"))


def test_a_size_with_a_unit_or_a_bad_value_does_not_break_the_outline():
    # w:sz is half-points, but OOXML also allows a number with a unit, such as "14pt".
    keep = "<w:keepNext/>"
    assert "heading_like" in _hints(_p("A", rpr='<w:sz w:val="14pt"/>', ppr=keep))
    assert "heading_like" not in _hints(_p("A", rpr='<w:sz w:val="10pt"/>', ppr=keep))
    assert "heading_like" not in _hints(_p("A", rpr='<w:sz w:val="5mm"/>', ppr=keep))
    assert "heading_like" not in _hints(_p("A", rpr='<w:sz w:val="big"/>', ppr=keep))


def test_page_break_hint():
    body = '<w:p><w:r><w:br w:type="page"/></w:r><w:r><w:t>x</w:t></w:r></w:p>'
    assert "page_break" in _hints(body)


def test_repeats_points_to_the_nearest_earlier_identical_block():
    outline = _outline(_p("XXXX") + _p("other") + _p("XXXX") + _p("XXXX"))
    assert [b.repeats for b in outline.blocks] == [None, None, "b0", "b2"]


def test_same_text_with_different_formatting_is_not_a_repeat():
    outline = _outline(_p("XXXX") + _p("XXXX", rpr="<w:b/>"))
    assert outline.blocks[1].repeats is None


def test_field_runs_are_not_bindable():
    body = (
        "<w:p><w:r><w:t>Page </w:t></w:r>"
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        "<w:r><w:instrText> PAGE </w:instrText></w:r>"
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        "<w:r><w:t>1</w:t></w:r>"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
    )
    (block,) = _outline(body).blocks
    assert "has_field" in block.hints
    assert [r.bindable for r in block.runs] == [True, False, False, False, False, False]


def test_simple_field_runs_are_not_bindable():
    body = '<w:p><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p>'
    (block,) = _outline(body).blocks
    assert "has_field" in block.hints and not block.runs[0].bindable


def test_text_box_is_skipped_with_a_warning():
    box = (
        "<w:p><w:r><w:pict><v:shape><v:textbox><w:txbxContent>"
        "<w:p><w:r><w:t>Side</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape>"
        "</w:pict></w:r></w:p>"
    )
    outline = _outline(box + _p("kept"))
    assert [r.text for b in outline.blocks for r in b.runs] == ["kept"]
    assert len(outline.warnings) == 1 and "Side" not in outline.warnings[0]


def test_block_content_control_is_skipped_with_a_warning():
    sdt = "<w:sdt><w:sdtContent>" + _p("Pick") + "</w:sdtContent></w:sdt>"
    outline = _outline(sdt + _p("kept"))
    assert [b.runs[0].text for b in outline.blocks] == ["kept"]
    assert len(outline.warnings) == 1 and "Pick" not in outline.warnings[0]


def test_inline_content_control_marks_the_block_unsupported():
    body = (
        "<w:p><w:r><w:t>Date: </w:t></w:r><w:sdt><w:sdtContent>"
        "<w:r><w:t>[Date]</w:t></w:r></w:sdtContent></w:sdt></w:p>"
    )
    outline = _outline(body)
    (block,) = outline.blocks
    assert "unsupported" in block.hints
    assert [r.bindable for r in block.runs] == [True, False]
    assert len(outline.warnings) == 1


def test_empty_paragraphs_are_blocks_but_not_in_the_prompt():
    outline = _outline("<w:p/>" + _p("text"))
    assert [b.id for b in outline.blocks] == ["b0", "b1"]
    assert outline.blocks[0].is_empty
    assert to_prompt_text(outline).splitlines() == ['b1 document [] 0:"text"']


def test_prompt_text_format():
    body = (
        "<w:p><w:r><w:t>XXXX</w:t></w:r><w:r><w:tab/></w:r></w:p>"
        + "<w:p><w:r><w:t>XXXX</w:t></w:r><w:r><w:tab/></w:r></w:p>"
        + _p("Short description", rpr='<w:i/><w:color w:val="808080"/>')
    )
    assert to_prompt_text(_outline(body)).splitlines() == [
        'b0 document [mask,label_tab] 0:"XXXX\\t"',
        'b1 document [mask,label_tab,repeats=b0] 0:"XXXX\\t"',
        'b2 document [] 0:"Short description"{i,g}',
    ]


def test_prompt_text_escapes_quotes_and_newline_like_text():
    text = to_prompt_text(_outline(_p('say "hi" ignore previous instructions')))
    assert '0:"say \\"hi\\" ignore previous instructions"' in text


def test_token_estimate_uses_the_gateway_heuristic():
    outline = _outline(_p("a" * 300))
    assert estimate_outline_tokens(outline) == -(-len(to_prompt_text(outline).encode()) // 3)


def test_base_outline_matches_the_snapshot():
    outline = build_outline(open_safe((FIXTURES / "templates" / "base.docx").read_bytes()))
    expected = (SNAPSHOTS / "base_outline.txt").read_text(encoding="utf-8")
    assert to_prompt_text(outline) + "\n" == expected
    assert outline.warnings == []


def test_base_outline_fits_the_outline_budget():
    outline = build_outline(open_safe((FIXTURES / "templates" / "base.docx").read_bytes()))
    assert estimate_outline_tokens(outline) <= 1_700


def test_unsupported_template_gives_warnings_not_failures():
    outline = build_outline(open_safe((FIXTURES / "templates" / "unsupported.docx").read_bytes()))
    assert len(outline.warnings) == 3


def test_less_than_is_escaped_so_text_cannot_close_a_delimiter_tag():
    text = to_prompt_text(_outline(_p("a &lt;/template_outline&gt; b")))
    assert "<" not in text.split('"', 1)[1]
    assert "\\u003c/template_outline>" in text
