"""Checks a template map against the outline it was made from.

Every error is a `MapError(code, block_id, message)`. Messages name block ids and snake_case keys
only, never template text, so they can be logged and sent back to the model on the retry.
"""

import re
from dataclasses import dataclass

from pydantic import ValidationError

from reports_core.template.outline import Block, Outline
from reports_core.template.template_map import BlockEntry, Field, Group, Slot, TemplateMap

_NAME = re.compile(r"[a-z][a-z0-9_]*")
_MASK = re.compile(r"XXXX(-XX)?")
_YEAR_MASK = re.compile(r"XXXX(?!-XX)")
_MAX_PARSE_ERRORS = 5
Span = tuple[int, int]  # a start and an end: of blocks, or of characters in a run
_RESERVED_KEYS = {"is_cv", "candidate_count"}  # the extraction schema's own root properties


@dataclass(frozen=True)
class MapError:
    code: str
    block_id: str | None
    message: str
    # A fixed tag saying why, for diagnosis. Never template text, so it can be pasted anywhere.
    reason: str | None = None


def _name(value: str) -> str:
    """A model-written id or key is echoed only when it looks like one."""
    return value if _NAME.fullmatch(value) else "<invalid>"


def parse_map(raw: str) -> tuple[TemplateMap | None, list[MapError]]:
    try:
        return TemplateMap.model_validate_json(raw), []
    except ValidationError as exc:
        errors = []
        for item in exc.errors()[:_MAX_PARSE_ERRORS]:
            where = ".".join(
                str(part) if isinstance(part, int) else _name(str(part)) for part in item["loc"]
            )
            errors.append(MapError("parse_error", None, f"{where or 'root'}: {item['type']}"))
        return None, errors


def fit_spans(m: TemplateMap, outline: Outline) -> TemplateMap:
    """Sets each group's first..last to the hull of its variants.

    The span only has to bound the variants, so deriving it removes a way for the model to be
    wrong (a span that misses a variant, or swallows a parent's lines). A group whose variants
    cannot be placed is left as it is, for `validate_map` to report.
    """
    index = {b.id: i for i, b in enumerate(outline.blocks)}
    ids = [b.id for b in outline.blocks]
    groups = []
    for g in m.groups:
        ends = [(v.first, v.last) for v in g.variants]
        usable = bool(ends) and all(
            a in index
            and b in index
            and index[a] <= index[b]
            and outline.blocks[index[a]].part == outline.blocks[index[b]].part
            for a, b in ends
        )
        parts = {outline.blocks[index[a]].part for a, _ in ends} if usable else set()
        if usable and len(parts) == 1:
            first = ids[min(index[a] for a, _ in ends)]
            last = ids[max(index[b] for _, b in ends)]
            g = g.model_copy(update={"first": first, "last": last})
        groups.append(g)
    return m.model_copy(update={"groups": groups})


def fit_sort_by(m: TemplateMap) -> TemplateMap:
    """Repairs a group's `sort_by` when it names a field that is not a date of the group's own
    scope, such as the parent's date on a nested group (H3-2). With exactly one date field of its
    own the group sorts by that; with none it sorts by null. With two or more, or an unknown
    field, the group is left as it is, for `validate_map` to report."""
    fields = {f.key: f for f in m.fields}
    groups = []
    for g in m.groups:
        named = fields.get(g.sort_by) if g.sort_by is not None else None
        if named is not None and (named.scope != g.key or named.type == "text"):
            own = [f.key for f in m.fields if f.scope == g.key and f.type != "text"]
            if len(own) <= 1:
                g = g.model_copy(update={"sort_by": own[0] if own else None})
        groups.append(g)
    return m.model_copy(update={"groups": groups})


def _text_left_after(slot: Slot, slots: list[Slot], block: Block) -> list[int]:
    """The runs with words that an after-tab slot would leave behind its value: the ones after
    the tab's run, with no slot of their own. Word starts a new run where the format changes, so
    in "Employer:<tab>Name of company" a bold placeholder is not in the tab's run."""
    own = {other.run for other in slots}
    return [
        i
        for i, run in enumerate(block.runs)
        if i > slot.run and i not in own and run.bindable and any(c.isalnum() for c in run.text)
    ]


