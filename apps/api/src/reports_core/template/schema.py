"""Derives the extraction schema from the template map. Only `cv` fields are asked of the model."""

import unicodedata
from typing import Any

from reports_core.template.outline import Outline
from reports_core.template.template_map import Field, Group, TemplateMap

_STATUS = {"type": "string", "enum": ["found", "not_in_cv", "not_applicable"]}
_MAX_LABEL = 60
_MAX_INSTRUCTION = 200
# Control (Cc), format (Cf: bidi overrides, zero-width characters) and line or paragraph
# separators (Zl, Zp): none belongs in a one-line label, and some can disguise text on screen.
_UNSAFE_CATEGORIES = {"Cc", "Cf", "Zl", "Zp"}


def clean_text(text: str, limit: int) -> str:
    """Model- or template-written text made safe to show on one line, and capped."""
    safe = "".join(" " if unicodedata.category(c) in _UNSAFE_CATEGORIES else c for c in text)
    return safe.strip()[:limit]


def _object(properties: dict[str, Any], description: str | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    if description:
        schema["description"] = description
    return schema


def _field_schema(field: Field, description: str) -> dict[str, Any]:
    if field.type == "text":
        return _object({"value": {"type": ["string", "null"]}, "status": _STATUS}, description)
    return _object(
        {
            "start": {"type": ["string", "null"]},
            "end": {"type": ["string", "null"]},
            "ongoing": {"type": "boolean"},
            "status": _STATUS,
        },
        description,
    )


def derive_schema(m: TemplateMap, outline: Outline) -> dict[str, Any]:
    """Pipeline step 4 of 6, schema derivation (code only, no model).

    Input: the valid template map, and the outline, which supplies the text of the
    instructions attached to fields and groups.
    Output: a JSON Schema of what to extract from a CV: `is_cv`, `candidate_count`, one
    object per `cv` field ({value, status} or {start, end, ongoing, status}) and one array
    per group. Fields from the position or the system are not in it.
    """
    blocks = {b.id: b for b in outline.blocks}
    guidance: dict[str | None, list[str]] = {}  # the None key holds document-wide instructions
    for entry in m.blocks:
        if entry.role == "instruction" and entry.id in blocks:
            text = " ".join(run.text for run in blocks[entry.id].runs)
            guidance.setdefault(entry.applies_to, []).append(clean_text(text, _MAX_INSTRUCTION))

    def describe(key: str, label: str) -> str:
        return " ".join([clean_text(label, _MAX_LABEL), *guidance.get(key, [])])

    def properties_of(scope: str | None) -> dict[str, Any]:
        props: dict[str, Any] = {
            f.key: _field_schema(f, describe(f.key, f.label))
            for f in m.fields
            if f.scope == scope and f.source == "cv"
        }
        for g in m.groups:
            if g.parent == scope:
                props[g.key] = _group_schema(g)
        return props

    def _group_schema(g: Group) -> dict[str, Any]:
        return {
            "type": "array",
            "items": _object(properties_of(g.key)),
            "description": describe(g.key, g.label),
        }

    root = {
        "is_cv": {"type": "boolean"},
        "candidate_count": {"type": "integer"},
        **properties_of(None),
    }
    return _object(root, " ".join(guidance.get(None, [])))
