"""The default render is what it was before element bookmarks existed.

The hashes were taken with the renderer from before `mark_elements` was added. Each covers the
name and bytes of every entry of the zip, in order (the zip's own timestamps are left out, as they
change with every run). The one for `example-values` was taken again when its example company name
stopped being left in the report.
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
    "base": "91423955d2166ef76e86a29c606c619ef631ee4734c496e6e9e6bc47c2f71f71",
    "new-field": "ef0d7108cfb68178d049852093c51ccd4ac567b184ec85faba7af2b2e6023c14",
    "reordered": "9110a65322b9e6e2f861fda8a6bd95701e8438849ab5e6529cdcc0591e3469a3",
    "example-values": "664a0d11b5aafdd7a3d8d57825409140749edabfb3ea0970c1e251d6f6c37384",
    "instructions": "37a4a979ea48ea857800949b2d1e845d8955c93302b177cda9d5a60f633da709",
    "split-runs": "adec0e2ef8213432c942fd42dad62f557b2873b58ffcaf059c3609901903f895",
    "unsupported": "ffd9c96be447f289ef481d13151f78270183d5204b8918b7e25eb5b6adf62d42",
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
