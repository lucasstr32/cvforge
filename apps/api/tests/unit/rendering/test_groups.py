from typing import Any

import pytest
from lxml import etree

from reports_core.rendering.errors import RenderError
from reports_core.rendering.groups import render_blocks
from reports_core.rendering.values import RenderValues
from reports_core.template.runs import W
from reports_core.template.template_map import (
    BlockEntry,
    Field,
    FieldType,
    Group,
    Slot,
    TemplateMap,
    Variant,
    WhenEmpty,
)

NS = f'xmlns:w="{W}"'


def _text(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.iter(f"{{{W}}}t"))


def _texts(root: etree._Element) -> list[str]:
    return [_text(p) for p in root.iter(f"{{{W}}}p")]


def _template(
    paragraphs: list[tuple[str, str, str]], *, wrap: str = "{}"
) -> tuple[etree._Element, dict[str, etree._Element]]:
    """Builds a body from (id, role, text) and returns the root and the id -> paragraph map."""
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for _, _, text in paragraphs)
    root = etree.fromstring(f"<w:document {NS}><w:body>{wrap.format(body)}</w:body></w:document>")
    elements = dict(zip((i for i, _, _ in paragraphs), root.iter(f"{{{W}}}p"), strict=True))
    return root, elements


def _field(key: str, scope: str | None, type_: FieldType = "text") -> Field:
    return Field(
        key=key, label=key, source="cv", type=type_, scope=scope, when_missing="remove_line"
    )


def _line(block_id: str, placeholder: str, field: str) -> BlockEntry:
    slot = Slot(run=0, placeholder=placeholder, field=field)
    return BlockEntry(id=block_id, role="line", slots=[slot], applies_to=None)


def _other(block_id: str, role: Any) -> BlockEntry:
    return BlockEntry(id=block_id, role=role, slots=[], applies_to=None)


def _text_value(value: str) -> dict[str, Any]:
    return {"value": value, "status": "found"}


def _year(start: str | None) -> dict[str, Any]:
    if start is None:
        return {"start": None, "end": None, "ongoing": False, "status": "not_in_cv"}
    return {"start": start, "end": None, "ongoing": False, "status": "found"}


# A career section. b0 heading, then per company: b1 company line, b2 position child group (one
# line), b3 separator. The single_child layout is b4, one line holding company and position.
PARAGRAPHS = [
    ("b0", "static", "Career"),
    ("b1", "line", "Company: [C]"),
    ("b2", "line", "Position: [T]"),
    ("b3", "static", "--"),
    ("b4", "line", "[C2] as [T2]"),
    ("b5", "static", "End"),
]


def _map(
    *, when_empty: WhenEmpty = "remove_section", sort: Any = "oldest_first", sort_by: str | None
) -> TemplateMap:
    blocks = [
        _other("b0", "static"),
        _line("b1", "[C]", "company"),
        _line("b2", "[T]", "title"),
        _other("b3", "static"),
        BlockEntry(
            id="b4",
            role="line",
            slots=[
                Slot(run=0, placeholder="[C2]", field="company"),
                Slot(run=0, placeholder="[T2]", field="title"),
            ],
            applies_to=None,
        ),
        _other("b5", "static"),
    ]
    fields = [
        _field("company", "company"),
        _field("since", "company", "date_year"),
        _field("title", "position"),
    ]
    groups = [
        Group(
            key="company",
            label="Company",
            parent=None,
            heading="b0",
            first="b1",
            last="b4",
            variants=[
                Variant(rule="default", first="b1", last="b3"),
                Variant(rule="single_child", first="b4", last="b4"),
            ],
            when_empty=when_empty,
            sort_by=sort_by,
            sort=sort,
        ),
        Group(
            key="position",
            label="Position",
            parent="company",
            heading=None,
            first="b2",
            last="b2",
            variants=[Variant(rule="default", first="b2", last="b2")],
            when_empty="remove_section",
            sort_by=None,
            sort="as_in_cv",
        ),
    ]
    return TemplateMap(map_version=1, blocks=blocks, fields=fields, groups=groups, warnings=[])


def _company(name: str, since: str | None, *titles: str) -> dict[str, Any]:
    return {
        "company": _text_value(name),
        "since": _year(since),
        "position": [{"title": _text_value(t)} for t in titles],
    }


def _render(tmap: TemplateMap, companies: list[dict[str, Any]]) -> list[str]:
    root, elements = _template(PARAGRAPHS)
    render_blocks(tmap, elements, RenderValues({"company": companies}, {}))
    return _texts(root)


