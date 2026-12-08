"""Turn extracted values into the text that goes into a template.

The rules are in docs/architecture.md, "Formatting".
"""

import re

MAX_TEXT_LENGTH = 1000
_RANGE_DASH = "–"  # en dash

# YYYY, YYYY-MM or YYYY-MM-DD. Anything else is not a date.
_PARTIAL_DATE = re.compile(r"(\d{4})(?:-(0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?)?")
# A mask token in the template: XXXX (year) or XXXX-XX (year and month).
_MASK_TOKEN = re.compile(r"XXXX(?:-XX)?")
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
    # Two tokens: the template keeps its own separator.
    second = "" if ongoing else _cut(end, tokens[1])
    values = iter([_cut(start, tokens[0]), second])
    return _MASK_TOKEN.sub(lambda _: next(values, ""), mask)


def _format_range(token: str, start: str | None, end: str | None, ongoing: bool) -> str:
    first = _cut(start, token)
    if not first:
        return ""
    if ongoing:  # an open range, such as "2019–"
        return f"{first}{_RANGE_DASH}"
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


def format_text(value: str) -> str:
    """One line of plain text: invalid XML characters dropped, tabs as spaces, lines joined
    with ", ", and capped at MAX_TEXT_LENGTH characters."""
    cleaned = _XML_INVALID.sub("", value).replace("\t", " ")
    lines = (line.strip() for line in cleaned.splitlines())
    return ", ".join(line for line in lines if line)[:MAX_TEXT_LENGTH]
