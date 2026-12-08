"""The compact form of the extraction schema that is sent to the model.

The stored schema repeats a full `{value, status}` object, with its description, for every field.
The wire schema replaces each text leaf and each date leaf with a `$ref` to one shared definition,
and the descriptions move to a field guide, one line per field. The answer has the same shape as
the stored schema, so the renderer reads it unchanged. The stored schema is never modified.
"""

import copy
from typing import Any

_TEXT = "#/$defs/text"
_DATE = "#/$defs/date"


def leaf_kind(node: dict[str, Any]) -> str | None:
    """'text' or 'date' for a field leaf, None for anything else (a group item, a flag)."""
    keys = set(node.get("properties", {}))
    if keys == {"value", "status"}:
        return "text"
    if keys == {"start", "end", "ongoing", "status"}:
        return "date"
    return None


def wire_schema(stored: dict[str, Any]) -> dict[str, Any]:
    defs: dict[str, Any] = {}

    def walk(node: dict[str, Any]) -> dict[str, Any]:
        kind = leaf_kind(node)
        if kind:
            defs.setdefault(
                kind, {k: v for k, v in copy.deepcopy(node).items() if k != "description"}
            )
            return {"$ref": f"#/$defs/{kind}"}
        if node.get("type") == "array":
            return {"type": "array", "items": walk(node["items"])}
        if node.get("type") == "object":
            properties = {name: walk(sub) for name, sub in node["properties"].items()}
            return {
                **{k: v for k, v in node.items() if k not in ("properties", "description")},
                "properties": properties,
            }
        return copy.deepcopy(node)  # a flag such as is_cv

    wire = walk(stored)
    wire["$defs"] = defs
    return wire


def field_guide(stored: dict[str, Any]) -> str:
    """Lines like `career[].positions[].position_title: Position title`."""
    lines: list[str] = []
    if stored.get("description"):
        lines.append(f"All fields: {stored['description']}")

    def walk(node: dict[str, Any], prefix: str) -> None:
        # `required` keeps the template's order. The database does not keep the order of the keys of
        # `properties`, and the prompt (and so a recorded answer's key) must not depend on it.
        for name in node["required"]:
            sub = node["properties"][name]
            path = f"{prefix}{name}"
            if sub.get("type") == "array":
                lines.append(f"{path}[]: {sub['description']}")
                walk(sub["items"], f"{path}[].")
            elif "description" in sub:
                lines.append(f"{path}: {sub['description']}")

    walk(stored, "")
    return "\n".join(lines)
