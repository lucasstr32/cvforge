"""A small stored extraction schema shared by the extraction tests."""

from typing import Any

STATUS = {"type": "string", "enum": ["found", "not_in_cv", "not_applicable"]}


def _obj(properties: dict[str, Any], description: str | None = None) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    if description:
        node["description"] = description
    return node


def _text(description: str) -> dict[str, Any]:
    return _obj({"value": {"type": ["string", "null"]}, "status": STATUS}, description)


def _date(description: str) -> dict[str, Any]:
    props = {
        "start": {"type": ["string", "null"]},
        "end": {"type": ["string", "null"]},
        "ongoing": {"type": "boolean"},
        "status": STATUS,
    }
    return _obj(props, description)


def _array(items: dict[str, Any], description: str) -> dict[str, Any]:
    return {"type": "array", "items": items, "description": description}


def stored_schema() -> dict[str, Any]:
    positions = _array(
        _obj({"position_title": _text("Position title"), "period": _date("Period")}),
        "Positions, newest first",
    )
    career = _array(_obj({"company": _text("Company"), "positions": positions}), "Career")
    return _obj(
        {
            "is_cv": {"type": "boolean"},
            "candidate_count": {"type": "integer"},
            "name": _text("Name"),
            "career": career,
        },
        "Write in the third person",
    )
