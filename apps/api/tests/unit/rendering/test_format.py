import pytest

from reports_core.rendering.format import (
    MAX_TEXT_LENGTH,
    format_date,
    format_text,
    join_lines,
    text_lines,
)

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
        ("XXXX", "2019", None, True, f"2019{DASH}present"),
        ("XXXX-XX", "2019-03", None, True, f"2019-03{DASH}present"),
        ("XXXX", "2019", "2023", True, f"2019{DASH}present"),
        # Anything that is not YYYY, YYYY-MM or YYYY-MM-DD counts as no date.
        ("XXXX", None, None, False, ""),
        ("XXXX", None, None, True, ""),
        ("XXXX", "", None, False, ""),
        ("XXXX", "March 2019", None, False, ""),
        ("XXXX", "2019-13", None, False, ""),
        ("XXXX", "2019", "soon", False, "2019"),
        # Two mask tokens: each is replaced and the template's separator stays.
        ("XXXX-XX - XXXX-XX", "2019-03", "2023-05", False, "2019-03 - 2023-05"),
        ("XXXX-XX - XXXX-XX", "2019-03", None, True, "2019-03 - present"),
        ("XXXX - XXXX", "2017", None, True, "2017 - present"),
        ("XXXX-XX - XXXX-XX", "2019-03", "2023-05", True, "2019-03 - present"),
        ("XXXX-XX - XXXX-XX", "2019", "2023", False, "2019 - 2023"),
        ("XXXX - XXXX", "2019-03", "2023-05", False, "2019 - 2023"),
        # No end and not ongoing: the start alone, no separator left over.
        ("XXXX-XX - XXXX-XX", "2019-03", None, False, "2019-03"),
        ("XXXX - XXXX", "2017", "soon", False, "2017"),
        # The text around the two masks stays.
        ("(XXXX - XXXX)", "2017", None, False, "(2017)"),
        ("(XXXX - XXXX)", "2017", None, True, "(2017 - present)"),
        ("Period: XXXX to XXXX.", "2017", "2019", False, "Period: 2017 to 2019."),
    ],
)
def test_format_date(
    mask: str, start: str | None, end: str | None, ongoing: bool, expected: str
) -> None:
    assert format_date(mask, start, end, ongoing) == expected


def test_format_text_keeps_plain_text() -> None:
    assert format_text("Senior Engineer") == "Senior Engineer"


def test_text_lines_splits_trims_and_drops_empty_lines() -> None:
    assert text_lines("  one  \r\n\n\n two\t2 \n") == ["one", "two 2"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            "• one\n- two\n* three\n– four\n— five\n·  six",
            ["one", "two", "three", "four", "five", "six"],
        ),
        ("  •  indented", ["indented"]),
        # Not bullets: no whitespace after the character, or not at the start of the line.
        (
            "-5 degrees\nco-founder\n*bold*\nsaved 5 - 10%",
            ["-5 degrees", "co-founder", "*bold*", "saved 5 - 10%"],
        ),
        ("-\nreal", ["real"]),
        ("- - twice", ["- twice"]),
    ],
)
def test_text_lines_removes_bullets_only_at_the_start_of_a_line(
    value: str, expected: list[str]
) -> None:
    assert text_lines(value) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["one", "two"], "one, two"),
        (["Did X.", "Did Y."], "Did X. Did Y."),
        (["a;", "b:", "c!", "d?", "e"], "a; b: c! d? e"),
        (["Did X", "Did Y."], "Did X, Did Y."),
        (["only"], "only"),
        ([], ""),
    ],
)
def test_join_lines_uses_a_space_after_a_sentence_end_and_a_comma_otherwise(
    lines: list[str], expected: str
) -> None:
    assert join_lines(lines) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("one\ntwo", "one, two"),
        ("one\r\ntwo", "one, two"),
        ("one\n\n\ntwo\n", "one, two"),
        ("  one  \n  two  ", "one, two"),
        ("one\ttwo", "one two"),
        ("- Led X.\n- Cut Y.", "Led X. Cut Y."),
    ],
)
def test_format_text_joins_lines_and_replaces_tabs(value: str, expected: str) -> None:
    assert format_text(value) == expected


def test_format_text_strips_xml_invalid_characters() -> None:
    # NUL, a vertical tab, a unit separator and U+FFFE cannot appear in XML 1.0.
    assert format_text("a\x00b\x0bc\x1fd￾e") == "abcde"


def test_format_text_keeps_markup_like_text_literal() -> None:
    assert format_text("<w:t>x</w:t> & more") == "<w:t>x</w:t> & more"


def test_the_cap_is_2000_characters() -> None:
    assert MAX_TEXT_LENGTH == 2000


def test_a_long_text_is_cut_after_a_whole_word_and_ends_with_an_ellipsis() -> None:
    value = " ".join(["word"] * 1000)  # 4999 characters
    for result in (format_text(value), " ".join(text_lines(value))):
        assert len(result) <= MAX_TEXT_LENGTH
        assert result.endswith("word…")
        assert set(result.removesuffix("…").split()) == {"word"}  # no half word left


def test_the_cut_keeps_a_word_that_ends_exactly_at_the_limit() -> None:
    value = "x" * (MAX_TEXT_LENGTH - 1) + " tail"
    assert format_text(value) == "x" * (MAX_TEXT_LENGTH - 1) + "…"


def test_a_single_word_longer_than_the_cap_is_cut_anyway() -> None:
    result = format_text("x" * (MAX_TEXT_LENGTH + 500))
    assert len(result) == MAX_TEXT_LENGTH
    assert result.endswith("x…")


def test_a_text_at_the_cap_is_not_cut() -> None:
    value = "x" * MAX_TEXT_LENGTH
    assert format_text(value) == value


def test_the_cap_covers_the_lines_of_a_split_value_together() -> None:
    lines = text_lines("\n".join(["a" * 900] * 4))
    assert len("\n".join(lines)) <= MAX_TEXT_LENGTH
    assert lines[-1].endswith("…")
