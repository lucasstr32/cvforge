"""Fill the slots of one paragraph, or take the paragraph out.

Text is always set through lxml, so it is escaped and can never become markup. A slot's value goes
into the run it names, so the run's `rPr` is not touched. The rules are in
docs/architecture.md, "Filling one paragraph".
"""

import copy
from collections.abc import Iterator
from typing import Any

from lxml import etree

from reports_core.rendering.decide import decide_line, keep_line
from reports_core.rendering.errors import RenderError
from reports_core.rendering.format import text_lines
from reports_core.rendering.values import RenderValues, resolve, slot_text
from reports_core.template.outline import paragraph_runs, run_text
from reports_core.template.runs import XML_SPACE, W
from reports_core.template.template_map import BlockEntry, Field, Slot

_P, _PPR, _SECT, _TC = (f"{{{W}}}{name}" for name in ("p", "pPr", "sectPr", "tc"))
_R, _RPR = f"{{{W}}}r", f"{{{W}}}rPr"
# Things that show something in a paragraph without being text: a value before them is not last.
_NOT_TEXT_CONTENT = tuple(
    f"{{{W}}}{name}"
    for name in ("fldChar", "instrText", "fldSimple", "drawing", "pict", "object", "sym")
)
_T, _TAB = f"{{{W}}}t", f"{{{W}}}tab"
_BOOKMARK_START, _BOOKMARK_END = f"{{{W}}}bookmarkStart", f"{{{W}}}bookmarkEnd"

Range = tuple[int, int, int]  # run index, start, end


def _locate(p: etree._Element, slots: list[Slot]) -> tuple[list[etree._Element], list[Range]]:
    """The runs of the paragraph and the character range each slot replaces. This is the rule the
    validator applies: a placeholder takes its first occurrence that no earlier slot took, and a
    null placeholder takes the text after the last tab of its run."""
    runs = [run for run, _ in paragraph_runs(p)]
    taken: list[Range] = []
    for slot in slots:
        if not 0 <= slot.run < len(runs):
            raise RenderError("map_mismatch", "slot_run_out_of_range")
        text = run_text(runs[slot.run])
        if slot.placeholder is None:
            start, end = text.rfind("\t") + 1, len(text)
            if start == 0:
                raise RenderError("map_mismatch", "no_tab_in_run")
        else:
            start = text.find(slot.placeholder) if slot.placeholder else -1
            while start != -1 and _is_taken(taken, slot.run, start, start + len(slot.placeholder)):
                start = text.find(slot.placeholder, start + 1)
            if start == -1:
                raise RenderError("map_mismatch", "placeholder_not_found")
            end = start + len(slot.placeholder)
        taken.append((slot.run, start, end))
    return runs, taken


def _is_taken(taken: list[Range], run: int, start: int, end: int) -> bool:
    return any(r == run and start < e and s < end for r, s, e in taken)


def _set_run_text(run: etree._Element, text: str) -> None:
    """Rewrites the run's text. Its `rPr` and any other child stay."""
    for child in list(run):
        if child.tag in (_T, _TAB):
            run.remove(child)
    for index, part in enumerate(text.split("\t")):
        if index:
            etree.SubElement(run, _TAB)
        if part:
            t = etree.SubElement(run, _T)
            t.text = part
            t.set(XML_SPACE, "preserve")  # safe for any text, and needed for edge spaces


def fill_paragraph(p: etree._Element, slots: list[Slot], texts: list[str]) -> None:
    """Puts `texts[i]` where `slots[i]` points. A blank text removes the placeholder or mask."""
    runs, ranges = _locate(p, slots)
    edits: dict[int, list[tuple[int, int, str]]] = {}
    for (run, start, end), text in zip(ranges, texts, strict=True):
        edits.setdefault(run, []).append((start, end, text))
    for run, run_edits in edits.items():
        new_text = run_text(runs[run])
        for start, end, text in sorted(run_edits, reverse=True):  # right to left
            new_text = new_text[:start] + text + new_text[end:]
        _set_run_text(runs[run], new_text)


