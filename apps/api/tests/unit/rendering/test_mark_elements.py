"""Element bookmarks in the render, and the report for a CV that lacks one element."""

import io
import re
import zipfile
from pathlib import Path

import pytest
from docx import Document
from lxml import etree

from reports_core.docx_safety import open_safe
from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values, sample_values_without
from reports_core.template.analyzer import AnalysisResult, analyze_template
from reports_core.template.runs import W
from reports_core.template.template_map import TemplateMap

FIXTURES = Path(__file__).resolve().parents[5] / "fixtures" / "synthetic"
NS = {"w": W}


@pytest.fixture(scope="module")
def base() -> tuple[bytes, AnalysisResult]:
    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    return docx, analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes"))


def _with_policy(tmap: TemplateMap, key: str, policy: str) -> TemplateMap:
    data = tmap.model_dump()
    for item in data["fields"]:
        if item["key"] == key:
            item["when_missing"] = policy
    for item in data["groups"]:
        if item["key"] == key:
            item["when_empty"] = policy
    return TemplateMap.model_validate(data)


def _lines(docx: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(docx)).paragraphs]


def _without(
    base: tuple[bytes, AnalysisResult], key: str, policy: str
) -> tuple[list[str], list[str]]:
    """The lines of the sample, and of the report with no value for `key` under `policy`."""
    docx, analysis = base
    tmap = _with_policy(analysis.template_map, key, policy)
    schema = analysis.extraction_schema
    full = render(docx, tmap, sample_values(schema))
    missing = render(docx, tmap, sample_values_without(schema, tmap, key))
    return _lines(full), _lines(missing)


def test_a_top_level_field_without_value_under_both_policies(
    base: tuple[bytes, AnalysisResult],
) -> None:
    full, kept = _without(base, "residence", "keep_label_blank")
    _, removed = _without(base, "residence", "remove_line")

    assert "Residence:\tSAMPLE residence" in full
    assert "Residence:\t" in kept and len(kept) == len(full)
    assert not any("Residence" in line for line in removed) and len(removed) == len(full) - 1
    assert "Languages:\tSAMPLE languages" in kept and "Languages:\tSAMPLE languages" in removed


def test_a_position_field_without_value_under_both_policies(
    base: tuple[bytes, AnalysisResult],
) -> None:
    full, kept = _without(base, "consultant_email", "keep_label_blank")
    _, removed = _without(base, "consultant_email", "remove_line")

    assert "Prepared by:\tSAMPLE consultant email" in full
    assert "Prepared by:\t" in kept and len(kept) == len(full)
    assert not any("Prepared by" in line for line in removed)
    assert "SAMPLE job title" in kept and "SAMPLE job title" in removed


def test_a_field_of_a_child_group_without_value_under_both_policies(
    base: tuple[bytes, AnalysisResult],
) -> None:
    full, kept = _without(base, "career_position_title", "keep_label_blank")
    _, removed = _without(base, "career_position_title", "remove_line")

    title = "SAMPLE career position title"
    assert sum(title in line for line in full) == 4
    assert not any(title in line for line in kept) and len(kept) == len(full)
    # The line holds a date that is still there, so the line stays under both policies.
    assert not any(title in line for line in removed) and len(removed) == len(full)
    assert "2001-01 - 2003-06\t" in removed
    # The company lines above the positions keep their values.
    assert sum("SAMPLE career company name" in line for line in removed) == 2


def test_a_section_without_value_under_both_policies(base: tuple[bytes, AnalysisResult]) -> None:
    full, kept = _without(base, "publications", "keep_heading_blank_row")
    _, removed = _without(base, "publications", "remove_section")

    assert "Publications" in full and sum("SAMPLE publication item" in x for x in full) == 2
    assert "Publications" in kept
    assert not any("SAMPLE publication item" in line for line in kept)
    assert len(kept) == len(full) - 1  # two items give way to one blank row
    assert "Publications" not in removed
    assert not any("SAMPLE publication item" in line for line in removed)
    assert len(removed) == len(full) - 3
    assert sum("SAMPLE education item" in line for line in removed) == 2  # others stay


def test_a_nested_section_without_value_keeps_the_company_lines(
    base: tuple[bytes, AnalysisResult],
) -> None:
    _, removed = _without(base, "positions", "remove_section")

    assert not any("SAMPLE career position title" in line for line in removed)
    assert sum("SAMPLE career company name" in line for line in removed) == 2


# --- bookmarks ---


def _parts(docx: bytes) -> dict[str, etree._Element]:
    package = open_safe(docx)
    return {name: package.xml(name) for name in package.content_parts()}


def _marks(docx: bytes) -> list[tuple[str, str, str]]:
    """(part, id, name) of every bookmark start."""
    return [
        (name, el.get(f"{{{W}}}id", ""), el.get(f"{{{W}}}name", ""))
        for name, root in _parts(docx).items()
        for el in root.iter(f"{{{W}}}bookmarkStart")
    ]


