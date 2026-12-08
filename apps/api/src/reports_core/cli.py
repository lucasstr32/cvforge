"""`python -m reports_core generate`: one CV and one template in, one report out.

Steps: read the PDF, analyse the template, extract the CV, render. The PDF is read first so a bad
file fails before any model call. Exit codes: 0 report written, 1 a known error code, 2 anything
else. Errors print only a code or the exception's type name: never a message or a traceback,
because those can hold CV text. Without --quiet the extracted JSON is printed too: use that
mode on synthetic CVs only.
"""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from reports_core.docx_safety import UnsafeDocxError
from reports_core.extraction.errors import ExtractionError
from reports_core.extraction.extractor import extract
from reports_core.extraction.pdf_reader import read_pdf
from reports_core.llm.config import LlmSettings
from reports_core.llm.errors import LlmError
from reports_core.llm.gateway import make_gateway
from reports_core.llm.limits import CallLimits
from reports_core.llm.types import LlmGateway, LlmResult
from reports_core.rendering.renderer import render
from reports_core.rendering.values import RenderValues
from reports_core.template.analyzer import (
    TemplateAnalysisFailed,
    TemplateTooLarge,
    analyze_template,
)

# Errors without a code of their own, named as docs/error-handling.md names them.
_TEMPLATE_CODES: dict[type[Exception], str] = {
    TemplateAnalysisFailed: "TEMPLATE_NOT_UNDERSTOOD",
    UnsafeDocxError: "TEMPLATE_REJECTED",
}


class _CountingGateway:
    """Passes calls through and adds up the tokens the model reports."""

    def __init__(self, inner: LlmGateway) -> None:
        self._inner = inner
        self.tokens = 0

    def structured(self, **kwargs: Any) -> LlmResult:
        result = self._inner.structured(**kwargs)
        self.tokens += result.usage.total_tokens
        return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m reports_core")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="make a report from a CV and a template")
    generate.add_argument("--template", type=Path, required=True)
    generate.add_argument("--cv", type=Path, required=True)
    generate.add_argument("--position-title", required=True)
    generate.add_argument("--client", required=True)
    generate.add_argument("--consultant-email")
    generate.add_argument("--out", type=Path, required=True)
    generate.add_argument("--quiet", action="store_true", help="print no CV or report content")
    return parser


def _known_code(error: Exception) -> str | None:
    if isinstance(error, ExtractionError | LlmError | TemplateTooLarge):
        return error.code
    return _TEMPLATE_CODES.get(type(error))


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    args = _parser().parse_args(argv)  # exits 2 on a bad command line
    try:
        _generate(args, LlmSettings.from_env(env))
    except Exception as error:
        code = _known_code(error)
        print(code or type(error).__name__, file=sys.stderr)
        return 1 if code else 2
    return 0


def _generate(args: argparse.Namespace, settings: LlmSettings) -> None:
    template = args.template.read_bytes()
    cv = read_pdf(args.cv.read_bytes())
    images = sum(isinstance(page, bytes) for page in cv.pages)
    print(f"read ok pages={len(cv.pages)} images={images} truncated={cv.truncated}")

    gateway = _CountingGateway(make_gateway(settings))
    limits = CallLimits.from_settings(settings)
    # Steps 1 to 4: outline -> classify -> validate -> schema derivation.
    analysis = analyze_template(template, gateway, limits)
    print(f"analyse ok warnings={len(analysis.warnings)} tokens={gateway.tokens}")

    before = gateway.tokens
    # Step 5: extraction of the CV, with the schema from step 4.
    extraction = extract(cv, analysis.extraction_schema, gateway, limits)
    codes = ",".join(extraction.warnings) or "none"
    print(f"extract ok warnings={codes} tokens={gateway.tokens - before}")

    sources = {
        "position.job_title": args.position_title,
        "position.hiring_company": args.client,
        "position.consultant_email": args.consultant_email,
        "system.report_date": date.today().isoformat(),
    }
    # Step 6: rendering, with the map from steps 2 and 3 and the values from step 5.
    report = render(
        template, analysis.template_map, RenderValues(cv=extraction.data, sources=sources)
    )
    args.out.write_bytes(report)
    print("render ok")

    if not args.quiet:
        print(json.dumps(extraction.data, indent=2, ensure_ascii=False))
