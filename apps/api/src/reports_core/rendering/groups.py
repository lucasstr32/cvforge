"""Fill the blocks of a template: plain lines, and groups repeated once per item.

Everything that ends up in the document is a copy; the prototype paragraphs are only read. Each
unit (a plain block, or a whole group with its heading) is replaced in place by its copies. The
rules are in docs/architecture.md, "Groups".
"""

import copy
import itertools
from collections.abc import Iterator
from typing import Any

from lxml import etree

from reports_core.rendering.errors import RenderError
from reports_core.rendering.fill import (
    apply_line,
    mark_paragraph,
    mark_slots,
    remove_paragraph,
)
from reports_core.rendering.values import RenderValues, resolve
from reports_core.template.template_map import BlockEntry, Group, TemplateMap


class _Renderer:
    def __init__(
        self,
        tmap: TemplateMap,
        elements: dict[str, etree._Element],
        values: RenderValues,
        first_mark: int | None = None,
    ) -> None:
        # Ids for the element bookmarks, or None when the output is not marked.
        self.marks: Iterator[int] | None = (
            None if first_mark is None else itertools.count(first_mark)
        )
        self.elements = elements
        self.values = values
        self.order = list(elements)  # document order
        self.position = {block_id: i for i, block_id in enumerate(self.order)}
        self.entries = {entry.id: entry for entry in tmap.blocks}
        self.fields = {f.key: f for f in tmap.fields}
        self.groups = tmap.groups
        self.dropped: list[etree._Element] = []  # lines to take out once everything is placed

    # --- positions ---

    def _index(self, block_id: str) -> int:
        if block_id not in self.position:
            raise RenderError("map_mismatch", f"{block_id}: unknown_block")
        return self.position[block_id]

    def _range(self, g: Group) -> tuple[int, int]:
        """First and last index of the group with its heading, when the heading sits before it."""
        lo = self._index(g.first)
        if g.heading is not None:
            lo = min(lo, self._index(g.heading))
        return lo, self._index(g.last)

    # --- emitting copies ---

    def block(self, block_id: str, item: dict[str, Any], blank: bool) -> list[etree._Element]:
        entry = self.entries.get(block_id)
        if entry is None:  # an empty paragraph the map leaves out: copied as it is
            return [copy.deepcopy(self.elements[block_id])]
        if entry.role in ("instruction", "sample"):
            return []
        clone = copy.deepcopy(self.elements[block_id])
        if entry.role == "line":
            try:
                kept = self._fill(clone, entry, item, blank)
            except RenderError as exc:
                raise RenderError(exc.code, f"{block_id}: {exc.detail}") from None
            if not kept:
                self.dropped.append(clone)
            elif self.marks is not None:
                mark_slots(clone, entry, self.marks)
        return [clone]

    def _fill(
        self, p: etree._Element, entry: BlockEntry, item: dict[str, Any], blank: bool
    ) -> bool:
        return apply_line(p, entry, self.fields, item, self.values, blank)

    def blocks(
        self, ids: list[str], parent: str | None, item: dict[str, Any], blank: bool = False
    ) -> list[etree._Element]:
        """Copies for these blocks. A group of this level that starts here takes its own range."""
        starts = {self._range(g)[0]: g for g in self.groups if g.parent == parent}
        out: list[etree._Element] = []
        i = 0
        while i < len(ids):
            group = starts.get(self._index(ids[i]))
            if group is None:
                out += self.block(ids[i], item, blank)
                i += 1
            else:
                out += self.group(group, item)
                i = ids.index(group.last) + 1
        return out

    def group(self, g: Group, item: dict[str, Any]) -> list[etree._Element]:
        lo, _ = self._range(g)
        first = self._index(g.first)
        prelude = self.order[lo:first] if lo < first else []
        if g.heading is not None and lo == first:
            prelude = [g.heading]
        emitted = {block_id: self.block(block_id, item, False) for block_id in prelude}
        out = [e for copies in emitted.values() for e in copies]
        items = self._items(g, item)
        default = next(v for v in g.variants if v.rule == "default")
        if not items:
            if g.when_empty == "remove_section":
                return []
            out += self._rows(g, default.first, default.last, {}, blank=True)
        else:
            # Every item uses the default layout, the company line with its children below it.
            # The single_child variant stays in the map but is not used.
            for entry in items:
                out += self._rows(g, default.first, default.last, {**item, **entry})
        self._mark_group(g, out, emitted.get(g.heading or ""))
        return out

    def _mark_group(
        self, g: Group, out: list[etree._Element], heading: list[etree._Element] | None
    ) -> None:
        """Bookmarks the heading, or the first paragraph that stays when there is no heading."""
        if self.marks is None:
            return
        if heading:
            target: etree._Element | None = heading[0]
        else:
            target = next((p for p in out if p not in self.dropped), None)
        if target is not None:
            mark_paragraph(target, g.key, self.marks)

    def _rows(
        self, g: Group, first: str, last: str, item: dict[str, Any], blank: bool = False
    ) -> list[etree._Element]:
        ids = [
            block_id
            for block_id in self.order[self._index(first) : self._index(last) + 1]
            if block_id != g.heading  # the heading is rendered once, with the prelude
        ]
        return self.blocks(ids, g.key, item, blank)

    # --- items ---

    def _items_of(self, g: Group | None, item: dict[str, Any]) -> list[dict[str, Any]]:
        raw = item.get(g.key) if g is not None else None
        return [entry for entry in raw if isinstance(entry, dict)] if isinstance(raw, list) else []

    def _items(self, g: Group, item: dict[str, Any]) -> list[dict[str, Any]]:
        items = self._items_of(g, item)
        if g.sort_by is None or g.sort == "as_in_cv":
            return items
        sort_field = self.fields[g.sort_by]
        dated: list[tuple[Any, dict[str, Any]]] = []
        undated: list[tuple[Any, dict[str, Any]]] = []
        newest = g.sort == "newest_first"
        for entry in items:
            status, found = resolve(sort_field, entry, self.values)
            if status == "found":
                dated.append((_newest_key(found) if newest else found["start"], entry))
            else:
                undated.append(("", entry))
        dated.sort(key=lambda pair: pair[0], reverse=newest)  # stable both ways
        return [entry for _, entry in dated + undated]


