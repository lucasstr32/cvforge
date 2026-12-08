"""The CLI's report on a synthetic CV (replay) keeps everything outside the filled fields."""

import io
from pathlib import Path

import checks
from docx import Document

from reports_core.cli import main
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"


def test_the_generated_report_passes_the_fidelity_checks(tmp_path: Path) -> None:
    out = tmp_path / "report.docx"
    argv = [
        "generate", "--template", str(FIXTURES / "templates" / "base.docx"),
        "--cv", str(FIXTURES / "cvs" / "multi-position.pdf"),
        "--position-title", "Senior Data Engineer", "--client", "Northwind Inc",
        "--out", str(out), "--quiet",
    ]  # fmt: skip
    env = {"LLM_MODE": "replay", "LLM_CASSETTE_DIR": str(FIXTURES / "cassettes")}
    assert main(argv, env=env) == 0

    template = (FIXTURES / "templates" / "base.docx").read_bytes()
    tmap = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes")).template_map
    report = out.read_bytes()
    checks.check_other_parts(template, report)
    checks.check_sections(template, report)
    checks.check_run_formatting(template, report)
    text = "\n".join(p.text for p in Document(io.BytesIO(report)).paragraphs)
    assert "Alex Sample" in text and "Northwind Inc" in text and "Senior Data Engineer" in text
    # Newest first: the CV lists Globex's positions oldest first, the report puts the latest on top.
    assert (
        text.index("Head of Data") < text.index("Senior Developer") < text.index("Junior Developer")
    )
    assert text.index("Globex") < text.index("Initech")
    assert tmap.fields  # the same map the CLI used
