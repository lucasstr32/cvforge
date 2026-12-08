"""The database fixtures may skip on a laptop, but never in CI, where a skip would pass the job."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

CONFTEST = Path(__file__).parents[1] / "integration" / "conftest.py"


def _load_integration_conftest():  # type: ignore[no-untyped-def]
    spec = spec_from_file_location("integration_conftest", CONFTEST)
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("ci", "outcome"),
    [("true", pytest.fail.Exception), ("", pytest.skip.Exception)],
)
def test_a_missing_database_url(
    monkeypatch: pytest.MonkeyPatch, ci: str, outcome: type[BaseException]
) -> None:
    conftest = _load_integration_conftest()
    monkeypatch.setenv("CI", ci)
    monkeypatch.delenv(conftest.TEST_URL_ENV, raising=False)

    # Catch both: a skip that escaped would mark this test skipped instead of failed.
    with pytest.raises((pytest.fail.Exception, pytest.skip.Exception)) as raised:
        next(conftest._test_engine(conftest.TEST_URL_ENV, "DB_PASSWORD"))

    assert raised.type is outcome
    assert conftest.TEST_URL_ENV in str(raised.value)
