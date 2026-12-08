"""The generate command: what it prints, what it hides and how it exits."""

from pathlib import Path

import pytest

from reports_core.cli import main

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "synthetic"
REPLAY = {"LLM_MODE": "replay", "LLM_CASSETTE_DIR": str(FIXTURES / "cassettes")}
# Values that only the CV, the position or the report holds. None may appear in --quiet output.
CV_VALUES = ["Alex Sample", "Springfield", "Globex", "Head of Data", "1984", "Initech"]
POSITION_VALUES = ["Northwind Inc", "Senior Data Engineer", "someone@example.test"]


def _run(tmp_path: Path, cv: str, *flags: str, template: str = "base.docx") -> tuple[int, Path]:
    out = tmp_path / "report.docx"
    argv = [
        "generate",
        "--template", str(FIXTURES / "templates" / template),
        "--cv", str(FIXTURES / "cvs" / f"{cv}.pdf"),
        "--position-title", "Senior Data Engineer",
        "--client", "Northwind Inc",
        "--consultant-email", "someone@example.test",
        "--out", str(out),
        *flags,
    ]  # fmt: skip
    return main(argv, env=REPLAY), out


def test_it_writes_the_report_and_exits_0(tmp_path: Path) -> None:
    code, out = _run(tmp_path, "multi-position", "--quiet")
    assert code == 0
    assert out.read_bytes().startswith(b"PK")


def test_quiet_prints_steps_and_counts_but_no_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(tmp_path, "multi-position", "--quiet")
    shown = capsys.readouterr()
    for step in ("read ok pages=2", "analyse ok", "extract ok", "render ok"):
        assert step in shown.out
    for value in CV_VALUES + POSITION_VALUES:
        assert value not in shown.out + shown.err


def test_without_quiet_it_also_prints_the_extracted_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(tmp_path, "multi-position")
    assert "Alex Sample" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cv", "code"),
    [
        ("corrupt", "PDF_UNREADABLE"),
        ("encrypted", "PDF_ENCRYPTED"),
        ("not-a-cv", "NOT_A_CV"),
    ],
)
def test_a_known_error_exits_1_and_prints_only_its_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], cv: str, code: str
) -> None:
    exit_code, out = _run(tmp_path, cv, "--quiet")
    shown = capsys.readouterr()
    assert exit_code == 1
    assert shown.err.strip() == code
    assert not out.exists()


def test_a_bad_pdf_fails_before_any_model_call(tmp_path: Path) -> None:
    env = {"LLM_MODE": "replay", "LLM_CASSETTE_DIR": str(tmp_path / "no-cassettes")}
    argv = [
        "generate", "--template", str(FIXTURES / "templates" / "base.docx"),
        "--cv", str(FIXTURES / "cvs" / "corrupt.pdf"),
        "--position-title", "t", "--client", "c", "--out", str(tmp_path / "r.docx"),
    ]  # fmt: skip
    assert main(argv, env=env) == 1  # a model call would fail on the missing cassette


def test_anything_unexpected_exits_2_and_prints_only_the_exception_type(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = _run(tmp_path, "multi-position", "--quiet", template="does-not-exist.docx")
    assert code == 2
    assert capsys.readouterr().err.strip() == "FileNotFoundError"


def test_a_missing_required_argument_exits_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as info:
        main(["generate", "--out", str(tmp_path / "r.docx")], env=REPLAY)
    assert info.value.code == 2