def test_every_company_gets_its_company_line_even_with_a_single_position() -> None:
    # The company line, then its positions below it. The single_child variant is not used.
    tmap = _map(sort_by="since")
    companies = [_company("Acme", "2015", "Dev", "Lead", "Head"), _company("Zeta", "2020", "CTO")]
    assert _render(tmap, companies) == [
        "Career",
        "Company: Acme",
        "Position: Dev",
        "Position: Lead",
        "Position: Head",
        "--",
        "Company: Zeta",
        "Position: CTO",
        "--",
        "End",
    ]


def test_the_prototype_rows_are_removed() -> None:
    texts = _render(_map(sort_by="since"), [_company("Acme", "2015", "Dev", "Lead")])
    assert not any("[" in t for t in texts)


def _names(texts: list[str]) -> list[str]:
    """The company names, in the order their company lines appear."""
    return [t.removeprefix("Company: ") for t in texts if t.startswith("Company: ")]


def test_oldest_first_is_the_default_and_undated_items_go_last() -> None:
    companies = [_company("B", "2020", "x"), _company("U", None, "x"), _company("A", "2010", "x")]
    texts = _render(_map(sort_by="since"), companies)
    assert _names(texts) == ["A", "B", "U"]


def test_newest_first_reverses_the_dated_items() -> None:
    companies = [_company("B", "2020", "x"), _company("U", None, "x"), _company("A", "2010", "x")]
    texts = _render(_map(sort_by="since", sort="newest_first"), companies)
    assert _names(texts) == ["B", "A", "U"]


def _span(name: str, start: str, end: str | None, ongoing: bool = False) -> dict[str, Any]:
    """A company whose date field is a range."""
    entry = _company(name, start, "x")
    entry["since"] = {"start": start, "end": end, "ongoing": ongoing, "status": "found"}
    return entry


def _newest_first(*companies: dict[str, Any]) -> list[str]:
    texts = _render(_map(sort_by="since", sort="newest_first"), list(companies))
    return _names(texts)


def test_newest_first_puts_the_overlapping_item_that_ended_last_first() -> None:
    inner = _span("B", "2018", "2019")
    outer = _span("A", "2015", "2020")  # starts earlier but ended later
    assert _newest_first(inner, outer) == ["A", "B"]


def test_newest_first_puts_ongoing_items_before_ended_ones() -> None:
    assert _newest_first(_span("Ended", "2019", "2022"), _span("Open", "2010", None, True)) == [
        "Open",
        "Ended",
    ]


def test_newest_first_orders_items_that_ended_the_same_time_by_the_later_start() -> None:
    assert _newest_first(_span("Early", "2016", "2020"), _span("Late", "2018", "2020")) == [
        "Late",
        "Early",
    ]


def test_newest_first_orders_ongoing_items_by_the_later_start() -> None:
    assert _newest_first(_span("Old", "2010", None, True), _span("New", "2020", None, True)) == [
        "New",
        "Old",
    ]


def test_newest_first_compares_a_year_with_a_month_in_the_same_year_sensibly() -> None:
    # A year-only end counts as the end of that year, so it is not before a month in the year.
    assert _newest_first(_span("Month", "2015", "2020-05"), _span("Year", "2016", "2020")) == [
        "Year",
        "Month",
    ]


def test_newest_first_counts_a_single_date_as_its_end() -> None:
    assert _newest_first(_span("Ended", "2015", "2019"), _company("Single", "2020", "x")) == [
        "Single",
        "Ended",
    ]


def test_oldest_first_still_sorts_by_the_start_only() -> None:
    texts = _render(
        _map(sort_by="since"), [_span("Outer", "2015", "2020"), _span("Inner", "2018", "2019")]
    )
    assert _names(texts) == ["Outer", "Inner"]


def test_as_in_cv_keeps_the_order() -> None:
    companies = [_company("B", "2020", "x"), _company("A", "2010", "x")]
    texts = _render(_map(sort_by="since", sort="as_in_cv"), companies)
    assert _names(texts) == ["B", "A"]


def test_children_are_sorted_by_their_own_group() -> None:
    tmap = _map(sort_by=None)
    texts = _render(tmap, [_company("Acme", None, "One", "Two")])
    assert texts[2:4] == ["Position: One", "Position: Two"]  # position is as_in_cv


@pytest.mark.parametrize("missing", [[], None])
def test_an_empty_group_with_remove_section_leaves_nothing(missing: Any) -> None:
    root, elements = _template(PARAGRAPHS)
    cv = {} if missing is None else {"company": missing}
    render_blocks(_map(sort_by="since"), elements, RenderValues(cv, {}))
    assert _texts(root) == ["End"]


