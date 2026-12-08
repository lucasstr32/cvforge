"""Where a field's value comes from, and how it is written for a slot.

A field resolves to a status and an entry: `{"value": str}` for a text field, or
`{"start", "end", "ongoing"}` for a date field. See docs/architecture.md, "Values".
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, TypeGuard

from reports_core.rendering.decide import FieldStatus
from reports_core.rendering.format import format_date, format_text
from reports_core.template.template_map import Field

_TYPE_MASK = {"date_year": "XXXX", "date_year_month": "XXXX-XX"}


@dataclass(frozen=True)
class RenderValues:
    cv: dict[str, Any]  # the extraction result
    sources: Mapping[str, str | None]  # position.* and system.report_date


def _entry(
    field: Field, text: str, end: str | None = None, ongoing: bool = False
) -> dict[str, Any]:
    if field.type == "text":
        return {"value": text}
    return {"start": text, "end": end, "ongoing": ongoing}


def _filled(text: Any) -> TypeGuard[str]:
    return isinstance(text, str) and bool(text.strip())


def resolve(
    field: Field, item: dict[str, Any], values: RenderValues
) -> tuple[FieldStatus, dict[str, Any]]:
    """The status and entry of a field. `item` is the dict that holds a `cv` field: the root of
    the extraction, or one item of the field's group. A missing key, or `found` with an empty
    value, counts as `not_in_cv`."""
    if field.source != "cv":
        raw = values.sources.get(field.source)
        return ("found", _entry(field, raw)) if raw else ("not_in_cv", {})
    raw_entry = item.get(field.key)
    if not isinstance(raw_entry, dict):
        return "not_in_cv", {}
    status = raw_entry.get("status")
    if status == "not_applicable":
        return "not_applicable", {}
    if status != "found":
        return "not_in_cv", {}
    if field.type == "text":
        value = raw_entry.get("value")
        return ("found", _entry(field, value)) if _filled(value) else ("not_in_cv", {})
    start, end = raw_entry.get("start"), raw_entry.get("end")
    if not _filled(start):
        return "not_in_cv", {}
    return "found", _entry(
        field, start, end if _filled(end) else None, raw_entry.get("ongoing") is True
    )


def slot_text(field: Field, entry: dict[str, Any], mask: str) -> str:
    """The text for one slot. `mask` is the template text the slot replaces. A date takes its
    format from a mask in that text, and from the field type when there is none."""
    if field.type == "text":
        return format_text(entry["value"])
    if "XXXX" not in mask:
        mask = _TYPE_MASK[field.type]
    return format_date(mask, entry["start"], entry["end"], entry["ongoing"])
