"""Turns a template into a compact outline of blocks that the model classifies.

A block is one paragraph (in the body, a table cell, a header or a footer). Everything here is
deterministic: the model only sees `to_prompt_text(outline)`, never the document itself.
"""

import json
import re
from dataclasses import dataclass, field

from lxml import etree

from reports_core.docx_safety import DocxPackage
from reports_core.llm.token_budget import text_tokens
from reports_core.template.runs import W, normalize_runs


def _w(name: str) -> str:
    return f"{{{W}}}{name}"


_P, _R, _T, _TAB = _w("p"), _w("r"), _w("t"), _w("tab")
_TBL, _TR, _TC, _SDT = _w("tbl"), _w("tr"), _w("tc"), _w("sdt")
_FLD_SIMPLE, _FLD_CHAR, _INSTR = _w("fldSimple"), _w("fldChar"), _w("instrText")

_MASK = re.compile(r"XXXX(-XX)?")
_BRACKETED = re.compile(r"\[[^\]]+\]")
_HINT_ORDER = [
    "mask",
    "label_tab",
    "bracketed",
    "heading_like",
    "page_break",
    "in_table",
    "has_field",
    "unsupported",
]


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    grey: bool = False
    bindable: bool = True


@dataclass(frozen=True)
class Block:
    id: str
    part: str  # "document", "header" or "footer"
    path: str  # position in the normalised part; internal, never sent to the model
    runs: list[Run]
    hints: list[str]
    repeats: str | None = None

    @property
    def is_empty(self) -> bool:
        return not any(run.text for run in self.runs)


@dataclass
class Outline:
    blocks: list[Block] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Block id -> its paragraph, in the normalised part the outline was read from. The renderer
    # changes these same elements, so its ids match the map's by construction.
    elements: dict[str, etree._Element] = field(default_factory=dict)


# --- Reading one paragraph -----------------------------------------------------------------


def _on(parent: etree._Element | None, name: str) -> bool:
    """True when `parent` has a w:<name> child that is not switched off (w:val 0 or false)."""
    if parent is None:
        return False
    el = parent.find(_w(name))
    return el is not None and el.get(_w("val"), "1") not in ("0", "false")


def _is_grey(rpr: etree._Element | None) -> bool:
    colour = None if rpr is None else rpr.find(_w("color"))
    value = "" if colour is None else colour.get(_w("val"), "")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        return False
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return max(r, g, b) - min(r, g, b) <= 0x20 and 0x60 <= (r + g + b) / 3 <= 0xC0


def run_text(run: etree._Element) -> str:
    return "".join("\t" if el.tag == _TAB else el.text or "" for el in run if el.tag in (_T, _TAB))


def paragraph_runs(p: etree._Element) -> list[tuple[etree._Element, bool]]:
    """The runs of the paragraph that the outline lists, each with whether a slot may bind to it.
    A slot's `run` is an index into this list. Runs with no text are kept only when they are not
    bindable."""
    kept: list[tuple[etree._Element, bool]] = []
    field_depth = 0
    for r in p.iter(_R):
        marker = r.find(_FLD_CHAR)
        if marker is not None and marker.get(_w("fldCharType")) == "begin":
            field_depth += 1
        in_field = field_depth > 0 or r.find(_INSTR) is not None
        if marker is not None and marker.get(_w("fldCharType")) == "end":
            field_depth -= 1
        wrapped = any(a.tag in (_SDT, _FLD_SIMPLE) for a in r.iterancestors() if a is not p)
        bindable = not (in_field or wrapped or marker is not None)
        if run_text(r) or not bindable:
            kept.append((r, bindable))
    return kept


def _read_runs(p: etree._Element) -> list[Run]:
    runs: list[Run] = []
    for r, bindable in paragraph_runs(p):
        rpr = r.find(_w("rPr"))
        runs.append(Run(run_text(r), _on(rpr, "b"), _on(rpr, "i"), _is_grey(rpr), bindable))
    return runs


def _half_points(value: str) -> float:
    """A w:sz value in half-points: a plain number, or points written as "14pt". Any other unit
    (mm, in, ...) or a bad value counts as 0, so it never makes a heading and never crashes."""
    number = value.removesuffix("pt")
    try:
        return float(number) * (2 if number != value else 1)
    except ValueError:
        return 0


def _is_heading_like(p: etree._Element) -> bool:
    ppr = p.find(_w("pPr"))
    if ppr is None:
        return False
    if ppr.find(f"{_w('pBdr')}/{_w('bottom')}") is not None:
        return True
    if ppr.find(_w("keepNext")) is None:
        return False
    for r in p.iter(_R):
        rpr = r.find(_w("rPr"))
        size = None if rpr is None else rpr.find(_w("sz"))
        if _on(rpr, "b") or (size is not None and _half_points(size.get(_w("val"), "0")) >= 28):
            return True
    return False


