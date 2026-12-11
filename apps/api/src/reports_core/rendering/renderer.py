"""Render a report: the template's .docx with a candidate's values filled in.

Only the content parts (document, headers, footers) are rewritten. Every other part of the zip is
copied as it was, in the same order. See docs/architecture.md, "Whole document".
"""

import io
import zipfile

from lxml import etree

from reports_core.docx_safety import open_safe
from reports_core.rendering.errors import RenderError
from reports_core.rendering.groups import render_blocks
from reports_core.rendering.values import RenderValues
from reports_core.template.outline import normalised_parts, outline_of
from reports_core.template.runs import W
from reports_core.template.template_map import TemplateMap


def _first_free_id(parts: dict[str, etree._Element]) -> int:
    """One more than the largest bookmark id in the template, so ours never collide."""
    ids = [
        int(el.get(f"{{{W}}}id", "0"))
        for root in parts.values()
        for el in root.iter(f"{{{W}}}bookmarkStart", f"{{{W}}}bookmarkEnd")
        if el.get(f"{{{W}}}id", "0").isdigit()
    ]
    return max(ids, default=0) + 1


def render(
    template: bytes, tmap: TemplateMap, values: RenderValues, mark_elements: bool = False
) -> bytes:
    """Pipeline step 6 of 6, rendering (code only, no model).

    Input: the template's .docx bytes, its template map (steps 2 and 3) and the values: the
    extraction data (step 5) plus the position and system values.
    With `mark_elements`, invisible bookmarks `el.<key>.<n>` mark every field slot and every
    section heading that is in the output, for a viewer to find them. `n` is unique in the file.
    Output: the filled .docx. Raises `UnsafeDocxError` for a bad file, `RenderError` for a map
    that does not fit the template."""
    package = open_safe(template)
    parts = normalised_parts(package)
    # The same walk as the analysis, so the block ids are the map's.
    elements = outline_of(parts).elements
    # Empty paragraphs may be left out of the map; the renderer copies them. A map id that the
    # template does not have means the map is for another template.
    unknown = sorted({entry.id for entry in tmap.blocks} - set(elements))
    if unknown:
        raise RenderError("map_mismatch", f"ids only in map {unknown}")
    render_blocks(tmap, elements, values, _first_free_id(parts) if mark_elements else None)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in package.parts.items():
            if name in parts:
                data = etree.tostring(
                    parts[name], xml_declaration=True, encoding="UTF-8", standalone=True
                )
            archive.writestr(name, data)
    return out.getvalue()
