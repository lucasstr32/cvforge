"""Records the model's answers for the synthetic CVs against the base schema.

The developer runs it from `apps/api`, setting the mode for this one command only:

    LLM_MODE=record uv run --env-file ../../.env pytest -m live tests/live/test_extraction_record.py

Record `multi-position` first (`-k multi-position`): it proves that Azure strict mode accepts the
`$ref` wire schema. Never put LLM_MODE=record in the env file. The template analysis is replayed
from its cassettes, so only the extraction calls reach the model, and only synthetic CVs are
sent. Each call needs about 8k tokens, so a full run waits about a minute per CV for the budget.

The replay tests in tests/unit/extraction/test_extraction_replay.py read the cassettes back.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.extractor import extract
from reports_core.extraction.pdf_reader import read_pdf
from reports_core.llm.config import LlmSettings
from reports_core.llm.gateway import make_gateway
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import analyze_template

pytestmark = pytest.mark.live

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
CVS = ["multi-position", "missing-optional", "scanned", "spanish", "not-a-cv", "injection"]


@pytest.mark.parametrize("name", CVS)
def test_record_extraction(name: str) -> None:
    settings = replace(LlmSettings.from_env(), cassette_dir=FIXTURES / "cassettes")
    if settings.mode != "record":
        pytest.fail("Run with LLM_MODE=record to record the extraction cassettes")

    docx = (FIXTURES / "templates" / "base.docx").read_bytes()
    schema = analyze_template(docx, ReplayLlmClient(FIXTURES / "cassettes")).extraction_schema
    pdf = read_pdf((FIXTURES / "cvs" / f"{name}.pdf").read_bytes())

    if name == "not-a-cv":
        # The answer is saved by the recording client before extract rejects it.
        with pytest.raises(ExtractionError) as info:
            extract(pdf, schema, make_gateway(settings))
        assert info.value.code == "NOT_A_CV"
    else:
        assert extract(pdf, schema, make_gateway(settings)).data["is_cv"] is True
