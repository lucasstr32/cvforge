"""Fill the slots of one paragraph, or take the paragraph out.

Text is always set through lxml, so it is escaped and can never become markup. A slot's value goes
into the run it names, so the run's `rPr` is not touched. The rules are in
docs/architecture.md, "Filling one paragraph".
"""

from collections.abc import Iterator
from typing import Any

from lxml import etree

from reports_core.rendering.decide import decide_line, keep_line
from reports_core.rendering.errors import RenderError
from reports_core.rendering.values import RenderValues, resolve, slot_text
from reports_core.template.outline import paragraph_runs, run_text
from reports_core.template.runs import XML_SPACE, W
from reports_core.template.template_map import BlockEntry, Field, Slot

_P, _PPR, _SECT, _TC = (f"{{{W}}}{name}" for name in ("p", "pPr", "sectPr", "tc"))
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


def _filled(field: Field, value: dict[str, Any], mask: str) -> str:
    """The value, with the spaces or tab at the edges of the text it replaces. They separate it
    from what is next to it: without them " Company Name" would end up glued to its dates."""
    core = mask.strip()
    text = slot_text(field, value, core)
    if not core:
        return text
    before, after = mask[: mask.index(core)], mask[len(mask.rstrip()) :]
    return f"{before}{text}{after}"


def apply_line(
    p: etree._Element,
    entry: BlockEntry,
    fields: dict[str, Field],
    item: dict[str, Any],
    values: RenderValues,
    blank: bool = False,
) -> bool:
    """Fills the line in place and returns True, or returns False and leaves it as it was when
    the line should go. The caller drops it, because only the caller knows where it sits.
    With `blank`, every slot is emptied and the line always stays (a group's blank row)."""
    if blank:
        fill_paragraph(p, entry.slots, [""] * len(entry.slots))
        return True
    runs, ranges = _locate(p, entry.slots)
    resolved = [resolve(fields[slot.field], item, values) for slot in entry.slots]
    actions = [
        decide_line(status, fields[slot.field].when_missing)
        for slot, (status, _) in zip(entry.slots, resolved, strict=True)
    ]
    if not keep_line(actions):
        return False
    texts = []
    for slot, (run, start, end), (_, value), action in zip(
        entry.slots, ranges, resolved, actions, strict=True
    ):
        mask = run_text(runs[run])[start:end]
        texts.append(_filled(fields[slot.field], value, mask) if action == "fill" else "")
    fill_paragraph(p, entry.slots, texts)
    return True