def _newest_key(date: dict[str, Any]) -> tuple[bool, str, str]:
    """Sort key for newest first: ongoing items, then the latest end, then the latest start.
    Of two overlapping items, the one that ended later comes first. An item with a single date
    counts that date as its end. A year alone means the end of that year as an end date."""
    start = date["start"]
    return (
        bool(date["ongoing"]),
        _pad(date["end"] or start, "12"),
        _pad(start, "01"),
    )


def _pad(date: str, month: str) -> str:
    """'2020' becomes '2020-<month>', so a year and a year-month compare as plain text."""
    return date if "-" in date else f"{date}-{month}"


def _place(units: list[tuple[list[etree._Element], list[etree._Element]]]) -> None:
    """Puts each unit's copies where its prototypes were, then removes the prototypes."""
    for originals, copies in units:
        parent = originals[0].getparent()
        if parent is None or any(o.getparent() is not parent for o in originals):
            raise RenderError("unsupported_group_content")
        at = parent.index(originals[0])
        for offset, new in enumerate(copies):
            parent.insert(at + offset, new)
        for old in originals:
            parent.remove(old)


def render_blocks(
    tmap: TemplateMap,
    elements: dict[str, etree._Element],
    values: RenderValues,
    first_mark: int | None = None,
) -> None:
    """Fills the whole template in place. `elements` maps block id to paragraph, in document
    order, as `Outline.elements` does. With `first_mark`, element bookmarks are added, numbered
    from that id (see `fill.mark_slots`)."""
    r = _Renderer(tmap, elements, values, first_mark)
    top = {r._range(g)[0]: g for g in r.groups if g.parent is None}
    units: list[tuple[list[etree._Element], list[etree._Element]]] = []
    i = 0
    while i < len(r.order):
        group = top.get(i)
        end = r._range(group)[1] if group else i
        ids = r.order[i : end + 1]
        units.append(([elements[b] for b in ids], r.blocks(ids, None, values.cv)))
        i = end + 1
    _place(units)
    for p in r.dropped:
        remove_paragraph(p)