def fit_after_tab_slots(m: TemplateMap, outline: Outline) -> TemplateMap:
    """Points an after-tab slot at the template's text behind the tab, when that text is exactly
    one run. The value then replaces it and takes its format, where it would have been written in
    front of it. Text in several runs is left as it is, for `validate_map` to report."""
    by_id = {b.id: b for b in outline.blocks}

    def fit(slot: Slot, entry: BlockEntry) -> Slot:
        block = by_id.get(entry.id)
        if slot.placeholder is not None or block is None or not 0 <= slot.run < len(block.runs):
            return slot
        _, tab, beside = block.runs[slot.run].text.rpartition("\t")
        left = _text_left_after(slot, entry.slots, block)
        if not tab or beside.strip() or len(left) != 1:
            return slot
        return slot.model_copy(update={"run": left[0], "placeholder": block.runs[left[0]].text})

    blocks = [e.model_copy(update={"slots": [fit(slot, e) for slot in e.slots]}) for e in m.blocks]
    return m.model_copy(update={"blocks": blocks})


def _row_shape(entry: BlockEntry, block: Block) -> tuple[list[str], str]:
    """What two example rows of one list have in common: their fields and the text around them."""
    texts = [run.text for run in block.runs]
    for slot in entry.slots:
        if not 0 <= slot.run < len(texts):
            continue
        text = texts[slot.run]
        if slot.placeholder is None:
            texts[slot.run] = text[: text.rfind("\t") + 1]
        else:
            texts[slot.run] = text.replace(slot.placeholder, "", 1)
    return sorted(slot.field for slot in entry.slots), " ".join("".join(texts).split())


def fit_repeated_rows(m: TemplateMap, outline: Outline) -> TemplateMap:
    """Makes the extra example rows of an item samples, so rendering drops them.

    A template often shows a list as two or three equal rows. The first is the pattern. When the
    model takes them all as one item, every entry of a report is written two or three times. Two
    rows are equal when they are in the same variant, with the same fields and the same text
    around them.
    """
    index = {b.id: i for i, b in enumerate(outline.blocks)}
    variants = [
        (index[v.first], index[v.last])
        for g in m.groups
        for v in g.variants
        if v.first in index and v.last in index
    ]
    seen: list[tuple[Span, tuple[list[str], str]]] = []
    repeated: set[str] = set()
    for entry in sorted((e for e in m.blocks if e.id in index), key=lambda e: index[e.id]):
        i = index[entry.id]
        around = [(lo, hi) for lo, hi in variants if lo <= i <= hi]
        if entry.role != "line" or not around:
            continue
        # The smallest variant around the row: a row of a nested group belongs to that group.
        row = (min(around, key=lambda v: v[1] - v[0]), _row_shape(entry, outline.blocks[i]))
        if row in seen:
            repeated.add(entry.id)
        seen.append(row)
    blocks = [
        e.model_copy(update={"role": "sample", "slots": []}) if e.id in repeated else e
        for e in m.blocks
    ]
    return m.model_copy(update={"blocks": blocks})


def _overlaps(start: int, length: int, taken: dict[int, list[Span]], run: int) -> bool:
    end = start + length
    return any(start < e and s < end for s, e in taken.get(run, []))


def _container(block: Block) -> str:
    """The element that holds the paragraph: the body, or one table cell."""
    return block.path.rsplit("/", 1)[0]