def remove_paragraph(p: etree._Element) -> None:
    """Takes the paragraph out. Two kinds are emptied instead, because removing them would break
    the file: one that holds a section break, and the last paragraph of a table cell."""
    parent = p.getparent()
    has_section_break = p.find(f"{_PPR}/{_SECT}") is not None
    last_in_cell = parent is not None and parent.tag == _TC and parent.findall(_P)[-1] is p
    if has_section_break or last_in_cell:
        for child in list(p):
            if child.tag != _PPR:
                p.remove(child)
    elif parent is not None:
        parent.remove(p)


def _bookmark(key: str, ids: Iterator[int]) -> list[etree._Element]:
    """An empty bookmark `el.<key>.<n>`: a start and its end, side by side. `n` is the next id,
    so names and ids are unique. Invisible in Word."""
    number = next(ids)
    attrs = {f"{{{W}}}id": str(number)}
    start = etree.Element(_BOOKMARK_START, {**attrs, f"{{{W}}}name": f"el.{key}.{number}"})
    return [start, etree.Element(_BOOKMARK_END, attrs)]


def mark_slots(p: etree._Element, entry: BlockEntry, ids: Iterator[int]) -> None:
    """Puts a bookmark before the run of each slot, so a viewer can find the field on this line.
    Called after the line is filled: filling keeps the runs."""
    runs = [run for run, _ in paragraph_runs(p)]
    for slot in entry.slots:
        for mark in _bookmark(slot.field, ids):
            runs[slot.run].addprevious(mark)


def mark_paragraph(p: etree._Element, key: str, ids: Iterator[int]) -> None:
    """Puts a bookmark for `key` in the paragraph, after its properties."""
    at = 1 if len(p) and p[0].tag == _PPR else 0
    for offset, mark in enumerate(_bookmark(key, ids)):
        p.insert(at + offset, mark)


def _edges(mask: str) -> tuple[str, str]:
    """The spaces or tab at the start and at the end of the text a slot replaces. They separate
    the value from what is next to it: without them " Company Name" would end up glued to its
    dates."""
    core = mask.strip()
    if not core:
        return "", ""
    return mask[: mask.index(core)], mask[len(mask.rstrip()) :]


def _filled(field: Field, value: dict[str, Any], mask: str) -> str:
    """The value as one line, with the edges of the text it replaces."""
    core = mask.strip()
    text = slot_text(field, value, core)
    if not core:
        return text
    before, after = _edges(mask)
    return f"{before}{text}{after}"


def _between(runs: list[etree._Element], first: Range, second: Range) -> str:
    """The template text between two slots, the first one earlier in the paragraph."""
    run, _, end = first
    next_run, start, _ = second
    if run == next_run:
        return run_text(runs[run])[end:start]
    middle = "".join(run_text(r) for r in runs[run + 1 : next_run])
    return run_text(runs[run])[end:] + middle + run_text(runs[next_run])[:start]


def _keep_apart(runs: list[etree._Element], ranges: list[Range], texts: list[str]) -> None:
    """Adds a space between two filled values whose masks touch, such as a language and its
    level: without it they would read "TamilNative"."""
    order = sorted(range(len(ranges)), key=lambda i: ranges[i])
    for first, second in zip(order, order[1:], strict=False):
        left, right = texts[first], texts[second]
        touching = not _between(runs, ranges[first], ranges[second])
        if touching and left and right and not left[-1].isspace() and not right[0].isspace():
            texts[first] = f"{left} "


def _nothing_follows(p: etree._Element, runs: list[etree._Element], slot: Range) -> bool:
    """True when the paragraph has no text, field or picture after the slot's range. Every later
    run counts, also one a slot cannot bind to, such as a field."""
    run, _, end = slot
    slot_run = runs[run]
    if run_text(slot_run)[end:].strip():
        return False
    after = False
    for el in p.iter():
        if el is slot_run:
            after = True
        elif after and slot_run not in el.iterancestors():
            has_text = el.tag == _T and (el.text or "").strip()
            if has_text or el.tag in _NOT_TEXT_CONTENT:
                return False
    return True


