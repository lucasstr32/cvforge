"""Obviously fake values for a template, so the Manager can preview it.

The values are built from the extraction schema, so they cover every field the template has. See
docs/architecture.md, "Sample values".
"""

from typing import Any

from reports_core.rendering.values import RenderValues

SOURCES = {
    "position.job_title": "SAMPLE job title",
    "position.hiring_company": "SAMPLE hiring company",
    "position.consultant_email": "SAMPLE consultant email",
    "system.report_date": "2000-01-15",  # a date, not text: it is formatted like one
}
_ENDED = {"start": "2001-01", "end": "2005-12", "ongoing": False}
_ONGOING = {"start": "2010-01", "end": None, "ongoing": True}


def _words(key: str) -> str:
    return key.replace("_", " ")


def _leaf(key: str, schema: dict[str, Any], last: bool) -> dict[str, Any]:
    if "start" in schema["properties"]:
        return {**(_ONGOING if last else _ENDED), "status": "found"}
    return {"value": f"SAMPLE {_words(key)}", "status": "found"}


def _object(schema: dict[str, Any], count: int, last: bool) -> dict[str, Any]:
    """One object. `count` is how many items its child arrays get."""
    out: dict[str, Any] = {}
    for key, prop in schema["properties"].items():
        if prop.get("type") == "boolean":
            out[key] = True
        elif prop.get("type") == "integer":
            out[key] = 1
        elif prop.get("type") == "array":
            out[key] = _array(prop["items"], count)
        else:
            out[key] = _leaf(key, prop, last)
    return out


def _array(items: dict[str, Any], count: int) -> list[dict[str, Any]]:
    """`count` items; the last one is ongoing. The first item's child arrays get two items, and
    the later ones one, so the preview shows both career layouts."""
    return [_object(items, 2 if i == 0 else 1, i == count - 1) for i in range(count)]


def sample_values(schema: dict[str, Any]) -> RenderValues:
    """Fake values for every field of `schema`. A top-level array gets two items, a child array
    two under the first parent and one under the second."""
    return RenderValues(cv=_object(schema, 2, True), sources=dict(SOURCES))