def test_an_empty_group_with_keep_heading_blank_row_keeps_the_heading_and_a_blank_row() -> None:
    tmap = _map(when_empty="keep_heading_blank_row", sort_by="since")
    assert _render(tmap, []) == ["Career", "Company: ", "--", "End"]


def test_a_blank_row_keeps_its_lines_even_when_they_would_be_removed() -> None:
    tmap = _map(when_empty="keep_heading_blank_row", sort_by="since")
    # "Company: " stays although the company field says remove_line: the row is blank on purpose.
    assert "Company: " in _render(tmap, [])


def test_the_heading_on_the_first_block_is_rendered_once() -> None:
    tmap = _map(sort_by="since")
    company, position = tmap.groups
    company = company.model_copy(
        update={
            "heading": "b0",
            "first": "b0",
            "variants": [Variant(rule="default", first="b0", last="b3"), company.variants[1]],
        }
    )
    tmap = tmap.model_copy(update={"groups": [company, position]})
    companies = [_company("A", "2010", "x", "y"), _company("B", "2012", "z", "w")]
    assert _render(tmap, companies).count("Career") == 1


def test_a_child_group_without_items_follows_its_own_policy() -> None:
    texts = _render(_map(sort_by="since"), [_company("Acme", "2015")])
    assert texts == ["Career", "Company: Acme", "--", "End"]


def test_text_that_looks_like_markup_stays_literal() -> None:
    evil = "</w:t><w:p/>"
    texts = _render(_map(sort_by="since"), [_company(evil, "2015", "a", "b")])
    assert f"Company: {evil}" in texts


def test_instructions_and_samples_are_dropped_and_other_blocks_are_copied() -> None:
    root, elements = _template(
        [("b0", "static", "Title"), ("b1", "instruction", "Fill me"), ("b2", "sample", "e.g.")]
    )
    tmap = TemplateMap(
        map_version=1,
        blocks=[_other("b0", "static"), _other("b1", "instruction"), _other("b2", "sample")],
        fields=[],
        groups=[],
        warnings=[],
    )
    render_blocks(tmap, elements, RenderValues({}, {}))
    assert _texts(root) == ["Title"]


def test_a_root_line_is_filled_and_a_missing_one_is_removed() -> None:
    root, elements = _template([("b0", "line", "Name: [N]"), ("b1", "line", "Mail: [M]")])
    tmap = TemplateMap(
        map_version=1,
        blocks=[_line("b0", "[N]", "name"), _line("b1", "[M]", "mail")],
        fields=[_field("name", None), _field("mail", None)],
        groups=[],
        warnings=[],
    )
    render_blocks(tmap, elements, RenderValues({"name": _text_value("Ana")}, {}))
    assert _texts(root) == ["Name: Ana"]


def test_a_block_left_out_of_the_map_is_copied() -> None:
    root, elements = _template([("b0", "static", "x"), ("b1", "static", "")])
    tmap = TemplateMap(
        map_version=1, blocks=[_other("b0", "static")], fields=[], groups=[], warnings=[]
    )
    render_blocks(tmap, elements, RenderValues({}, {}))
    assert _texts(root) == ["x", ""]


def test_a_group_that_spans_a_table_is_an_error() -> None:
    root, elements = _template(
        [("b0", "static", "H"), ("b1", "line", "[C]"), ("b2", "line", "[C]")]
    )
    # Move b1 into a table cell, so the group's blocks do not share one parent.
    cell = etree.fromstring(f"<w:tbl {NS}><w:tr><w:tc/></w:tr></w:tbl>")
    elements["b1"].getparent().replace(elements["b1"], cell)
    cell.find(f".//{{{W}}}tc").append(elements["b1"])
    tmap = TemplateMap(
        map_version=1,
        blocks=[
            _other("b0", "static"),
            _line("b1", "[C]", "company"),
            _line("b2", "[C]", "company"),
        ],
        fields=[_field("company", "company")],
        groups=[
            Group(
                key="company",
                label="c",
                parent=None,
                heading="b0",
                first="b1",
                last="b2",
                variants=[Variant(rule="default", first="b1", last="b2")],
                when_empty="remove_section",
                sort_by=None,
                sort="as_in_cv",
            )
        ],
        warnings=[],
    )
    with pytest.raises(RenderError) as info:
        render_blocks(
            tmap, elements, RenderValues({"company": [{"company": _text_value("A")}]}, {})
        )
    assert info.value.code == "unsupported_group_content"
