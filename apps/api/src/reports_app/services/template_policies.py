"""The policy changes a Manager can make when confirming a template.

Only two settings can change: `when_missing` on a field and `when_empty` on a section, and only
on keys the map already has. The "not applicable" case is not in the map at all: it always
removes the line, so there is nothing here to change. Everything else in the map stays as it was
analyzed.
"""

import copy
from collections.abc import Mapping
from typing import Any

from reports_app.errors import invalid_policy

FIELD_POLICIES = frozenset({"remove_line", "keep_label_blank"})
SECTION_POLICIES = frozenset({"remove_section", "keep_heading_blank_row"})


def apply_policy_changes(
    template_map: dict[str, Any], fields: Mapping[str, str], sections: Mapping[str, str]
) -> tuple[dict[str, Any], int]:
    """A changed copy of the map, and how many settings actually changed. Raises `invalid_policy`
    for an unknown key or a value that is not allowed; the stored map is never touched."""
    changed = copy.deepcopy(template_map)
    count = _apply(changed["fields"], fields, "when_missing", FIELD_POLICIES)
    count += _apply(changed["groups"], sections, "when_empty", SECTION_POLICIES)
    return changed, count


def _apply(
    items: list[dict[str, Any]], edits: Mapping[str, str], setting: str, allowed: frozenset[str]
) -> int:
    by_key = {item["key"]: item for item in items}
    if any(key not in by_key or value not in allowed for key, value in edits.items()):
        raise invalid_policy()
    count = 0
    for key, value in edits.items():
        if by_key[key][setting] != value:
            by_key[key][setting] = value
            count += 1
    return count
