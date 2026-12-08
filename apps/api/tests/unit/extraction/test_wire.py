"""The wire schema is the compact form sent to the model; the stored schema keeps the full shape."""

import copy
import json
from pathlib import Path
from typing import Any

from sample_schema import stored_schema

from reports_core.extraction.wire import field_guide, wire_schema
from reports_core.llm.replay import ReplayLlmClient
from reports_core.llm.strict_schema import check_strict
from reports_core.llm.token_budget import text_tokens
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"


def _expand(node: Any, defs: dict[str, Any]) -> Any:
    """The wire schema with its $refs replaced by their definitions."""
    if isinstance(node, list):
        return [_expand(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return copy.deepcopy(defs[node["$ref"].removeprefix("#/$defs/")])
    return {k: _expand(v, defs) for k, v in node.items() if k != "$defs"}


def _without_descriptions(node: Any) -> Any:
    if isinstance(node, list):
        return [_without_descriptions(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {k: _without_descriptions(v) for k, v in node.items() if k != "description"}


def test_wire_schema_has_the_shape_of_the_stored_schema_without_descriptions() -> None:
    stored = stored_schema()
    wire = wire_schema(stored)
    assert _expand(wire, wire["$defs"]) == _without_descriptions(stored)


def test_leaves_use_refs() -> None:
    wire = wire_schema(stored_schema())
    assert wire["properties"]["name"] == {"$ref": "#/$defs/text"}
    positions = wire["properties"]["career"]["items"]["properties"]["positions"]
    assert positions["items"]["properties"]["period"] == {"$ref": "#/$defs/date"}


def test_the_stored_schema_is_not_changed() -> None:
    stored = stored_schema()
    before = copy.deepcopy(stored)
    wire_schema(stored)
    field_guide(stored)
    assert stored == before


def test_field_guide_has_one_line_per_field_and_group_with_its_path() -> None:
    lines = field_guide(stored_schema()).splitlines()
    assert "name: Name" in lines
    assert "career[]: Career" in lines
    assert "career[].company: Company" in lines
    assert "career[].positions[]: Positions, newest first" in lines
    assert "career[].positions[].position_title: Position title" in lines
    assert "career[].positions[].period: Period" in lines


def _jsonb_order(value: Any) -> Any:
    """The keys in the order Postgres JSONB keeps them: shorter first, then bytewise."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: (len(k.encode()), k.encode()))
        return {k: _jsonb_order(value[k]) for k in keys}
    if isinstance(value, list):
        return [_jsonb_order(v) for v in value]
    return value


def test_field_guide_keeps_the_template_order_after_the_database_scrambles_the_keys() -> None:
    stored = stored_schema()
    assert field_guide(_jsonb_order(stored)) == field_guide(stored)


def test_document_wide_guidance_comes_first() -> None:
    assert field_guide(stored_schema()).splitlines()[0] == "All fields: Write in the third person"


def test_no_document_wide_line_without_a_root_description() -> None:
    stored = stored_schema()
    del stored["description"]
    assert not field_guide(stored).startswith("All fields")


def test_the_base_wire_schema_is_strict_and_small() -> None:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    stored = analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes")).extraction_schema
    wire = wire_schema(stored)
    assert check_strict(wire) == []
    assert (
        text_tokens(json.dumps(wire, separators=(",", ":"))) < 1_100
    )  # about 1k; the stored schema is about 2.9k
    assert len(field_guide(stored).splitlines()) > 10
