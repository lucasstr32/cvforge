from typing import Any

import pytest
from lxml import etree

from reports_core.rendering.fill import apply_line, fill_paragraph, remove_paragraph
from reports_core.rendering.values import RenderValues
from reports_core.template.runs import XML_SPACE, W
from reports_core.template.template_map import BlockEntry, Field, FieldType, Slot, WhenMissing

NS = f'xmlns:w="{W}"'
DASH = "–"


def _p(inner: str) -> etree._Element:
    return etree.fromstring(f"<w:p {NS}>{inner}</w:p>")


def _text(p: etree._Element) -> str:
    """The paragraph's text, with tabs, as the outline reads it."""
    parts = []
    for el in p.iter(f"{{{W}}}t", f"{{{W}}}tab"):
        parts.append("\t" if el.tag.endswith("}tab") else el.text or "")
    return "".join(parts)


# --- fill_paragraph --------------------------------------------------------------------------


def test_a_placeholder_is_replaced_and_the_rpr_is_kept() -> None:
    p = _p('<w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>Name: [Name]</w:t></w:r>')
    fill_paragraph(p, [Slot(run=0, placeholder="[Name]", field="n")], ["Ana"])
    assert _text(p) == "Name: Ana"
    rpr = p.find(f"{{{W}}}r/{{{W}}}rPr")
    assert rpr is not None
    assert [c.tag for c in rpr] == [f"{{{W}}}b", f"{{{W}}}sz"]


