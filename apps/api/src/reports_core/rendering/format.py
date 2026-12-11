"""Turn extracted values into the text that goes into a template.

The rules are in docs/architecture.md, "Formatting".
"""

import re

MAX_TEXT_LENGTH = 2000
_RANGE_DASH = "–"  # en dash
_PRESENT = "present"  # always English, whatever the language of the report
_CUT_MARK = "…"

# YYYY, YYYY-MM or YYYY-MM-DD. Anything else is not a date.
_PARTIAL_DATE = re.compile(r"(\d{4})(?:-(0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?)?")
# A mask token in the template: XXXX (year) or XXXX-XX (year and month).
_MASK_TOKEN = re.compile(r"XXXX(?:-XX)?")
# A bullet or dash at the start of a line, when whitespace (or the end of the line) follows it.
# "-5 degrees" and "co-founder" are not bullets.
_BULLET = re.compile(r"^[•·▪◦●‣∙*\-–—](?:\s+|$)")
# Characters XML 1.0 allows. Everything else is dropped.
_XML_INVALID = re.compile("[^\t\n\r -퟿-�\U00010000-\U0010ffff]")


def format_date(mask: str, start: str | None, end: str | None, ongoing: bool) -> str:
    """Fill the date mask(s) of one slot. The mask has one or two tokens, such as `XXXX-XX`
    or `XXXX-XX - XXXX-XX`."""
    tokens = _MASK_TOKEN.findall(mask)
    if not tokens:
        raise ValueError(f"No date mask in {mask!r}")
    if len(tokens) == 1:
        return _format_range(tokens[0], start, end, ongoing)
    # Two tokens: the template keeps its own separator, and the text around the masks.
    first = _cut(start, tokens[0])
    last = _PRESENT if ongoing else _cut(end, tokens[1])
    if last:
        values = iter([first, last])
        return _MASK_TOKEN.sub(lambda _: next(values, ""), mask)
    # No end: the start alone, with no separator left over.
    matches = list(_MASK_TOKEN.finditer(mask))
    return f"{mask[: matches[0].start()]}{first}{mask[matches[-1].end() :]}"


def _format_range(token: str, start: str | None, end: str | None, ongoing: bool) -> str:
    first = _cut(start, token)
    if not first:
        return ""
    if ongoing:
        return f"{first}{_RANGE_DASH}{_PRESENT}"
    last = _cut(end, token)
    if last and last != first:
        return f"{first}{_RANGE_DASH}{last}"
    return first


def _cut(value: str | None, token: str) -> str:
    """The date cut to the token's granularity, or "" when it is not a date. A month token
    with a year-only date gives the year alone."""
    match = _PARTIAL_DATE.fullmatch(value or "")
    if not match:
        return ""
    year, month = match.groups()
    if token == "XXXX-XX" and month:
        return f"{year}-{month}"
    return year


def _cap(text: str) -> str:
    """The text, or when it is longer than MAX_TEXT_LENGTH its start cut after a whole word and
    ended with "…". The result is never longer than MAX_TEXT_LENGTH."""
    if len(text) <= MAX_TEXT_LENGTH:
        return text
    cut = text[: MAX_TEXT_LENGTH - len(_CUT_MARK)]
    if not text[len(cut)].isspace():  # the cut is inside a word: drop its start too
        space = max(cut.rfind(" "), cut.rfind("\n"))
        cut = cut[:space] if space > 0 else cut
    return f"{cut.rstrip()}{_CUT_MARK}"


def text_lines(value: str) -> list[str]:
    """The lines of a value: invalid XML characters dropped, tabs as spaces, each line trimmed,
    a bullet at its start removed, empty lines left out, and the whole capped (see `_cap`)."""
    cleaned = _XML_INVALID.sub("", value).replace("\t", " ")
    lines = (_BULLET.sub("", line.strip(), count=1).strip() for line in cleaned.splitlines())
    return _cap("\n".join(line for line in lines if line)).splitlines()


def join_lines(lines: list[str]) -> str:
    """The lines as one line: a space after a sentence end (". ; : ! ?"), ", " after anything
    else. Capped at MAX_TEXT_LENGTH, like `text_lines`."""
    text = ""
    for line in lines:
        text += line if not text else (" " if text[-1] in ".;:!?" else ", ") + line
    return _cap(text)


def format_text(value: str) -> str:
    """The value as one line of plain text, for a slot that cannot take several paragraphs."""
    return join_lines(text_lines(value))
