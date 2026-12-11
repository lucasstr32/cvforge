"""Obviously fake values for a template, so the Manager can preview it.

The values are built from the extraction schema, so they cover every field the template has. See
docs/architecture.md, "Sample values".
"""

from typing import Any

from reports_core.rendering.values import RenderValues
from reports_core.template.template_map import TemplateMap

SOURCES = {
    "position.job_title": "SAMPLE job title",
    "position.hiring_company": "SAMPLE hiring company",
    "position.consultant_email": "SAMPLE consultant email",
    "system.report_date": "2000-01-15",  # a date, not text: it is formatted like one
}


def _date(start: str, end: str | None) -> dict[str, Any]:
    return {"start": start, "end": end, "ongoing": end is None}


# The dates of the two items of a group, and how the two items of a group inside it share them
# out: a company, then its positions. No range is repeated, so each one is easy to tell apart.
_ITEM_DATES = [
    (
        _date("2001-01", "2005-12"),
        [_date("2001-01", "2003-06"), _date("2003-07", "2005-12")],
    ),
    (
        _date("2010-01", None),
        [_date("2010-01", "2014-06"), _date("2014-07", None)],
    ),
]
_SINGLE_DATE = {"start": "2000-01", "end": None, "ongoing": False}  # outside every group


def _words(key: str) -> str:
    return key.replace("_", " ")


def _object(
    schema: dict[str, Any], date: dict[str, Any], inner: list[dict[str, Any]] | None
) -> dict[str, Any]:
    """One object whose dates are `date`. `inner` holds the dates of the items of its groups, or
    is None at the root, where each group starts from `_ITEM_DATES`."""
    out: dict[str, Any] = {}
    for key, prop in schema["properties"].items():
        if prop.get("type") == "boolean":
            out[key] = True
        elif prop.get("type") == "integer":
            out[key] = 1
        elif prop.get("type") == "array":
            dates = _ITEM_DATES if inner is None else [(part, inner) for part in inner]
            out[key] = [_object(prop["items"], own, parts) for own, parts in dates]
        elif "start" in prop["properties"]:
            out[key] = {**date, "status": "found"}
        else:
            out[key] = {"value": f"SAMPLE {_words(key)}", "status": "found"}
    return out


def sample_values(schema: dict[str, Any]) -> RenderValues:
    """Fake values for every field of `schema`. Every group gets two items, also inside another
    group, where the two share out the time of the item around them."""
    return RenderValues(cv=_object(schema, _SINGLE_DATE, None), sources=dict(SOURCES))


def _drop(node: Any, key: str, empty: bool) -> None:
    """In every object under `node` that has `key`: remove it, or set it to an empty list."""
    if isinstance(node, list):
        for child in node:
            _drop(child, key, empty)
    elif isinstance(node, dict):
        if key in node:
            if empty:
                node[key] = []
            else:
                del node[key]
        for child in node.values():
            _drop(child, key, empty)


def sample_values_without(schema: dict[str, Any], tmap: TemplateMap, key: str) -> RenderValues:
    """The sample values as a CV would give them with no value for one element, a field or a
    section (keys are unique across both). A CV field is left out of every object that has it, a
    section becomes an empty list in every parent, and a position or system field has no source
    value. Raises `ValueError` for a key the map does not have."""
    values = sample_values(schema)
    field = next((f for f in tmap.fields if f.key == key), None)
    if field is not None and field.source != "cv":
        return RenderValues(cv=values.cv, sources={**values.sources, field.source: None})
    if field is None and not any(g.key == key for g in tmap.groups):
        raise ValueError("unknown element key")
    _drop(values.cv, key, field is None)
    return values