def _tabs_before(
    runs: list[etree._Element], ranges: list[Range], texts: list[str], index: int
) -> int:
    """How many tabs stand before the slot `index` once every slot is filled."""
    run, start, _ = ranges[index]
    before = "".join(run_text(r) for r in runs[:run]) + run_text(runs[run])[:start]
    tabs = before.count("\t")
    for other, text in zip(ranges, texts, strict=True):
        if other < ranges[index]:  # an earlier slot: its text replaces its mask
            tabs += text.count("\t") - run_text(runs[other[0]])[other[1] : other[2]].count("\t")
    return tabs


def _extra_paragraph(p: etree._Element, slot_run: etree._Element, text: str) -> etree._Element:
    """A new paragraph: the properties of `p` and one run with the formatting of `slot_run`."""
    new = etree.Element(_P, nsmap={k: v for k, v in p.nsmap.items() if k})  # prefixed only
    if (ppr := p.find(_PPR)) is not None:
        new.append(copy.deepcopy(ppr))
    run = etree.SubElement(new, _R)
    if (rpr := slot_run.find(_RPR)) is not None:
        run.append(copy.deepcopy(rpr))
    _set_run_text(run, text)
    return new


def apply_line(
    p: etree._Element,
    entry: BlockEntry,
    fields: dict[str, Field],
    item: dict[str, Any],
    values: RenderValues,
    blank: bool = False,
) -> list[etree._Element]:
    """Fills the line in place and returns its paragraphs: `p`, then one more for each extra
    point of a value with several lines. Returns none, and leaves `p` as it was, when the line
    should go: the caller drops it, because only the caller knows where it sits.
    With `blank`, every slot is emptied and the line always stays (a group's blank row).

    A value is split into paragraphs only when it is a text, it is the last slot of the paragraph,
    nothing follows it there, and the paragraph has no section break. Otherwise its lines are
    joined into one."""
    if blank:
        fill_paragraph(p, entry.slots, [""] * len(entry.slots))
        return [p]
    runs, ranges = _locate(p, entry.slots)
    resolved = [resolve(fields[slot.field], item, values) for slot in entry.slots]
    actions = [
        decide_line(status, fields[slot.field].when_missing)
        for slot, (status, _) in zip(entry.slots, resolved, strict=True)
    ]
    if not keep_line(actions):
        return []
    texts = []
    for slot, (run, start, end), (_, value), action in zip(
        entry.slots, ranges, resolved, actions, strict=True
    ):
        mask = run_text(runs[run])[start:end]
        texts.append(_filled(fields[slot.field], value, mask) if action == "fill" else "")
    _keep_apart(runs, ranges, texts)
    last = max(range(len(ranges)), key=lambda i: ranges[i])  # the slot nearest the paragraph end
    lines = _lines_to_split(p, runs, ranges[last], fields[entry.slots[last].field], resolved[last])
    if len(lines) < 2 or actions[last] != "fill":
        fill_paragraph(p, entry.slots, texts)
        return [p]
    run, start, end = ranges[last]
    before, _ = _edges(run_text(runs[run])[start:end])
    texts[last] = f"{before}{lines[0]}"
    tabs = "\t" * (_tabs_before(runs, ranges, texts, last) + before.count("\t"))  # before filling
    fill_paragraph(p, entry.slots, texts)
    return [p, *(_extra_paragraph(p, runs[run], tabs + line) for line in lines[1:])]


def _lines_to_split(
    p: etree._Element,
    runs: list[etree._Element],
    slot: Range,
    field: Field,
    resolved: tuple[Any, dict[str, Any]],
) -> list[str]:
    """The lines of a slot that may go into paragraphs of its own, or none: it must be a text,
    nothing may follow it, and the paragraph must have no section break."""
    if field.type != "text" or p.find(f"{_PPR}/{_SECT}") is not None:
        return []
    value = resolved[1].get("value")
    if not isinstance(value, str) or not _nothing_follows(p, runs, slot):
        return []
    return text_lines(value)
