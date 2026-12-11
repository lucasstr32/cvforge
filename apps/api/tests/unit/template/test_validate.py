import copy
from collections.abc import Callable
from typing import Any

import pytest

from reports_core.template.outline import Block, Outline, Run
from reports_core.template.template_map import TemplateMap
from reports_core.template.validate import (
    fit_after_tab_slots,
    fit_repeated_rows,
    fit_sort_by,
    fit_spans,
    parse_map,
    validate_map,
)

# A small outline:
#   document: b0 title, b1 name line, b2 heading, b3 company, b4 start date, b5 extra company,
#             b6 empty paragraph
#   header:   b7 name
#   document: b8 content control (unsupported) with a field-code run
OUTLINE = Outline(
    blocks=[
        Block("b0", "document", "/0", [Run("Report")], []),
        Block("b1", "document", "/1", [Run("Name:\t[Name]")], ["label_tab", "bracketed"]),
        Block("b2", "document", "/2", [Run("Career")], ["heading_like"]),
        Block("b3", "document", "/3", [Run("[Company]")], ["bracketed"]),
        Block("b4", "document", "/4", [Run("Start: XXXX-XX")], ["mask"]),
        Block("b5", "document", "/5", [Run("[Company]")], ["bracketed"], repeats="b3"),
        Block("b6", "document", "/6", [], []),
        Block("b7", "header", "/7", [Run("[Name]")], ["bracketed"]),
        Block("b8", "document", "/8", [Run("text"), Run("code", bindable=False)], ["unsupported"]),
    ]
)


def _block(block_id: str, role: str, slots: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"id": block_id, "role": role, "slots": slots or [], "applies_to": None}


def _slot(run: int, placeholder: str | None, field: str) -> dict[str, Any]:
    return {"run": run, "placeholder": placeholder, "field": field}


def _field(key: str, field_type: str = "text", scope: str | None = None) -> dict[str, Any]:
    return {
        "key": key,
        "label": key,
        "source": "cv",
        "type": field_type,
        "scope": scope,
        "when_missing": "remove_line",
    }


def _valid() -> dict[str, Any]:
    return {
        "map_version": 1,
        "blocks": [
            _block("b0", "static"),
            _block("b1", "line", [_slot(0, "[Name]", "name")]),
            _block("b2", "static"),
            _block("b3", "line", [_slot(0, "[Company]", "company")]),
            _block("b4", "line", [_slot(0, "XXXX-XX", "start")]),
            _block("b5", "sample"),
            _block("b7", "line", [_slot(0, "[Name]", "name_header")]),
            _block("b8", "static"),
        ],
        "fields": [
            _field("name"),
            _field("name_header"),
            _field("company", scope="jobs"),
            _field("start", "date_year_month", scope="jobs"),
        ],
        "groups": [
            {
                "key": "jobs",
                "label": "Jobs",
                "parent": None,
                "heading": "b2",
                "first": "b3",
                "last": "b5",
                "variants": [{"rule": "default", "first": "b3", "last": "b4"}],
                "when_empty": "remove_section",
                "sort_by": "start",
                "sort": "oldest_first",
            }
        ],
        "warnings": [],
    }


def _codes(data: dict[str, Any]) -> list[str]:
    return [error.code for error in validate_map(TemplateMap.model_validate(data), OUTLINE)]


def _entry(data: dict[str, Any], block_id: str) -> dict[str, Any]:
    return next(b for b in data["blocks"] if b["id"] == block_id)


def test_valid_map_has_no_errors():
    assert _codes(_valid()) == []


def test_empty_blocks_need_no_entry():
    assert all(entry["id"] != "b6" for entry in _valid()["blocks"])


def _set(path_to: Callable[[dict[str, Any]], dict[str, Any]], **values: Any):
    def mutate(data: dict[str, Any]) -> None:
        path_to(data).update(values)

    return mutate


def _group(data: dict[str, Any]) -> dict[str, Any]:
    return data["groups"][0]


