from typing import Any

import pytest

from reports_core.llm.strict_schema import check_strict, to_strict
from reports_core.template.outline import Block, Outline, Run
from reports_core.template.schema import derive_schema
from reports_core.template.template_map import TemplateMap

OUTLINE = Outline(
    blocks=[
        Block("b0", "document", "/0", [Run("Name:\t[Name]")], []),
        Block("b1", "document", "/1", [Run("Prepared by [Email]")], []),
        Block("b2", "document", "/2", [Run("Career")], []),
        Block("b3", "document", "/3", [Run("[Company]")], []),
        Block("b4", "document", "/4", [Run("[Position]")], []),
        Block("b5", "document", "/5", [Run("In chronological order", italic=True, grey=True)], []),
    ]
)


def _field(key: str, scope: str | None, source: str = "cv", label: str | None = None):
    return {
        "key": key,
        "label": label or key.title(),
        "source": source,
        "type": "text",
        "scope": scope,
        "when_missing": "remove_line",
    }


def _group(key: str, parent: str | None, first: str, last: str) -> dict[str, Any]:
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
        "sort": "oldest_first",
    }


def _map() -> TemplateMap:
    date = {**_field("period", "positions"), "type": "date_year_month"}
    return TemplateMap.model_validate(
        {
            "map_version": 1,
            "blocks": [{"id": "b5", "role": "instruction", "slots": [], "applies_to": "career"}],
            "fields": [
                _field("name", None),
                _field("email", None, source="position.consultant_email"),
                _field("company", "career"),
                _field("title", "positions"),
                date,
            ],
            "groups": [
                _group("career", None, "b3", "b4"),
                _group("positions", "career", "b4", "b4"),
            ],
            "warnings": [],
        }
    )


def _props(schema: dict[str, Any]) -> dict[str, Any]:
    return schema["properties"]


def test_root_has_flags_cv_fields_and_root_groups_only():
    props = _props(derive_schema(_map(), OUTLINE))
    assert list(props) == ["is_cv", "candidate_count", "name", "career"]


def test_text_and_date_fields_have_their_shapes():
    schema = derive_schema(_map(), OUTLINE)
    assert set(_props(_props(schema)["name"])) == {"value", "status"}
    position = _props(_props(schema)["career"]["items"])["positions"]["items"]
    assert set(_props(_props(position)["period"])) == {"start", "end", "ongoing", "status"}


def test_child_groups_are_nested_arrays_and_fields_stay_in_their_scope():
    career = _props(derive_schema(_map(), OUTLINE))["career"]
    assert career["type"] == "array"
    item = career["items"]
    assert set(_props(item)) == {"company", "positions"}
    assert set(_props(item["properties"]["positions"]["items"])) == {"title", "period"}


def test_non_cv_fields_are_left_out():
    assert "email" not in _props(derive_schema(_map(), OUTLINE))


def test_derived_schema_is_strict():
    assert check_strict(derive_schema(_map(), OUTLINE)) == []


def test_instruction_text_is_added_to_the_group_description():
    career = _props(derive_schema(_map(), OUTLINE))["career"]
    assert "In chronological order" in career["description"]


def test_a_new_label_adds_a_property():
    data = _map().model_dump()
    data["fields"].append(_field("hobby", None))
    assert "hobby" in _props(derive_schema(TemplateMap.model_validate(data), OUTLINE))


def test_labels_are_stripped_and_capped():
    data = _map().model_dump()
    data["fields"][0]["label"] = "Name\n\x00" + "x" * 100
    description = _props(derive_schema(TemplateMap.model_validate(data), OUTLINE))["name"][
        "description"
    ]
    assert len(description) <= 60
    assert "\n" not in description
    assert "\x00" not in description


@pytest.mark.parametrize("char", ["\u202e", "\u2028", "\u2029", "\u200b", "\x85"])
def test_labels_lose_unicode_control_format_and_line_separator_characters(char: str):
    data = _map().model_dump()
    data["fields"][0]["label"] = f"Na{char}me"
    description = _props(derive_schema(TemplateMap.model_validate(data), OUTLINE))["name"][
        "description"
    ]
    assert char not in description


# --- strict helpers ---


def test_to_strict_makes_the_template_map_schema_strict():
    schema = to_strict(TemplateMap.model_json_schema())
    assert check_strict(schema) == []
    assert "title" not in schema
    assert '"const"' not in str(schema).replace("'", '"')


def test_check_strict_reports_each_kind_of_problem():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string", "default": "x"}},
        "required": ["a"],
    }
    problems = " ".join(check_strict(schema))
    assert "additionalProperties" in problems
    assert "required" in problems
    assert "default" in problems


def test_check_strict_follows_nested_schemas():
    inner = {"type": "object", "properties": {}, "required": []}
    schema = {
        "type": "object",
        "properties": {"list": {"type": "array", "items": inner}},
        "required": ["list"],
        "additionalProperties": False,
        "$defs": {"d": inner},
    }
    assert len(check_strict(schema)) == 2


def test_document_wide_instruction_goes_into_the_root_description():
    outline = Outline(
        blocks=[
            *OUTLINE.blocks,
            Block("b6", "document", "/6", [Run("Write in the third person")], []),
        ]
    )
    data = _map().model_dump()
    data["blocks"].append({"id": "b6", "role": "instruction", "slots": [], "applies_to": None})
    schema = derive_schema(TemplateMap.model_validate(data), outline)
    assert "third person" in schema["description"]
    assert "third person" not in _props(schema)["career"]["description"]
    assert check_strict(schema) == []


def test_root_has_no_description_without_document_wide_instructions():
    assert "description" not in derive_schema(_map(), OUTLINE)
