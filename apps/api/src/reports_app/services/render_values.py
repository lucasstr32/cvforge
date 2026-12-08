"""The values a report is rendered with: the extraction plus the position and system sources.

The consultant is the one who created the position. The date is the generation date;
the renderer writes it as "Month YYYY".
"""

from datetime import date
from typing import Any

from reports_app.domain.entities import Position
from reports_core.rendering.values import RenderValues


def build_render_values(
    extraction: dict[str, Any], position: Position, today: date
) -> RenderValues:
    return RenderValues(
        cv=extraction,
        sources={
            "position.job_title": position.job_title,
            "position.hiring_company": position.hiring_company,
            "position.consultant_email": position.created_by_email,
            "system.report_date": today.isoformat(),
        },
    )


def candidate_name(extraction: dict[str, Any]) -> str | None:
    """The candidate's name: the first top-level text field whose key ends in `name` and was
    found (the template decides the key: `candidate_name`, `full_name`, ...)."""
    for key, entry in extraction.items():
        if key.endswith("name") and isinstance(entry, dict) and entry.get("status") == "found":
            value = entry.get("value")
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None
