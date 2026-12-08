"""Decide what to do with a line whose value may be missing.

The table is in docs/architecture.md, "Remove the line or keep it blank". The several-slot
rule is in docs/architecture.md, "Report rendering".
"""

from collections.abc import Sequence
from typing import Literal

from reports_core.template.template_map import WhenMissing

FieldStatus = Literal["found", "not_in_cv", "not_applicable"]
LineAction = Literal["fill", "blank", "remove"]


def decide_line(status: FieldStatus, policy: WhenMissing) -> LineAction:
    """What one slot asks for."""
    if status == "found":
        return "fill"
    if status == "not_applicable":
        return "remove"
    return "remove" if policy == "remove_line" else "blank"


def keep_line(actions: Sequence[LineAction]) -> bool:
    """Whether a line with these slot actions stays. The slots that are not filled are blank."""
    if "fill" in actions:
        return True
    return "remove" not in actions