def _hints(p: etree._Element, runs: list[Run], in_table: bool) -> list[str]:
    text = "".join(run.text for run in runs)
    page_break = any(br.get(_w("type")) == "page" for br in p.iter(_w("br"))) or (
        p.find(f"{_w('pPr')}/{_w('pageBreakBefore')}") is not None
    )
    found = {
        "mask": bool(_MASK.search(text)),
        "label_tab": text.find("\t") > 0,
        "bracketed": bool(_BRACKETED.search(text)),
        "heading_like": _is_heading_like(p),
        "page_break": page_break,
        "in_table": in_table,
        "has_field": p.find(f".//{_FLD_SIMPLE}") is not None
        or p.find(f".//{_FLD_CHAR}") is not None,
        "unsupported": p.find(_SDT) is not None,
    }
    return [name for name in _HINT_ORDER if found[name]]


# --- Walking a part ------------------------------------------------------------------------


def _part_label(part_name: str) -> str:
    base = part_name.rsplit("/", 1)[-1]
    if base.startswith("header"):
        return "header"
    return "footer" if base.startswith("footer") else "document"


Signature = tuple[tuple[str, bool, bool, bool], ...]


def _walk(
    container: etree._Element,
    label: str,
    in_table: bool,
    outline: Outline,
    seen: dict[Signature, str],
) -> None:
    tree = container.getroottree()
    for child in container:
        if child.tag == _P:
            if child.find(f".//{_w('txbxContent')}") is not None:
                outline.warnings.append(f"A text box in the {label} was skipped.")
                continue
            runs = _read_runs(child)
            hints = _hints(child, runs, in_table)
            block_id = f"b{len(outline.blocks)}"
            repeats = None
            if any(run.text for run in runs):
                signature = tuple((r.text, r.bold, r.italic, r.grey) for r in runs)
                repeats = seen.get(signature)
                seen[signature] = block_id
            if "unsupported" in hints:
                outline.warnings.append(f"Block {block_id} has a content control; left as is.")
            path = tree.getpath(child)
            outline.blocks.append(Block(block_id, label, path, runs, hints, repeats))
            outline.elements[block_id] = child
        elif child.tag == _TBL:
            for row in child.findall(_TR):
                for cell in row.findall(_TC):
                    _walk(cell, label, True, outline, seen)
        elif child.tag == _SDT:
            outline.warnings.append(f"A content control in the {label} was skipped.")


def normalised_parts(doc: DocxPackage) -> dict[str, etree._Element]:
    """The roots of the content parts (document, headers, footers), with runs normalised."""
    parts: dict[str, etree._Element] = {}
    for name in doc.content_parts():
        root = doc.xml(name)
        normalize_runs(root)
        parts[name] = root
    return parts


def outline_of(parts: dict[str, etree._Element]) -> Outline:
    outline = Outline()
    seen: dict[Signature, str] = {}
    for name, root in parts.items():
        body = root.find(_w("body"))
        _walk(root if body is None else body, _part_label(name), False, outline, seen)
    return outline


def build_outline(doc: DocxPackage) -> Outline:
    """Pipeline step 1 of 6, outline (code only, no model).

    Input: the template, already opened safely as a `DocxPackage`.
    Output: an `Outline`: one block per paragraph (b0, b1, ...) with its runs, formatting flags
    and hints, the warnings, and a map from block id to paragraph. The model later sees only
    `to_prompt_text(outline)`. The renderer (step 6) runs this same walk, so its ids match.
    """
    return outline_of(normalised_parts(doc))


# --- What the model sees -------------------------------------------------------------------


def _escape(text: str) -> str:
    """JSON-escaped, and `<` too, so template text can never close the prompt's delimiter tag."""
    return json.dumps(text, ensure_ascii=False).replace("<", "\\u003c")


def to_prompt_text(outline: Outline) -> str:
    """One line per non-empty block. Run texts are JSON-escaped, so they stay data."""
    lines = []
    for block in outline.blocks:
        if block.is_empty:
            continue
        hints = [*block.hints, *([f"repeats={block.repeats}"] if block.repeats else [])]
        runs = []
        for index, run in enumerate(block.runs):
            if not run.text:
                continue
            flags = [
                flag
                for flag, on in (
                    ("b", run.bold),
                    ("i", run.italic),
                    ("g", run.grey),
                    ("x", not run.bindable),
                )
                if on
            ]
            suffix = "{" + ",".join(flags) + "}" if flags else ""
            runs.append(f"{index}:{_escape(run.text)}{suffix}")
        lines.append(f"{block.id} {block.part} [{','.join(hints)}] {' '.join(runs)}")
    return "\n".join(lines)


def estimate_outline_tokens(outline: Outline) -> int:
    """Estimated with the same heuristic the gateway uses to reserve budget."""
    return text_tokens(to_prompt_text(outline))