def test_an_after_tab_slot_fills_the_label_run_and_keeps_its_rpr() -> None:
    p = _p("<w:r><w:rPr><w:i/></w:rPr><w:t>Role:</w:t><w:tab/></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder=None, field="r")], ["Engineer"])
    assert _text(p) == "Role:\tEngineer"
    assert len(p.findall(f"{{{W}}}r")) == 1
    assert p.find(f"{{{W}}}r/{{{W}}}rPr/{{{W}}}i") is not None


def test_an_after_tab_slot_replaces_the_text_after_the_last_tab() -> None:
    p = _p("<w:r><w:t>2019</w:t><w:tab/><w:t>[Employer]</w:t></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder=None, field="e")], ["Acme"])
    assert _text(p) == "2019\tAcme"


def test_a_repeated_placeholder_needs_one_slot_per_occurrence() -> None:
    p = _p("<w:r><w:t>[X] and [X]</w:t></w:r>")
    slots = [Slot(run=0, placeholder="[X]", field="a"), Slot(run=0, placeholder="[X]", field="b")]
    fill_paragraph(p, slots, ["one", "two"])
    assert _text(p) == "one and two"


def test_slots_on_several_runs_keep_each_runs_formatting() -> None:
    p = _p(
        "<w:r><w:rPr><w:b/></w:rPr><w:t>[A]</w:t></w:r>"
        "<w:r><w:rPr><w:i/></w:rPr><w:t> - [B]</w:t></w:r>"
    )
    slots = [Slot(run=0, placeholder="[A]", field="a"), Slot(run=1, placeholder="[B]", field="b")]
    fill_paragraph(p, slots, ["first", "second"])
    runs = p.findall(f"{{{W}}}r")
    assert [_text(r) for r in runs] == ["first", " - second"]
    assert runs[0].find(f"{{{W}}}rPr/{{{W}}}b") is not None
    assert runs[1].find(f"{{{W}}}rPr/{{{W}}}i") is not None


def test_the_run_index_counts_the_runs_the_outline_lists() -> None:
    # The empty first run is not listed by the outline, so the slot's run 0 is the second one.
    p = _p("<w:r/><w:r><w:t>[X]</w:t></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder="[X]", field="x")], ["ok"])
    assert _text(p) == "ok"


def test_a_blank_value_removes_the_mask_and_keeps_the_rest() -> None:
    p = _p("<w:r><w:t>Start: XXXX</w:t></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder="XXXX", field="s")], [""])
    assert _text(p) == "Start: "


def test_markup_like_text_stays_literal() -> None:
    evil = "</w:t><w:r><w:t>boom</w:t> & <x/>"
    p = _p("<w:r><w:t>[X]</w:t></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder="[X]", field="x")], [evil])
    assert _text(p) == evil
    assert len(p.findall(f"{{{W}}}r")) == 1
    assert len(list(p.iter(f"{{{W}}}t"))) == 1
    assert b"&lt;/w:t&gt;" in etree.tostring(p)


def test_edge_spaces_are_kept() -> None:
    p = _p("<w:r><w:t>[X]</w:t></w:r>")
    fill_paragraph(p, [Slot(run=0, placeholder="[X]", field="x")], [" padded "])
    t = p.find(f".//{{{W}}}t")
    assert t is not None and t.get(XML_SPACE) == "preserve" and t.text == " padded "


# --- remove_paragraph ------------------------------------------------------------------------


def _doc(body: str) -> etree._Element:
    return etree.fromstring(f"<w:document {NS}><w:body>{body}</w:body></w:document>")


def test_a_removed_paragraph_leaves_the_tree() -> None:
    root = _doc("<w:p><w:r><w:t>a</w:t></w:r></w:p><w:p><w:r><w:t>b</w:t></w:r></w:p>")
    remove_paragraph(root.findall(f".//{{{W}}}p")[0])
    assert [_text(p) for p in root.iter(f"{{{W}}}p")] == ["b"]


def test_a_paragraph_with_a_section_break_is_emptied_not_removed() -> None:
    root = _doc(
        "<w:p><w:pPr><w:sectPr><w:pgSz/></w:sectPr></w:pPr><w:r><w:t>a</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>b</w:t></w:r></w:p>"
    )
    first = root.findall(f".//{{{W}}}p")[0]
    remove_paragraph(first)
    assert first.getparent() is not None
    assert _text(first) == ""
    assert first.find(f"{{{W}}}pPr/{{{W}}}sectPr") is not None


def test_the_last_paragraph_of_a_table_cell_is_emptied_not_removed() -> None:
    root = _doc(
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    last = root.findall(f".//{{{W}}}p")[-1]
    remove_paragraph(last)
    assert last.getparent() is not None
    assert _text(last) == ""


def test_a_non_last_paragraph_of_a_table_cell_is_removed() -> None:
    root = _doc(
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    first = root.findall(f".//{{{W}}}p")[0]
    remove_paragraph(first)
    assert [_text(p) for p in root.iter(f"{{{W}}}p")] == ["b"]


# --- apply_line ------------------------------------------------------------------------------


def _field(key: str, type_: FieldType = "text", when: WhenMissing = "remove_line") -> Field:
    return Field(key=key, label=key, source="cv", type=type_, scope=None, when_missing=when)


def _entry(*slots: Slot) -> BlockEntry:
    return BlockEntry(id="b0", role="line", slots=list(slots), applies_to=None)


def _item(**fields: dict[str, Any]) -> dict[str, Any]:
    return dict(fields)


FOUND = {"value": "Ana", "status": "found"}
MISSING = {"value": None, "status": "not_in_cv"}
NOT_APPLICABLE = {"value": None, "status": "not_applicable"}


def test_a_found_line_is_filled() -> None:
    p = _p("<w:r><w:t>Name: [Name]</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="[Name]", field="name"))
    kept = apply_line(p, entry, {"name": _field("name")}, _item(name=FOUND), RenderValues({}, {}))
    assert kept == [p]
    assert _text(p) == "Name: Ana"


@pytest.mark.parametrize(
    ("status", "policy", "kept", "text"),
    [
        (MISSING, "remove_line", False, "Name: [Name]"),
        (MISSING, "keep_label_blank", True, "Name: "),
        (NOT_APPLICABLE, "keep_label_blank", False, "Name: [Name]"),
    ],
)
def test_a_missing_value_follows_the_policy(
    status: dict[str, Any], policy: WhenMissing, kept: bool, text: str
) -> None:
    p = _p("<w:r><w:t>Name: [Name]</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="[Name]", field="name"))
    fields = {"name": _field("name", when=policy)}
    result = apply_line(p, entry, fields, _item(name=status), RenderValues({}, {}))
    assert (result == [p]) is kept
    assert _text(p) == text  # a line that goes is left as it was; the caller drops it


def test_a_line_with_one_filled_slot_stays_and_blanks_the_others() -> None:
    p = _p("<w:r><w:t>[A] / [B]</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="[A]", field="a"), Slot(run=0, placeholder="[B]", field="b")
    )
    fields = {"a": _field("a"), "b": _field("b")}
    item = _item(a={"value": "x", "status": "found"}, b=MISSING)
    assert apply_line(p, entry, fields, item, RenderValues({}, {})) == [p]
    assert _text(p) == "x / "


def test_a_line_with_no_filled_slot_and_one_remove_goes() -> None:
    p = _p("<w:r><w:t>[A] / [B]</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="[A]", field="a"), Slot(run=0, placeholder="[B]", field="b")
    )
    fields = {"a": _field("a", when="keep_label_blank"), "b": _field("b", when="remove_line")}
    item = _item(a=MISSING, b=MISSING)
    assert apply_line(p, entry, fields, item, RenderValues({}, {})) == []


def test_a_date_mask_in_the_template_sets_the_format() -> None:
    p = _p("<w:r><w:t>Period: XXXX-XX - XXXX-XX</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="XXXX-XX - XXXX-XX", field="when"))
    when = {"start": "2019-03", "end": None, "ongoing": True, "status": "found"}
    fields = {"when": _field("when", "date_year_month")}
    assert apply_line(p, entry, fields, _item(when=when), RenderValues({}, {})) == [p]
    assert _text(p) == "Period: 2019-03 - present"


def test_an_after_tab_date_slot_takes_its_format_from_the_field_type() -> None:
    p = _p("<w:r><w:t>Dates:</w:t><w:tab/></w:r>")
    entry = _entry(Slot(run=0, placeholder=None, field="when"))
    when = {"start": "2019-03", "end": "2023-05", "ongoing": False, "status": "found"}
    fields = {"when": _field("when", "date_year")}
    assert apply_line(p, entry, fields, _item(when=when), RenderValues({}, {})) == [p]
    assert _text(p) == f"Dates:\t2019{DASH}2023"


def test_a_source_field_reads_from_the_sources() -> None:
    p = _p("<w:r><w:t>Role: [Title]</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="[Title]", field="title"))
    field = Field(
        key="title",
        label="Title",
        source="position.job_title",
        type="text",
        scope=None,
        when_missing="remove_line",
    )
    values = RenderValues({}, {"position.job_title": "Data Engineer"})
    assert apply_line(p, entry, {"title": field}, {}, values) == [p]
    assert _text(p) == "Role: Data Engineer"


def test_a_blank_line_empties_every_slot_and_stays() -> None:
    p = _p("<w:r><w:t>Name: [Name]</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="[Name]", field="name"))
    fields = {"name": _field("name", when="remove_line")}
    assert apply_line(p, entry, fields, {}, RenderValues({}, {}), blank=True) == [p]
    assert _text(p) == "Name: "


# --- spaces at the edges of the replaced text ------------------------------------------------

YEARS = {"start": "2001-01", "end": "2005-12", "ongoing": False, "status": "found"}


@pytest.mark.parametrize(
    ("date_mask", "name_mask"),
    [
        ("XXXX", " Company Name"),  # the space belongs to the name's text
        ("XXXX ", "Company Name"),  # or to the date's
        ("XXXX - XXXX", " Company Name"),
        ("XXXX - XXXX ", "Company Name"),
    ],
)
def test_the_space_between_a_date_and_a_name_is_kept(date_mask: str, name_mask: str) -> None:
    p = _p(
        f'<w:r><w:t xml:space="preserve">{date_mask}</w:t></w:r>'
        f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{name_mask}</w:t></w:r>'
    )
    entry = _entry(
        Slot(run=0, placeholder=date_mask, field="when"),
        Slot(run=1, placeholder=name_mask, field="name"),
    )
    fields = {"when": _field("when", "date_year"), "name": _field("name")}

    assert apply_line(p, entry, fields, _item(when=YEARS, name=FOUND), RenderValues({}, {})) == [p]

    assert _text(p).replace(" - ", DASH) == f"2001{DASH}2005 Ana"


def test_a_tab_in_the_replaced_text_is_kept() -> None:
    p = _p("<w:r><w:t>XXXX</w:t><w:tab/></w:r><w:r><w:t>Company Name</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="XXXX\t", field="when"),
        Slot(run=1, placeholder="Company Name", field="name"),
    )
    fields = {"when": _field("when", "date_year"), "name": _field("name")}

    assert apply_line(p, entry, fields, _item(when=YEARS, name=FOUND), RenderValues({}, {})) == [p]

    assert _text(p) == f"2001{DASH}2005\tAna"


# --- one paragraph per point -----------------------------------------------------------------

POINTS = {"value": "First point\nSecond point\nThird point", "status": "found"}
BULLET_PPR = (
    '<w:pPr><w:pStyle w:val="ListBullet"/>'
    '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="3"/></w:numPr><w:ind w:left="720"/></w:pPr>'
)


def _points_line(
    p: etree._Element, placeholder: str | None = "[Points]", value: dict[str, Any] = POINTS
) -> list[etree._Element]:
    entry = _entry(Slot(run=0, placeholder=placeholder, field="points"))
    return apply_line(
        p, entry, {"points": _field("points")}, _item(points=value), RenderValues({}, {})
    )


def _style(p: etree._Element) -> str | None:
    style = p.find(f"{{{W}}}pPr/{{{W}}}pStyle")
    return None if style is None else style.get(f"{{{W}}}val")


def test_a_bullet_paragraph_gives_one_bullet_per_point() -> None:
    p = _p(f"{BULLET_PPR}<w:r><w:rPr><w:b/></w:rPr><w:t>[Points]</w:t></w:r>")
    result = _points_line(p)
    assert [_text(q) for q in result] == ["First point", "Second point", "Third point"]
    assert result[0] is p
    for q in result:
        assert _style(q) == "ListBullet"
        assert q.find(f"{{{W}}}pPr/{{{W}}}numPr/{{{W}}}numId").get(f"{{{W}}}val") == "3"
        assert q.find(f"{{{W}}}pPr/{{{W}}}ind").get(f"{{{W}}}left") == "720"
        assert len(q.findall(f"{{{W}}}r")) == 1
        assert q.find(f"{{{W}}}r/{{{W}}}rPr/{{{W}}}b") is not None


def test_a_labelled_line_is_not_repeated_and_the_points_line_up() -> None:
    p = _p(
        '<w:pPr><w:pStyle w:val="Body"/></w:pPr>'
        "<w:r><w:rPr><w:i/></w:rPr><w:t>Achievements:</w:t><w:tab/></w:r>"
    )
    result = _points_line(p, placeholder=None)
    assert [_text(q) for q in result] == [
        "Achievements:\tFirst point",
        "\tSecond point",
        "\tThird point",
    ]
    assert all(_style(q) == "Body" for q in result)
    assert result[1].find(f"{{{W}}}r/{{{W}}}rPr/{{{W}}}i") is not None


def test_the_extra_lines_repeat_every_tab_that_stands_before_the_value() -> None:
    p = _p("<w:r><w:t>Key</w:t><w:tab/><w:tab/><w:t>[Points]</w:t></w:r>")
    result = _points_line(p)
    assert [_text(q) for q in result] == [
        "Key\t\tFirst point",
        "\t\tSecond point",
        "\t\tThird point",
    ]


def test_tabs_in_earlier_runs_and_in_the_mask_count_too() -> None:
    p = _p(
        "<w:r><w:t>A</w:t><w:tab/></w:r><w:r><w:t>B</w:t></w:r><w:r><w:tab/><w:t>[Points]</w:t></w:r>"
    )
    entry = _entry(Slot(run=2, placeholder="\t[Points]", field="points"))
    result = apply_line(
        p, entry, {"points": _field("points")}, _item(points=POINTS), RenderValues({}, {})
    )
    assert [_text(q) for q in result] == [
        "A\tB\tFirst point",
        "\t\tSecond point",
        "\t\tThird point",
    ]


def test_a_plain_paragraph_splits_into_plain_paragraphs() -> None:
    p = _p("<w:r><w:t>[Points]</w:t></w:r>")
    result = _points_line(p)
    assert [_text(q) for q in result] == ["First point", "Second point", "Third point"]
    assert all(q.find(f"{{{W}}}pPr") is None for q in result)


def test_the_new_paragraphs_are_fresh_and_keep_the_namespace_prefix() -> None:
    p = _p("<w:r><w:t>[Points]</w:t></w:r>")
    result = _points_line(p)
    xml = etree.tostring(result[1])
    assert xml.startswith(b"<w:p ") and b"ns0" not in xml


def test_extra_paragraphs_never_copy_bookmarks_drawings_or_section_breaks() -> None:
    p = _p(
        '<w:bookmarkStart w:id="1" w:name="keep"/>'
        "<w:r><w:drawing/></w:r>"
        "<w:r><w:t>[Points]</w:t></w:r>"
        '<w:bookmarkEnd w:id="1"/>'
    )
    result = _points_line(p)
    assert len(result) == 3
    for q in result[1:]:
        assert [c.tag for c in q] == [f"{{{W}}}r"]
        assert q.find(f".//{{{W}}}drawing") is None
    assert result[0].find(f"{{{W}}}bookmarkStart") is not None


@pytest.mark.parametrize(
    "tail",
    [
        "<w:r><w:t> (see notes)</w:t></w:r>",  # text in a later run
        '<w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple>',  # a field
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>PAGE</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>',
    ],
)
def test_text_after_the_value_keeps_it_in_one_paragraph(tail: str) -> None:
    p = _p(f"<w:r><w:t>[Points]</w:t></w:r>{tail}")
    result = _points_line(p)
    assert result == [p]
    assert _text(p).startswith("First point, Second point, Third point")


def test_text_after_the_value_in_the_same_run_keeps_it_in_one_paragraph() -> None:
    p = _p("<w:r><w:t>[Points] (see notes)</w:t></w:r>")
    assert _points_line(p) == [p]
    assert _text(p) == "First point, Second point, Third point (see notes)"


def test_spaces_after_the_value_do_not_stop_the_split() -> None:
    p = _p('<w:r><w:t>[Points]</w:t></w:r><w:r><w:t xml:space="preserve">  </w:t></w:r>')
    assert len(_points_line(p)) == 3


def test_a_section_break_keeps_the_value_in_one_paragraph() -> None:
    p = _p("<w:pPr><w:sectPr><w:pgSz/></w:sectPr></w:pPr><w:r><w:t>[Points]</w:t></w:r>")
    assert _points_line(p) == [p]
    assert _text(p) == "First point, Second point, Third point"
    assert p.find(f"{{{W}}}pPr/{{{W}}}sectPr") is not None


def test_a_single_line_stays_one_paragraph() -> None:
    p = _p("<w:r><w:t>[Points]</w:t></w:r>")
    assert _points_line(p, value={"value": "Only one", "status": "found"}) == [p]
    assert _text(p) == "Only one"


def test_with_several_slots_only_the_last_is_split_and_the_others_are_joined() -> None:
    p = _p("<w:r><w:t>[A]</w:t><w:tab/><w:t>[B]</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="[A]", field="a"), Slot(run=0, placeholder="[B]", field="b")
    )
    fields = {"a": _field("a"), "b": _field("b")}
    item = _item(a={"value": "a1\na2", "status": "found"}, b={"value": "b1\nb2", "status": "found"})
    result = apply_line(p, entry, fields, item, RenderValues({}, {}))
    assert [_text(q) for q in result] == ["a1, a2\tb1", "\tb2"]


def test_the_last_slot_in_the_paragraph_is_split_whatever_the_order_of_the_slots() -> None:
    p = _p("<w:r><w:t>[A]</w:t><w:tab/><w:t>[B]</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="[B]", field="b"), Slot(run=0, placeholder="[A]", field="a")
    )
    fields = {"a": _field("a"), "b": _field("b")}
    item = _item(a={"value": "a1\na2", "status": "found"}, b={"value": "b1\nb2", "status": "found"})
    result = apply_line(p, entry, fields, item, RenderValues({}, {}))
    assert [_text(q) for q in result] == ["a1, a2\tb1", "\tb2"]


def test_a_value_that_is_not_the_last_slot_is_joined_even_when_the_last_is_blank() -> None:
    p = _p("<w:r><w:t>[A] [B]</w:t></w:r>")
    entry = _entry(
        Slot(run=0, placeholder="[A]", field="a"), Slot(run=0, placeholder="[B]", field="b")
    )
    fields = {"a": _field("a"), "b": _field("b", when="keep_label_blank")}
    item = _item(a={"value": "a1\na2", "status": "found"}, b=MISSING)
    assert apply_line(p, entry, fields, item, RenderValues({}, {})) == [p]
    assert _text(p) == "a1, a2 "


def test_a_date_is_never_split() -> None:
    p = _p("<w:r><w:t>XXXX</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="XXXX", field="when"))
    fields = {"when": _field("when", "date_year")}
    assert apply_line(p, entry, fields, _item(when=YEARS), RenderValues({}, {})) == [p]


def test_bullet_characters_from_the_cv_are_removed_and_hyphens_inside_words_stay() -> None:
    p = _p("<w:r><w:t>[Points]</w:t></w:r>")
    value = {"value": "• Cut costs by 10%\n- Co-founder of X\n-5 degrees", "status": "found"}
    assert [_text(q) for q in _points_line(p, value=value)] == [
        "Cut costs by 10%",
        "Co-founder of X",
        "-5 degrees",
    ]


def test_a_blank_line_is_one_paragraph() -> None:
    p = _p("<w:r><w:t>[Points]</w:t></w:r>")
    entry = _entry(Slot(run=0, placeholder="[Points]", field="points"))
    result = apply_line(
        p, entry, {"points": _field("points")}, {}, RenderValues({}, {}), blank=True
    )
    assert result == [p]


LANGUAGE = {"value": "Tamil", "status": "found"}
LEVEL = {"value": "Native", "status": "found"}


@pytest.mark.parametrize(
    ("runs", "level_run", "level", "text"),
    [
        ("<w:r><w:t>LanguageLevel</w:t></w:r>", 0, LEVEL, "Tamil Native"),  # one run
        ("<w:r><w:t>Language</w:t></w:r><w:r><w:t>Level</w:t></w:r>", 1, LEVEL, "Tamil Native"),
        ("<w:r><w:t>Language, Level</w:t></w:r>", 0, LEVEL, "Tamil, Native"),  # own separator
        ("<w:r><w:t>LanguageLevel</w:t></w:r>", 0, MISSING, "Tamil"),  # nothing to separate
    ],
)
def test_two_values_whose_masks_touch_are_kept_apart(
    runs: str, level_run: int, level: dict[str, Any], text: str
) -> None:
    p = _p(runs)
    entry = _entry(
        Slot(run=0, placeholder="Language", field="language"),
        Slot(run=level_run, placeholder="Level", field="level"),
    )
    fields = {"language": _field("language"), "level": _field("level", when="keep_label_blank")}
    item = _item(language=LANGUAGE, level=level)

    assert apply_line(p, entry, fields, item, RenderValues({}, {})) == [p]

    assert _text(p) == text
