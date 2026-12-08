import pytest

from reports_core.rendering.decide import FieldStatus, LineAction, decide_line, keep_line
from reports_core.template.template_map import WhenMissing

# The table in docs/architecture.md, "Remove the line or keep it blank".
CASES: list[tuple[FieldStatus, WhenMissing, LineAction]] = [
    ("found", "remove_line", "fill"),
    ("found", "keep_label_blank", "fill"),
    ("not_applicable", "remove_line", "remove"),
    ("not_applicable", "keep_label_blank", "remove"),
    ("not_in_cv", "remove_line", "remove"),
    ("not_in_cv", "keep_label_blank", "blank"),
]


@pytest.mark.parametrize(("status", "policy", "expected"), CASES)
def test_decide_line(status: FieldStatus, policy: WhenMissing, expected: LineAction) -> None:
    assert decide_line(status, policy) == expected


def test_every_status_and_policy_pair_is_covered() -> None:
    statuses = {"found", "not_in_cv", "not_applicable"}
    policies = {"remove_line", "keep_label_blank"}
    assert {(s, p) for s, p, _ in CASES} == {(s, p) for s in statuses for p in policies}


# A line with several slots: the line stays when any slot is filled. With none filled it
# goes if at least one slot says remove, and otherwise stays with blank values.
@pytest.mark.parametrize(
    ("actions", "expected"),
    [
        (["fill"], True),
        (["remove"], False),
        (["blank"], True),
        (["fill", "remove"], True),
        (["remove", "fill"], True),
        (["fill", "blank"], True),
        (["remove", "blank"], False),
        (["blank", "remove"], False),
        (["blank", "blank"], True),
        (["remove", "remove"], False),
        (["fill", "blank", "remove"], True),
    ],
)
def test_keep_line(actions: list[LineAction], expected: bool) -> None:
    assert keep_line(actions) is expected