@pytest.fixture(scope="module")
def marked(base: tuple[bytes, AnalysisResult]) -> bytes:
    docx, analysis = base
    return render(
        docx, analysis.template_map, sample_values(analysis.extraction_schema), mark_elements=True
    )


def test_names_and_ids_are_unique_and_the_start_is_followed_by_its_end(marked: bytes) -> None:
    marks = _marks(marked)
    assert marks
    assert len({m[1] for m in marks}) == len(marks)
    assert len({m[2] for m in marks}) == len(marks)
    assert all(re.fullmatch(rf"el\.[a-z_]+\.{id_}", name) for _, id_, name in marks)
    for root in _parts(marked).values():
        for start in root.iter(f"{{{W}}}bookmarkStart"):
            end = start.getnext()
            assert end is not None and end.tag == f"{{{W}}}bookmarkEnd"
            assert end.get(f"{{{W}}}id") == start.get(f"{{{W}}}id")
            assert start.getparent().tag == f"{{{W}}}p"


def test_every_element_of_the_sample_has_a_bookmark_in_the_paragraph_that_shows_it(
    base: tuple[bytes, AnalysisResult], marked: bytes
) -> None:
    _, analysis = base
    tmap = analysis.template_map
    body = _parts(marked)["word/document.xml"]
    by_key: dict[str, list[str]] = {}
    for start in body.iter(f"{{{W}}}bookmarkStart"):
        key = start.get(f"{{{W}}}name", "").split(".")[1]
        paragraph = start.getparent()
        text = "".join(paragraph.xpath(".//w:t/text()", namespaces=NS))
        by_key.setdefault(key, []).append(text)

    for field in tmap.fields:
        assert field.key in by_key, field.key
        if field.source == "cv" and field.type == "text":
            shown = f"SAMPLE {field.key.replace('_', ' ')}"
            assert all(shown in text for text in by_key[field.key]), field.key
    for group in tmap.groups:
        assert group.key in by_key, group.key
    headings = {"education": "Education", "publications": "Publications", "career": "Career"}
    for key, heading in headings.items():
        assert by_key[key] == [heading]
    # A group without a heading is marked on its first paragraph.
    assert "SAMPLE career position title" in by_key["positions"][0]


def test_a_nested_group_is_marked_once_per_parent_item(marked: bytes) -> None:
    names = [name for _, _, name in _marks(marked)]
    assert sum(name.startswith("el.positions.") for name in names) == 2
    assert sum(name.startswith("el.career.") for name in names) == 1


def test_marking_changes_nothing_but_the_bookmarks(
    base: tuple[bytes, AnalysisResult], marked: bytes
) -> None:
    docx, analysis = base
    plain = render(docx, analysis.template_map, sample_values(analysis.extraction_schema))
    assert _lines(marked) == _lines(plain)
    assert len(Document(io.BytesIO(marked)).paragraphs) == len(
        Document(io.BytesIO(plain)).paragraphs
    )
    # With the bookmarks taken out, every content part is the same document.
    stripped = _parts(marked)
    for name, root in stripped.items():
        for el in list(root.iter(f"{{{W}}}bookmarkStart", f"{{{W}}}bookmarkEnd")):
            el.getparent().remove(el)
        assert etree.tostring(root, method="c14n") == etree.tostring(
            _parts(plain)[name], method="c14n"
        )


def test_a_blank_slot_and_a_kept_label_are_still_marked(
    base: tuple[bytes, AnalysisResult],
) -> None:
    docx, analysis = base
    tmap = _with_policy(analysis.template_map, "residence", "keep_label_blank")
    values = sample_values_without(analysis.extraction_schema, tmap, "residence")

    marked = render(docx, tmap, values, mark_elements=True)

    names = [name for _, _, name in _marks(marked)]
    assert any(name.startswith("el.residence.") for name in names)


def test_marks_do_not_collide_with_bookmarks_the_template_has(
    base: tuple[bytes, AnalysisResult],
) -> None:
    docx, analysis = base
    source = zipfile.ZipFile(io.BytesIO(docx))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "word/document.xml":
                text = data.decode()
                mine = '<w:bookmarkStart w:id="40" w:name="mine"/><w:bookmarkEnd w:id="40"/>'
                first_run = re.search(r"<w:r[ >]", text)
                assert first_run is not None
                at = first_run.start()
                data = (text[:at] + mine + text[at:]).encode()
            target.writestr(info, data)

    marked = render(
        out.getvalue(),
        analysis.template_map,
        sample_values(analysis.extraction_schema),
        mark_elements=True,
    )

    ids = [id_ for _, id_, _ in _marks(marked)]
    assert "mine" in [name for _, _, name in _marks(marked)]
    assert len(set(ids)) == len(ids)
    assert all(int(i) > 40 for i in ids if i != "40")
