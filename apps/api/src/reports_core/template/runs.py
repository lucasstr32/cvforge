"""Run normalisation, shared by outline building and rendering.

Word splits text into many runs (spell-check, edits, rsids). Before anything reads or fills a
template, adjacent runs that look the same are merged, so a placeholder is not cut in pieces.
The text never changes.
"""

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_R, _RPR, _T, _TAB, _PROOF = (f"{{{W}}}{name}" for name in ("r", "rPr", "t", "tab", "proofErr"))


def _format_key(run: etree._Element) -> bytes:
    """The run's canonical formatting. Attributes on the run itself (rsid) are not part of it."""
    rpr = run.find(_RPR)
    return b"" if rpr is None else etree.tostring(rpr, method="c14n")


def _is_mergeable(run: etree._Element) -> bool:
    return all(child.tag in (_RPR, _T, _TAB) for child in run)


def _merge_into(first: etree._Element, other: etree._Element) -> None:
    for child in list(other):
        if child.tag != _RPR:
            first.append(child)
    other.getparent().remove(other)  # type: ignore[union-attr]


def _join_texts(run: etree._Element) -> None:
    """Joins neighbouring w:t elements of a merged run into one."""
    previous: etree._Element | None = None
    for child in list(run):
        if child.tag != _T:
            previous = None
        elif previous is None:
            previous = child
        else:
            previous.text = (previous.text or "") + (child.text or "")
            run.remove(child)
    for t in run.iter(_T):
        t.set(XML_SPACE, "preserve")  # safe for any text, and needed when it has edge spaces


def normalize_runs(root: etree._Element) -> None:
    """Drops proofErr marks and merges adjacent runs with identical formatting, in place."""
    for mark in list(root.iter(_PROOF)):
        mark.getparent().remove(mark)  # type: ignore[union-attr]
    parents = {p for run in root.iter(_R) if (p := run.getparent()) is not None}
    for parent in parents:
        merged: set[etree._Element] = set()
        previous: etree._Element | None = None
        for child in list(parent):
            if child.tag != _R or not _is_mergeable(child):
                previous = None
            elif previous is not None and _format_key(previous) == _format_key(child):
                _merge_into(previous, child)
                merged.add(previous)
            else:
                previous = child
        for run in merged:
            _join_texts(run)