class _Check:
    def __init__(self, m: TemplateMap, outline: Outline) -> None:
        self.m = m
        self.blocks = {b.id: b for b in outline.blocks}
        self.index = {b.id: i for i, b in enumerate(outline.blocks)}
        self.outline = outline
        self.errors: list[MapError] = []
        self.fields: dict[str, Field] = {}
        for f in m.fields:
            self.fields.setdefault(f.key, f)
        self.groups: dict[str, Group] = {}
        for g in m.groups:
            self.groups.setdefault(g.key, g)
        self.spans: dict[str, Span] = {}  # only groups whose span is valid

    def add(
        self, code: str, message: str, block_id: str | None = None, reason: str | None = None
    ) -> None:
        self.errors.append(MapError(code, block_id, message, reason))

    def span(self, first: str, last: str) -> Span | None:
        """The index range of two ids, or None if unknown, reversed, or across parts or containers.

        Both ends must sit in the same container, so rendering can repeat the paragraphs between
        them as one run of siblings.
        """
        if first not in self.index or last not in self.index:
            return None
        lo, hi = self.index[first], self.index[last]
        a, b = self.blocks[first], self.blocks[last]
        if lo > hi or a.part != b.part or _container(a) != _container(b):
            return None
        return lo, hi

    # --- blocks and slots ---

    def check_blocks(self) -> None:
        seen: set[str] = set()
        for entry in self.m.blocks:
            name = _name(entry.id)
            if entry.id not in self.index:
                self.add("unknown_block", f"Block {name} is not in the outline.")
                continue
            if entry.id in seen:
                self.add("duplicate_block", f"Block {name} is listed twice.", entry.id)
                continue
            seen.add(entry.id)
            if entry.role != "line" and entry.slots:
                self.add("slot_on_non_line", f"Block {name} has slots but is not a line.", entry.id)
            if entry.role == "line" and not entry.slots:
                self.add("line_without_slots", f"Line {name} has no slots.", entry.id)
            if "unsupported" in self.blocks[entry.id].hints and entry.role != "static":
                self.add("unsupported_not_static", f"Block {name} must be static.", entry.id)
            taken = self.check_slots(entry.id, entry.slots)
            if entry.role == "line":
                self.check_coverage(entry.id, taken)
        for block in self.outline.blocks:
            if not block.is_empty and block.id not in seen:
                self.add("unclassified_block", f"Block {block.id} is not classified.", block.id)

    def check_slots(self, block_id: str, slots: list[Slot]) -> dict[int, list[Span]]:
        """Checks each slot and returns, per run, the character ranges the valid slots replace."""
        block = self.blocks[block_id]
        taken: dict[int, list[Span]] = {}  # per run: the character ranges slots replace
        for slot in slots:
            field = self.fields.get(slot.field)
            if field is None:
                self.add("unknown_field", f"Block {block_id} uses an unknown field.", block_id)
            if not 0 <= slot.run < len(block.runs) or not block.runs[slot.run].bindable:
                self.add("bad_run", f"Block {block_id} slot run is not bindable.", block_id)
                continue
            text = block.runs[slot.run].text
            if slot.placeholder is None:
                if "\t" not in text:
                    self.add(
                        "no_tab_for_slot",
                        f"Block {block_id}: this run has no tab, so use the run's exact text "
                        "as the placeholder (null is only for a run with a tab).",
                        block_id,
                    )
                    continue
                last_tab_run = max(i for i, run in enumerate(block.runs) if "\t" in run.text)
                if slot.run != last_tab_run:
                    self.add(
                        "no_tab_for_slot",
                        f"Block {block_id}: null puts the value after the block's last tab, which "
                        f"is in run {last_tab_run}, so the slot must name that run.",
                        block_id,
                        reason="tab_not_last",
                    )
                    continue
                if _text_left_after(slot, slots, block):
                    self.add(
                        "text_after_slot",
                        f"Block {block_id}: null leaves the text of the runs after the tab's run "
                        "in the report. For a value there, name its run and use the run's exact "
                        "text as the placeholder.",
                        block_id,
                    )
                start = text.rindex("\t")  # the tab itself counts, so two such slots overlap
                end = len(text)
                target = text[start + 1 :]
            elif not slot.placeholder or slot.placeholder not in text:
                self.add("placeholder_not_in_run", f"Block {block_id} placeholder.", block_id)
                continue
            else:
                # Each slot takes the first occurrence that no earlier slot on this run has taken,
                # so a placeholder written twice in a run needs two slots.
                start = text.find(slot.placeholder)
                while start != -1 and _overlaps(start, len(slot.placeholder), taken, slot.run):
                    start = text.find(slot.placeholder, start + 1)
                end = start + len(slot.placeholder)
                target = slot.placeholder
            if start == -1 or _overlaps(start, end - start, taken, slot.run):
                self.add(
                    "overlapping_slots",
                    f"Block {block_id}: two slots replace the same text of run {slot.run}. A "
                    "placeholder fills one occurrence per slot; null fills only the text after "
                    "the last tab, so text before the tab needs its exact text as placeholder.",
                    block_id,
                )
                continue
            taken.setdefault(slot.run, []).append((start, end))
            if field is not None:
                self.check_mask(block_id, field, target)
                self.check_scope(block_id, field)
                self.check_own_date(block_id, field)
        return taken

    def check_coverage(self, block_id: str, taken: dict[int, list[Span]]) -> None:
        """A line leaves nothing to fill by hand: every mask has a slot, and a line that ends in a
        tab (a list row such as "XXXX<tab>", or "Label:<tab>") has a value after it."""
        block = self.blocks[block_id]
        for i, run in enumerate(block.runs):
            ranges = taken.get(i, [])
            masks = _MASK.finditer(run.text) if run.bindable else iter(())
            if any(not any(s <= m.start() and m.end() <= e for s, e in ranges) for m in masks):
                self.add(
                    "unfilled_mask",
                    f"Block {block_id}: every XXXX or XXXX-XX mask needs a slot with a date field.",
                    block_id,
                )
                break
        tab_runs = [i for i, run in enumerate(block.runs) if "\t" in run.text]
        text = "".join(run.text for run in block.runs)
        if tab_runs and not text.rsplit("\t", 1)[1].strip():
            last = tab_runs[-1]
            tab = block.runs[last].text.rindex("\t")
            if not any(s == tab for s, _ in taken.get(last, [])):
                self.add(
                    "missing_after_tab_slot",
                    f"Block {block_id} ends in a tab: add a slot with placeholder null on run "
                    f"{last} for the value after it (a list row XXXX<tab> needs two slots).",
                    block_id,
                )

    def check_mask(self, block_id: str, field: Field, target: str) -> None:
        """A mask in the template must match the field type. No mask means no constraint."""
        if not _MASK.search(target):
            return
        if field.type == "date_year":
            ok = bool(_YEAR_MASK.search(target))
        elif field.type == "date_year_month":
            ok = "XXXX-XX" in target
        else:
            ok = False
        if not ok:
            self.add(
                "date_mask_mismatch",
                f"Block {block_id}: a mask needs a date field (XXXX: date_year, XXXX-XX: "
                "date_year_month); a range such as XXXX-XX - XXXX-XX is one date field.",
                block_id,
            )

    def scopes_at(self, i: int) -> tuple[bool, set[str]]:
        """Whether block `i` is inside any group, and which group keys a field may use there."""
        inside, keys = False, set[str]()
        for key, (lo, hi) in self.spans.items():
            if not lo <= i <= hi:
                continue
            inside = True
            keys.add(key)
            for v in self.groups[key].variants:
                vs = self.span(v.first, v.last)
                if v.rule == "single_child" and vs and vs[0] <= i <= vs[1]:
                    keys |= {g.key for g in self.m.groups if g.parent == key}
        return inside, keys

    def check_own_date(self, block_id: str, field: Field) -> None:
        """A row of a nested group shows its own dates. With a date of the group around it, every
        position of a company would show the dates of the whole time there."""
        if field.type == "text" or field.scope is None:
            return
        i = self.index[block_id]
        for key, group in self.groups.items():
            if group.parent == field.scope and key in self.spans and self._in(key, i):
                self.add(
                    "parent_date_in_child",
                    f"Block {block_id} is a row of group {_name(key)}, but its date field "
                    f"{_name(field.key)} belongs to the group around it. Give {_name(key)} a date "
                    "field of its own and use it here.",
                    block_id,
                )

    def check_scope(self, block_id: str, field: Field) -> None:
        inside, keys = self.scopes_at(self.index[block_id])
        if field.scope is None:
            reason = "root_field_inside_group" if inside else None
        elif field.scope not in self.spans:
            reason = "scope_group_unknown"
        else:
            reason = None if field.scope in keys else "block_outside_scope_span"
        if reason:
            self.add(
                "field_out_of_scope",
                f"Field {_name(field.key)} is used in {block_id}, outside its scope group's span.",
                block_id,
                reason,
            )

    # --- fields ---

    def check_fields(self) -> None:
        used = {slot.field for entry in self.m.blocks for slot in entry.slots}
        seen: set[str] = set()
        for f in self.m.fields:
            name = _name(f.key)
            if not _NAME.fullmatch(f.key):
                self.add("bad_key", "A field key is not snake_case.")
            elif f.key in _RESERVED_KEYS:
                self.add("bad_key", f"Key {name} is reserved.", reason="reserved_key")
            if f.key in seen or f.key in self.groups:
                self.add("duplicate_field", f"Key {name} is not unique.")
            seen.add(f.key)
            if f.key not in used:
                self.add("unused_field", f"Field {name} has no slot.")
            if f.source != "cv" and f.scope is not None:
                self.add("non_cv_in_group", f"Field {name} is not from the CV but is in a group.")

    # --- groups ---

    def check_groups(self) -> None:
        seen: set[str] = set()
        for g in self.m.groups:
            name = _name(g.key)
            if not _NAME.fullmatch(g.key):
                self.add("bad_key", "A group key is not snake_case.")
            elif g.key in _RESERVED_KEYS:
                self.add("bad_key", f"Key {name} is reserved.", reason="reserved_key")
            if g.key in seen:
                self.add(
                    "duplicate_field", f"Key {name} is not unique.", reason="duplicate_group_key"
                )
            seen.add(g.key)
            span = self.span(g.first, g.last)
            if span is None:
                self.add("bad_group_span", f"Group {name} has a bad span.")
            elif self.blocks[g.first].part != "document":
                self.add(
                    "bad_group_span",
                    f"Group {name} must be in the document body, not a header or footer.",
                    reason="group_outside_document",
                )
            elif g.parent == g.key or (g.parent is not None and g.parent not in self.groups):
                self.add("bad_group_span", f"Group {name} has a bad parent.")
            else:
                self.spans.setdefault(g.key, span)
            if g.heading is not None:
                entry = next((e for e in self.m.blocks if e.id == g.heading), None)
                if g.heading not in self.index or (entry and entry.role != "static"):
                    self.add("bad_heading", f"Group {name} has a bad heading.")
                elif span is not None and not self.heading_next_to(g.heading, span[0]):
                    self.add(
                        "bad_heading",
                        f"Group {name}: the heading must be the block just before the group "
                        "(only empty blocks or instructions between) or its first block.",
                        reason="heading_not_next_to_span",
                    )
            if g.sort_by is not None and g.sort_by not in self.fields:
                self.add("unknown_target", f"Group {name} sorts by an unknown field.")
            elif g.sort_by is not None:
                sort_field = self.fields[g.sort_by]
                if sort_field.scope != g.key or sort_field.type == "text":
                    self.add(
                        "unknown_target",
                        f"Group {name} must sort by a date field of its own scope, or by null.",
                        reason="sort_by_not_own_date",
                    )
        for g in self.m.groups:
            if g.key in self.spans:
                self.check_variants(g)
                self.check_nesting(g)
        self.check_stray()

    def heading_next_to(self, heading: str, start: int) -> bool:
        """The heading opens the span, or only empty blocks and instructions lie before it."""
        h = self.index[heading]
        if h >= start:
            return h == start
        roles = {e.id: e.role for e in self.m.blocks}
        between = self.outline.blocks[h + 1 : start]
        return all(b.is_empty or roles.get(b.id) == "instruction" for b in between)

    def variant_spans(self, g: Group) -> list[Span | None]:
        lo, hi = self.spans[g.key]
        return [
            vs if (vs := self.span(v.first, v.last)) and lo <= vs[0] and vs[1] <= hi else None
            for v in g.variants
        ]

    def check_variants(self, g: Group) -> None:
        name = _name(g.key)
        rules = [v.rule for v in g.variants]
        children = [c for c in self.m.groups if c.parent == g.key]
        problems: list[tuple[str, str]] = []  # (reason tag, message)
        if rules.count("default") != 1:
            problems.append(("no_single_default", "needs exactly one default variant"))
        if rules.count("single_child") > 1 or (rules.count("single_child") and len(children) != 1):
            problems.append(
                ("single_child_needs_one_child", "single_child needs exactly one child group")
            )
        end = -1
        for vs in self.variant_spans(g):
            if vs is None:
                problems.append(
                    ("variant_unusable", "has a variant that is unknown or outside first..last")
                )
                break
            if vs[0] <= end:
                problems.append(
                    ("variant_overlap_or_order", "has variants that overlap or are out of order")
                )
                break
            end = vs[1]
        for reason, problem in problems:
            self.add("bad_variants", f"Group {name} {problem}.", reason=reason)

    def check_nesting(self, g: Group) -> None:
        name = _name(g.key)
        lo, hi = self.spans[g.key]
        for other in self.m.groups:
            if other is g or other.parent != g.parent or other.key not in self.spans:
                continue
            olo, ohi = self.spans[other.key]
            if other.key > g.key and lo <= ohi and olo <= hi:
                self.add(
                    "overlapping_groups",
                    f"Groups {name} and {_name(other.key)} overlap: sibling groups must not "
                    "share blocks.",
                    reason="sibling_overlap",
                )
        if g.parent is not None and g.parent in self.spans:
            plo, phi = self.spans[g.parent]
            parent = self.groups[g.parent]
            # The child repeats inside the parent's default layout; single_child has no child.
            inside = any(
                v.rule == "default" and vs and vs[0] <= lo and hi <= vs[1]
                for v, vs in zip(parent.variants, self.variant_spans(parent), strict=True)
            )
            if not inside or (lo, hi) == (plo, phi):
                self.add(
                    "overlapping_groups",
                    f"Group {name} must lie inside the default variant of its parent and be "
                    "smaller than the parent: make first..last cover only its own item rows, not "
                    "the parent's lines or the alternative layouts.",
                    reason="child_not_in_default_variant",
                )

    def check_stray(self) -> None:
        for entry in self.m.blocks:
            if entry.id not in self.index:
                continue
            i = self.index[entry.id]
            containing = [g for g in self.m.groups if g.key in self.spans and self._in(g.key, i)]
            if entry.role in ("sample", "instruction"):
                continue
            for g in containing:
                in_variant = any(vs and vs[0] <= i <= vs[1] for vs in self.variant_spans(g))
                if g.heading != entry.id and not in_variant:
                    self.add(
                        "stray_block",
                        f"Block {entry.id} is inside the span of group {_name(g.key)} but "
                        "outside its variants: shrink the group's first..last so it does not "
                        "cover this block, or make the block a sample or instruction.",
                        entry.id,
                    )
                    break

    def _in(self, key: str, i: int) -> bool:
        lo, hi = self.spans[key]
        return lo <= i <= hi

    def check_targets(self) -> None:
        targets = set(self.fields) | set(self.groups)
        for entry in self.m.blocks:
            if entry.role == "instruction" and entry.applies_to not in (None, *targets):
                self.add("unknown_target", f"Instruction {_name(entry.id)} target.", entry.id)


def validate_map(m: TemplateMap, outline: Outline) -> list[MapError]:
    """Pipeline step 3 of 6, validate (code only, no model). Called from `classify`.

    Input: the model's map, already parsed and repaired by the `fit_` functions, and the
    outline it was made from. Output: the list of `MapError`s. An empty list means valid.
    """
    check = _Check(m, outline)
    check.check_groups()  # first: slots need the group spans for scope checks
    check.check_blocks()
    check.check_fields()
    check.check_targets()
    return check.errors