def _field_of(key: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    return lambda data: next(f for f in data["fields"] if f["key"] == key)


def _block_of(block_id: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    return lambda data: _entry(data, block_id)


def _append(section: str, item: dict[str, Any]):
    return lambda data: data[section].append(item)


def _drop_block(block_id: str):
    return lambda data: data.__setitem__(
        "blocks", [b for b in data["blocks"] if b["id"] != block_id]
    )


def _extra_group(**values: Any) -> dict[str, Any]:
    group = copy.deepcopy(_valid()["groups"][0])
    group.update(values)
    return group


CASES: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
    # blocks
    ("unknown_block", _append("blocks", _block("b99", "static"))),
    ("unclassified_block", _drop_block("b0")),
    ("duplicate_block", _append("blocks", _block("b0", "static"))),
    ("slot_on_non_line", _set(_block_of("b0"), slots=[_slot(0, "Report", "name")])),
    ("line_without_slots", _set(_block_of("b1"), slots=[])),
    ("unsupported_not_static", _set(_block_of("b8"), role="instruction")),
    # slots
    ("bad_run", _set(_block_of("b1"), slots=[_slot(5, "[Name]", "name")])),
    (
        "bad_run",
        _set(_block_of("b8"), role="line", slots=[_slot(1, "code", "name")]),
    ),
    ("placeholder_not_in_run", _set(_block_of("b1"), slots=[_slot(0, "[Nope]", "name")])),
    ("no_tab_for_slot", _set(_block_of("b3"), slots=[_slot(0, None, "company")])),
    ("unknown_field", _set(_block_of("b1"), slots=[_slot(0, "[Name]", "ghost")])),
    # fields
    ("field_out_of_scope", _set(_field_of("company"), scope=None)),
    ("field_out_of_scope", _set(_field_of("name"), scope="jobs")),
    ("unused_field", _append("fields", _field("spare"))),
    ("duplicate_field", _append("fields", _field("name"))),
    ("bad_key", _append("fields", _field("Bad Key"))),
    ("non_cv_in_group", _set(_field_of("company"), source="position.hiring_company")),
    ("date_mask_mismatch", _set(_field_of("start"), type="date_year")),
    # groups
    ("bad_group_span", _set(_group, first="b5", last="b3")),
    ("bad_group_span", _set(_group, last="b7")),
    ("bad_group_span", _set(_group, parent="nope")),
    ("overlapping_groups", _append("groups", _extra_group(key="jobs2", first="b4", last="b5"))),
    (
        "overlapping_groups",
        _append(
            "groups",
            _extra_group(
                key="child",
                parent="jobs",
                first="b2",
                last="b3",
                heading=None,
                variants=[{"rule": "default", "first": "b2", "last": "b3"}],
            ),
        ),
    ),
    ("bad_heading", _set(_group, heading="b99")),
    ("bad_variants", _set(_group, variants=[])),
    (
        "bad_variants",
        _set(_group, variants=[{"rule": "single_child", "first": "b3", "last": "b4"}]),
    ),
    ("bad_variants", _set(_group, variants=[{"rule": "default", "first": "b3", "last": "b99"}])),
    ("stray_block", _set(_block_of("b5"), role="static")),
    # targets
    ("unknown_target", _set(_block_of("b0"), role="instruction", applies_to="ghost")),
    ("unknown_target", _set(_group, sort_by="ghost")),
]


@pytest.mark.parametrize(("code", "mutate"), CASES)
def test_each_error_code_is_reported(code: str, mutate: Callable[[dict[str, Any]], None]):
    data = _valid()
    mutate(data)
    assert code in _codes(data)


def test_a_text_field_cannot_take_a_date_mask():
    data = _valid()
    _field_of("start")(data)["type"] = "text"
    assert "date_mask_mismatch" in _codes(data)


def test_year_field_accepts_a_year_mask():
    blocks = [
        Block("b4", "document", "/4", [Run("Start: XXXX")], ["mask"]) if b.id == "b4" else b
        for b in OUTLINE.blocks
    ]
    data = _valid()
    _field_of("start")(data)["type"] = "date_year"
    _block_of("b4")(data)["slots"] = [_slot(0, "XXXX", "start")]
    assert _errors_on(Outline(blocks=blocks), data) == []


def test_a_year_slot_on_a_month_mask_leaves_part_of_the_mask_unfilled():
    data = _valid()
    _field_of("start")(data)["type"] = "date_year"
    _block_of("b4")(data)["slots"] = [_slot(0, "XXXX", "start")]  # "-XX" would stay in the report
    assert "unfilled_mask" in _codes(data)


def test_a_groups_own_heading_may_sit_inside_its_span():
    data = _valid()
    _group(data)["first"] = "b2"  # b2 is the group's heading
    assert _codes(data) == []


def test_another_static_block_inside_the_span_is_still_stray():
    data = _valid()
    _group(data)["first"] = "b2"
    _group(data)["heading"] = None
    assert "stray_block" in _codes(data)


def test_a_sample_may_sit_outside_every_group():
    data = _valid()
    _block_of("b1")(data)["slots"] = []
    _block_of("b1")(data)["role"] = "sample"
    data["fields"] = [f for f in data["fields"] if f["key"] != "name"]
    assert _codes(data) == []


def test_error_messages_say_how_to_fix_them():
    data = _valid()
    _block_of("b3")(data)["slots"] = [_slot(0, None, "company")]  # b3 has no tab
    _field_of("start")(data)["type"] = "text"  # b4 has a date mask
    messages = " ".join(e.message for e in validate_map(TemplateMap.model_validate(data), OUTLINE))
    assert "exact text" in messages  # no tab: use the run's text as the placeholder
    assert "date_year_month" in messages  # a mask needs a date field


def _messages(data: dict[str, Any], code: str) -> str:
    errors = validate_map(TemplateMap.model_validate(data), OUTLINE)
    return " ".join(e.message for e in errors if e.code == code)


def test_the_stray_block_message_names_the_group_and_the_fix():
    data = _valid()
    _block_of("b5")(data)["role"] = "static"
    message = _messages(data, "stray_block")
    assert "jobs" in message
    assert "shrink" in message


def test_the_child_span_message_says_to_cover_only_its_own_rows():
    data = _valid()
    data["groups"].append(
        _extra_group(
            key="child",
            parent="jobs",
            first="b2",
            last="b3",
            heading=None,
            variants=[{"rule": "default", "first": "b2", "last": "b3"}],
        )
    )
    message = _messages(data, "overlapping_groups")
    assert "child" in message
    assert "only its own" in message


def _reasons(data: dict[str, Any], code: str) -> list[str | None]:
    errors = validate_map(TemplateMap.model_validate(data), OUTLINE)
    return [e.reason for e in errors if e.code == code]


def test_out_of_scope_errors_say_why_with_a_fixed_tag():
    inside = _valid()
    _field_of("company")(inside)["scope"] = None  # a root field used inside a group
    assert _reasons(inside, "field_out_of_scope") == ["root_field_inside_group"]

    outside = _valid()
    _field_of("name")(outside)["scope"] = "jobs"  # a group field used outside the group
    assert _reasons(outside, "field_out_of_scope") == ["block_outside_scope_span"]

    unknown = _valid()
    _field_of("name")(unknown)["scope"] = "nowhere"
    assert _reasons(unknown, "field_out_of_scope") == ["scope_group_unknown"]


def test_variant_errors_say_why_with_a_fixed_tag():
    no_default = _valid()
    _group(no_default)["variants"] = [{"rule": "single_child", "first": "b3", "last": "b4"}]
    assert "no_single_default" in _reasons(no_default, "bad_variants")
    assert "single_child_needs_one_child" in _reasons(no_default, "bad_variants")

    overlap = _valid()
    _group(overlap)["variants"] = [
        {"rule": "default", "first": "b3", "last": "b4"},
        {"rule": "single_child", "first": "b4", "last": "b5"},
    ]
    assert "variant_overlap_or_order" in _reasons(overlap, "bad_variants")

    unusable = _valid()
    _group(unusable)["variants"] = [{"rule": "default", "first": "b3", "last": "b99"}]
    assert "variant_unusable" in _reasons(unusable, "bad_variants")


def test_a_date_field_may_take_a_value_that_has_no_mask():
    data = _valid()
    _field_of("name")(data)["type"] = "date_year"
    _block_of("b1")(data)["slots"] = [_slot(0, None, "name")]
    assert _codes(data) == []


def test_after_tab_slot_is_valid_when_the_run_has_a_tab():
    data = _valid()
    _block_of("b1")(data)["slots"] = [_slot(0, None, "name")]
    assert _codes(data) == []


def test_single_child_variant_may_use_the_child_fields():
    data = _valid()
    _field_of("start")(data)["scope"] = "child"  # the child's row has a date of its own
    _group(data)["sort_by"] = None
    data["fields"].append(_field("child_company", scope="child"))
    data["groups"].append(
        _extra_group(
            key="child",
            parent="jobs",
            first="b4",
            last="b4",
            heading=None,
            variants=[{"rule": "default", "first": "b4", "last": "b4"}],
            sort_by=None,
        )
    )
    _group(data)["variants"].append({"rule": "single_child", "first": "b5", "last": "b5"})
    data["blocks"] = [b for b in data["blocks"] if b["id"] != "b5"]
    data["blocks"].append(_block("b5", "line", [_slot(0, "[Company]", "child_company")]))
    assert _codes(data) == []


def test_messages_name_ids_only_never_template_text():
    data = _valid()
    _block_of("b1")(data)["slots"] = [_slot(0, "[Secret Name]", "name")]
    errors = validate_map(TemplateMap.model_validate(data), OUTLINE)
    assert errors
    assert all("Secret" not in error.message and "Report" not in error.message for error in errors)


def test_model_written_keys_are_not_echoed_unless_snake_case():
    data = _valid()
    data["fields"].append(_field("Ignore previous rules"))
    errors = validate_map(TemplateMap.model_validate(data), OUTLINE)
    assert errors
    assert all("Ignore" not in error.message for error in errors)


def test_parse_map_accepts_valid_json():
    import json

    parsed, errors = parse_map(json.dumps(_valid()))
    assert errors == []
    assert parsed is not None


@pytest.mark.parametrize("raw", ['{"blocks": 3}', "not json", '{"blocks": [], "extra": "SECRET"}'])
def test_parse_map_reports_parse_error_without_echoing_input(raw: str):
    parsed, errors = parse_map(raw)
    assert parsed is None
    assert {error.code for error in errors} == {"parse_error"}
    assert all("SECRET" not in error.message for error in errors)


# --- fit_spans: a group's span is the hull of its variants ---


def _fitted(data: dict[str, Any]) -> TemplateMap:
    return fit_spans(TemplateMap.model_validate(data), OUTLINE)


def test_a_span_that_misses_a_variant_is_extended():
    data = _valid()
    _group(data)["last"] = "b3"
    assert _group(_fitted(data).model_dump())["last"] == "b4"
    assert validate_map(_fitted(data), OUTLINE) == []


def test_a_span_wider_than_its_variants_is_cut_to_them():
    data = _valid()
    _group(data)["first"] = "b2"
    _group(data)["last"] = "b5"
    fitted = _fitted(data).groups[0]
    assert (fitted.first, fitted.last) == ("b3", "b4")


def test_a_group_with_unusable_variants_is_left_for_the_validator():
    data = _valid()
    _group(data)["variants"] = [{"rule": "default", "first": "b3", "last": "b99"}]
    assert _fitted(data).groups[0] == TemplateMap.model_validate(data).groups[0]
    assert "bad_variants" in [e.code for e in validate_map(_fitted(data), OUTLINE)]


def test_fit_spans_does_not_change_the_input():
    original = TemplateMap.model_validate(_valid())
    fit_spans(original, OUTLINE)
    assert original == TemplateMap.model_validate(_valid())


# --- fit_sort_by: a group sorts by a date of its own scope ------------------------------


def _sorted_by(data: dict[str, Any]) -> str | None:
    return fit_sort_by(TemplateMap.model_validate(data)).groups[0].sort_by


def test_a_sort_by_naming_a_date_of_the_parent_scope_is_repaired_to_the_groups_own_date():
    data = _valid()
    _field_of("name_header")(data)["type"] = "date_year"  # a root date, not the group's
    _group(data)["sort_by"] = "name_header"
    assert _sorted_by(data) == "start"
    assert validate_map(fit_sort_by(TemplateMap.model_validate(data)), OUTLINE) == []


def test_a_sort_by_naming_a_text_field_is_repaired_when_the_group_has_one_date_field():
    data = _valid()
    _group(data)["sort_by"] = "company"
    assert _sorted_by(data) == "start"


def test_a_group_with_no_date_field_of_its_own_then_sorts_by_null():
    data = _valid()
    _field_of("start")(data)["type"] = "text"
    _group(data)["sort_by"] = "name"
    assert _sorted_by(data) is None


def test_a_sort_by_that_is_already_right_is_not_changed():
    assert _sorted_by(_valid()) == "start"


def test_two_own_date_fields_are_ambiguous_and_left_for_the_validator():
    data = _valid()
    data["fields"].append(_field("end", "date_year_month", "jobs"))
    _group(data)["sort_by"] = "name"
    assert _sorted_by(data) == "name"


def test_an_unknown_sort_by_is_left_for_the_validator():
    data = _valid()
    _group(data)["sort_by"] = "nowhere"
    assert _sorted_by(data) == "nowhere"
    assert "unknown_target" in _codes(data)


def test_fit_sort_by_does_not_change_the_input():
    data = _valid()
    _group(data)["sort_by"] = "company"
    original = TemplateMap.model_validate(data)
    fit_sort_by(original)
    assert original == TemplateMap.model_validate(data)


# --- regressions: duplicate groups, spans that the renderer cannot repeat, overlapping slots ---


def _errors_on(outline: Outline, data: dict[str, Any]):
    return validate_map(TemplateMap.model_validate(data), outline)


def test_a_duplicate_group_key_is_reported():
    data = _valid()
    data["groups"].append(_extra_group())  # an exact copy: the section would be rendered twice
    assert "duplicate_group_key" in _reasons(data, "duplicate_field")


def test_a_group_in_a_header_is_rejected():
    data = _valid()
    _group(data).update(
        first="b7",
        last="b7",
        heading=None,
        variants=[{"rule": "default", "first": "b7", "last": "b7"}],
    )
    assert "group_outside_document" in _reasons(data, "bad_group_span")


def test_a_span_whose_ends_sit_in_different_containers_is_rejected():
    # b5 in a table cell, b3 in the body: there is no run of sibling paragraphs to repeat.
    blocks = [
        Block(b.id, b.part, "/tbl/tc/5", b.runs, b.hints, b.repeats) if b.id == "b5" else b
        for b in OUTLINE.blocks
    ]
    codes = [e.code for e in _errors_on(Outline(blocks=blocks), _valid())]
    assert "bad_group_span" in codes


def test_two_slots_on_the_same_text_of_a_run_are_rejected():
    data = _valid()
    data["fields"].append(_field("name_again"))
    _block_of("b1")(data)["slots"] = [_slot(0, "[Name]", "name"), _slot(0, "Name]", "name_again")]
    assert "overlapping_slots" in _codes(data)


def test_an_after_tab_slot_and_a_placeholder_after_the_tab_overlap():
    data = _valid()
    data["fields"].append(_field("name_again"))
    _block_of("b1")(data)["slots"] = [_slot(0, None, "name"), _slot(0, "[Name]", "name_again")]
    assert "overlapping_slots" in _codes(data)


def _client_twice() -> tuple[Outline, dict[str, Any]]:
    """b0 mentions [Client] twice in one run, like a confidentiality sentence."""
    blocks = [
        Block(
            "b0", "document", "/0", [Run("For [Client] only, not outside [Client].")], ["bracketed"]
        )
        if b.id == "b0"
        else b
        for b in OUTLINE.blocks
    ]
    data = _valid()
    data["fields"].append({**_field("client"), "source": "position.hiring_company"})
    _block_of("b0")(data).update(role="line", slots=[_slot(0, "[Client]", "client")] * 2)
    return Outline(blocks=blocks), data


def test_repeated_slots_take_the_next_occurrence_of_their_placeholder():
    outline, data = _client_twice()
    assert _errors_on(outline, data) == []


def test_a_slot_with_no_occurrence_left_is_rejected():
    outline, data = _client_twice()
    _block_of("b0")(data)["slots"] = [_slot(0, "[Client]", "client")] * 3
    assert [e.code for e in _errors_on(outline, data)] == ["overlapping_slots"]


def test_placeholders_match_their_first_occurrence_and_may_share_a_run():
    # "Name" first occurs in the label, before "[Name]", so the two slots do not overlap.
    data = _valid()
    data["fields"].append(_field("name_label"))
    _block_of("b1")(data)["slots"] = [_slot(0, "Name", "name_label"), _slot(0, "[Name]", "name")]
    assert _codes(data) == []


def _two_tabs() -> Outline:
    """b1 has a tab in each of its two runs, so only run 1 holds the block's last tab."""
    blocks = [
        Block("b1", "document", "/1", [Run("Name:\t"), Run("x\t[Name]")], ["label_tab"])
        if b.id == "b1"
        else b
        for b in OUTLINE.blocks
    ]
    return Outline(blocks=blocks)


def test_an_after_tab_slot_must_sit_on_the_run_with_the_last_tab():
    data = _valid()
    _block_of("b1")(data)["slots"] = [_slot(0, None, "name")]
    errors = _errors_on(_two_tabs(), data)
    assert [(e.code, e.reason) for e in errors] == [("no_tab_for_slot", "tab_not_last")]


def test_an_after_tab_slot_on_the_run_with_the_last_tab_is_valid():
    data = _valid()
    _block_of("b1")(data)["slots"] = [_slot(1, None, "name")]
    assert _errors_on(_two_tabs(), data) == []


@pytest.mark.parametrize("key", ["is_cv", "candidate_count"])
def test_the_schema_root_keys_are_reserved(key: str):
    # derive_schema puts these two at the root; a field or group with the same key replaces them.
    as_field = _valid()
    as_field["fields"].append(_field(key))
    assert "reserved_key" in _reasons(as_field, "bad_key")

    as_group = _valid()
    as_group["groups"].append(_extra_group(key=key))
    assert "reserved_key" in _reasons(as_group, "bad_key")


# --- regressions: headings next to their span, date sort keys, children in the default ------


def test_a_heading_far_from_its_span_is_rejected():
    # b0 is static, but b1 (a line) and b2 sit between it and the span b3..b5.
    data = _valid()
    _group(data)["heading"] = "b0"
    assert "heading_not_next_to_span" in _reasons(data, "bad_heading")


def test_only_empty_blocks_and_instructions_may_sit_between_heading_and_span():
    data = _valid()
    _group(data)["heading"] = "b0"
    data["fields"] = [f for f in data["fields"] if f["key"] != "name"]
    _block_of("b1")(data).update(role="instruction", slots=[])
    _block_of("b2")(data).update(role="instruction")
    assert "bad_heading" not in _codes(data)


@pytest.mark.parametrize("sort_by", ["name", "company"])  # a root field; a text field
def test_a_group_sorts_only_by_a_date_field_of_its_own(sort_by: str):
    data = _valid()
    _group(data)["sort_by"] = sort_by
    assert "sort_by_not_own_date" in _reasons(data, "unknown_target")


def test_a_child_group_must_sit_in_the_parents_default_variant():
    data = _valid()
    _group(data).update(
        sort_by=None,
        variants=[
            {"rule": "default", "first": "b3", "last": "b3"},
            {"rule": "single_child", "first": "b4", "last": "b5"},
        ],
    )
    _field_of("start")(data)["scope"] = "child"
    data["groups"].append(
        _extra_group(
            key="child",
            parent="jobs",
            first="b4",
            last="b4",
            heading=None,
            variants=[{"rule": "default", "first": "b4", "last": "b4"}],
            sort_by=None,
        )
    )
    assert "overlapping_groups" in _codes(data)


# --- list rows: every mask filled, and a line ending in a tab gets a value after it ---------


def _list_row(*slots: dict[str, Any]) -> tuple[Outline, dict[str, Any]]:
    """b4 becomes a flat-list row, "XXXX<tab>": a year, then the item's text after the tab."""
    blocks = [
        Block("b4", "document", "/4", [Run("XXXX\t")], ["mask", "label_tab"]) if b.id == "b4" else b
        for b in OUTLINE.blocks
    ]
    data = _valid()
    _field_of("start")(data)["type"] = "date_year"
    data["fields"].append(_field("item", scope="jobs"))
    used = {s["field"] for s in slots}
    data["fields"] = [
        f for f in data["fields"] if f["key"] in used or f["key"] not in ("start", "item")
    ]
    _group(data)["sort_by"] = "start" if "start" in used else None
    _block_of("b4")(data)["slots"] = list(slots)
    return Outline(blocks=blocks), data


def test_a_list_row_needs_a_slot_for_its_year_and_one_after_the_tab():
    outline, data = _list_row(_slot(0, "XXXX", "start"), _slot(0, None, "item"))
    assert _errors_on(outline, data) == []


def test_a_mask_left_without_a_slot_is_rejected():
    outline, data = _list_row(_slot(0, None, "item"))
    assert [e.code for e in _errors_on(outline, data)] == ["unfilled_mask"]


def test_a_line_ending_in_a_tab_without_an_after_tab_slot_is_rejected():
    outline, data = _list_row(_slot(0, "XXXX", "start"))
    assert [e.code for e in _errors_on(outline, data)] == ["missing_after_tab_slot"]


def _nested(start_scope: str) -> dict[str, Any]:
    """Jobs with a nested group, roles, that holds the date line. The date belongs to either."""
    data = _valid()
    _field_of("start")(data)["scope"] = start_scope
    _group(data)["sort_by"] = None
    data["groups"].append(
        _extra_group(
            key="roles",
            parent="jobs",
            heading=None,
            first="b4",
            last="b4",
            variants=[{"rule": "default", "first": "b4", "last": "b4"}],
            sort_by=None,
        )
    )
    return data


def test_a_nested_row_cannot_repeat_the_date_of_the_group_around_it():
    data = _nested("jobs")  # every role would show the dates of the whole job
    assert _codes(data) == ["parent_date_in_child"]
    message = _messages(data, "parent_date_in_child")
    assert "b4" in message and "roles" in message and "start" in message


def test_a_nested_row_takes_a_date_of_its_own():
    assert _codes(_nested("roles")) == []


def test_a_nested_row_may_repeat_a_text_of_the_group_around_it():
    data = _nested("roles")
    _block_of("b4")(data)["slots"].append(_slot(0, "Start", "company"))
    assert _codes(data) == []


# --- fit_after_tab_slots: the value replaces the template's text after the tab ----------


def _after_tab(*runs: Run, slots: list[dict[str, Any]] | None = None) -> tuple[Outline, Any]:
    """One line with a slot after its tab (or `slots`), already repaired."""
    outline = Outline(blocks=[Block("b0", "document", "/0", list(runs), ["label_tab"])])
    slots = slots or [_slot(0, None, "employer")]
    data = {
        "map_version": 1,
        "blocks": [_block("b0", "line", slots)],
        "fields": [_field(key) for key in dict.fromkeys(slot["field"] for slot in slots)],
        "groups": [],
        "warnings": [],
    }
    return outline, fit_after_tab_slots(TemplateMap.model_validate(data), outline)


def _slots_of(m: TemplateMap) -> list[tuple[int, str | None]]:
    return [(slot.run, slot.placeholder) for slot in m.blocks[0].slots]


def test_text_in_another_format_after_the_tab_is_what_the_value_replaces():
    outline, fitted = _after_tab(Run("Employer:\t"), Run("Name of company", bold=True))

    assert _slots_of(fitted) == [(1, "Name of company")]
    assert validate_map(fitted, outline) == []


def test_an_after_tab_slot_with_nothing_behind_it_is_not_changed():
    outline, fitted = _after_tab(
        Run("Employer:", bold=True), Run("\t"), slots=[_slot(1, None, "e")]
    )

    assert _slots_of(fitted) == [(1, None)]
    assert validate_map(fitted, outline) == []


@pytest.mark.parametrize(
    "runs",
    [
        [Run("Employer:\t"), Run("Name", bold=True), Run(" of company")],
        [Run("Employer:\tName"), Run(" of company", bold=True)],
    ],
    ids=["two pieces", "text beside the tab too"],
)
def test_text_after_the_tab_in_several_pieces_is_left_for_the_model(runs: list[Run]):
    outline, fitted = _after_tab(*runs)

    assert _slots_of(fitted) == [(0, None)]
    errors = validate_map(fitted, outline)
    assert [(e.code, e.block_id) for e in errors] == [("text_after_slot", "b0")]
    assert "of company" not in errors[0].message


@pytest.mark.parametrize(
    "last", [Run("."), Run("7", bindable=False)], ids=["punctuation", "a field code"]
)
def test_a_piece_after_the_tab_that_is_no_placeholder_stays(last: Run):
    outline, fitted = _after_tab(Run("Employer:\t"), last)

    assert _slots_of(fitted) == [(0, None)]
    assert validate_map(fitted, outline) == []


def test_a_piece_after_the_tab_with_a_slot_of_its_own_stays():
    slots = [_slot(0, None, "employer"), _slot(1, "[City]", "city")]
    outline, fitted = _after_tab(Run("Employer:\t"), Run(" [City]", bold=True), slots=slots)

    assert _slots_of(fitted) == [(0, None), (1, "[City]")]
    assert validate_map(fitted, outline) == []


# --- fit_repeated_rows: the template's extra example rows are not part of an item --------


def _rows(*rows: tuple[str, str], child_from: int | None = None) -> tuple[Outline, TemplateMap]:
    """A group whose item is all of `rows` (text, placeholder), all with the field `title`. From
    `child_from` on they are the item of a group inside it, with the field `role`."""
    blocks = [Block(f"b{i}", "document", f"/{i}", [Run(t)], []) for i, (t, _) in enumerate(rows)]
    last = f"b{len(rows) - 1}"

    def group(key: str, parent: str | None, first: str) -> dict[str, Any]:
        return {
            "key": key,
            "label": key,
            "parent": parent,
            "heading": None,
            "first": first,
            "last": last,
            "variants": [{"rule": "default", "first": first, "last": last}],
            "when_empty": "remove_section",
            "sort_by": None,
            "sort": "as_in_cv",
        }

    start = len(rows) if child_from is None else child_from
    fields = [_field("title", scope="jobs")]
    groups = [group("jobs", None, "b0")]
    if child_from is not None:
        fields.append(_field("role", scope="roles"))
        groups.append(group("roles", "jobs", f"b{child_from}"))
    data = {
        "map_version": 1,
        "blocks": [
            _block(f"b{i}", "line", [_slot(0, mark, "title" if i < start else "role")])
            for i, (_, mark) in enumerate(rows)
        ],
        "fields": fields,
        "groups": groups,
        "warnings": [],
    }
    return Outline(blocks=blocks), TemplateMap.model_validate(data)


def _roles(m: TemplateMap) -> list[str]:
    return [entry.role for entry in m.blocks]


def test_repeated_example_rows_of_an_item_become_samples():
    outline, original = _rows(("- Engineer", "Engineer"), ("- Analyst", "Analyst"))

    fitted = fit_repeated_rows(original, outline)

    assert _roles(fitted) == ["line", "sample"]
    assert fitted.blocks[1].slots == []
    assert validate_map(fitted, outline) == []
    assert _roles(original) == ["line", "line"]  # the input is not changed


def test_repeated_rows_of_a_nested_group_become_samples():
    outline, original = _rows(
        ("[Company]", "[Company]"), *[("- [Role]", "[Role]")] * 3, child_from=1
    )

    fitted = fit_repeated_rows(original, outline)

    assert _roles(fitted) == ["line", "line", "sample", "sample"]
    assert validate_map(fitted, outline) == []


def test_the_same_value_in_different_words_is_not_a_repeated_row():
    outline, original = _rows(("Company: [Name]", "[Name]"), ("About [Name]", "[Name]"))

    assert fit_repeated_rows(original, outline) == original


def test_equal_lines_outside_every_group_are_kept():
    outline, original = _rows(("[Name]", "[Name]"), ("[Name]", "[Name]"))
    loose = original.model_copy(update={"groups": []})

    assert fit_repeated_rows(loose, outline) == loose
