import pytest

from reports_core.rendering.format import MAX_TEXT_LENGTH, format_date, format_text

DASH = "–"  # en dash, the range separator


@pytest.mark.parametrize(
    ("mask", "start", "end", "ongoing", "expected"),
    [
        # One mask token: the start at the mask's granularity.
        ("XXXX", "2019", None, False, "2019"),
        ("XXXX", "2019-03", None, False, "2019"),
        ("XXXX", "2019-03-15", None, False, "2019"),
        ("XXXX-XX", "2019-03", None, False, "2019-03"),
        ("XXXX-XX", "2019-03-15", None, False, "2019-03"),
        # A month mask with a year-only date gives the year alone.
        ("XXXX-XX", "2019", None, False, "2019"),
        # Ranges, with the same start and end collapsing to one value.
        ("XXXX", "2019", "2023", False, f"2019{DASH}2023"),
        ("XXXX", "2019-03", "2023-05", False, f"2019{DASH}2023"),
        ("XXXX-XX", "2019-03", "2023-05", False, f"2019-03{DASH}2023-05"),
        ("XXXX", "2019-03", "2019-11", False, "2019"),
        ("XXXX-XX", "2019-03", "2019-03", False, "2019-03"),
        # An ongoing role is an open range, and ongoing wins over an end date.
        ("XXXX", "2019", None, True, f"2019{DASH}"),
        ("XXXX-XX", "2019-03", None, True, f"2019-03{DASH}"),
        ("XXXX", "2019", "2023", True, f"2019{DASH}"),
        # Anything that is not YYYY, YYYY-MM or YYYY-MM-DD counts as no date.
        ("XXXX", None, None, False, ""),
        ("XXXX", None, None, True, ""),
        ("XXXX", "", None, False, ""),
        ("XXXX", "March 2019", None, False, ""),
        ("XXXX", "2019-13", None, False, ""),
        ("XXXX", "2019", "soon", False, "2019"),
        # Two mask tokens: each is replaced and the template's separator stays.
        ("XXXX-XX - XXXX-XX", "2019-03", "2023-05", False, "2019-03 - 2023-05"),
        ("XXXX-XX - XXXX-XX", "2019-03", None, True, "2019-03 - "),
        ("XXXX-XX - XXXX-XX", "2019", "2023", False, "2019 - 2023"),
        ("XXXX - XXXX", "2019-03", "2023-05", False, "2019 - 2023"),
        ("XXXX-XX - XXXX-XX", "2019-03", None, False, "2019-03 - "),
    ],
)
def test_format_date(
    mask: str, start: str | None, end: str | None, ongoing: bool, expected: str
) -> None:
    assert format_date(mask, start, end, ongoing) == expected


def test_format_text_keeps_plain_text() -> None:
    assert format_text("Senior Engineer") == "Senior Engineer"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("one\ntwo", "one, two"),
        ("one\r\ntwo", "one, two"),
        ("one\n\n\ntwo\n", "one, two"),
        ("  one  \n  two  ", "one, two"),
        ("one\ttwo", "one two"),
    ],
)
def test_format_text_joins_lines_and_replaces_tabs(value: str, expected: str) -> None:
    assert format_text(value) == expected


def test_format_text_strips_xml_invalid_characters() -> None:
    # NUL, a vertical tab, a unit separator and U+FFFE cannot appear in XML 1.0.
    assert format_text("a\x00b\x0bc\x1fd￾e") == "abcde"


def test_format_text_keeps_markup_like_text_literal() -> None:
    assert format_text("<w:t>x</w:t> & more") == "<w:t>x</w:t> & more"


def test_format_text_caps_the_length() -> None:
    assert len(format_text("x" * (MAX_TEXT_LENGTH + 500))) == MAX_TEXT_LENGTH
    assert MAX_TEXT_LENGTH == 1000
