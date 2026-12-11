"""The default render is what it was before element bookmarks existed.

The hashes were taken with the renderer from before `mark_elements` was added. Each covers the
name and bytes of every entry of the zip, in order (the zip's own timestamps are left out, as they
change with every run). The one for `example-values` was taken again when its example company name
stopped being left in the report. All seven were taken again when an ongoing date began to end
in "present": comparing the document text before and after, that was the only difference.
"""

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from reports_core.llm.replay import ReplayLlmClient
from reports_core.rendering.renderer import render
from reports_core.rendering.sample import sample_values
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
SAMPLE_RENDER_HASHES = {
    "base": "541069f80e98a68bcaafcfbebff17776904c80c735bd1c31038f45e131be9f04",
    "new-field": "47399f87de0f65062599ffc809cd2d4d5de79f717d02b8cfeb1af1730ae1ea91",
    "reordered": "663cbdaaacad03b93f488a38e95333505f3a41bf2f5c1537be3ef955c00b65d4",
    "example-values": "72da9d342c951521b3690f23e76002f1dba1af951d2e7eb191560d6823d88394",
    "instructions": "de0345f898cb4cc36f918e307e9223bf7fb9b4b829c105080a3a74019de820a0",
    "split-runs": "86696c855317d255ee8ae4b1070cef1119c39ca2a77b2ba5352a885524a373e2",
    "unsupported": "a8630cc4b810cbae48879713c6c348e550d2702766d8d76e4576f07eedc7c6d3",
}


def _entries_hash(docx: bytes) -> str:
    digest = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(docx)) as archive:
        for info in archive.infolist():
            digest.update(info.filename.encode())
            digest.update(archive.read(info))
    return digest.hexdigest()


@pytest.mark.parametrize("name", SAMPLE_RENDER_HASHES)
def test_the_default_render_is_unchanged(name: str) -> None:
    template = (FIXTURES / "templates" / f"{name}.docx").read_bytes()
    result = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes"))

    report = render(template, result.template_map, sample_values(result.extraction_schema))

    assert _entries_hash(report) == SAMPLE_RENDER_HASHES[name]
