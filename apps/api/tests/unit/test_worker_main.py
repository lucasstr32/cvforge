"""The worker process: SIGTERM asks the loop to stop, and each process has its own id."""

import signal
import socket
from pathlib import Path

from reports_app.jobs.__main__ import make_handlers, new_worker_id, stop_on_sigterm


class FakeWorker:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


def test_sigterm_stops_the_worker() -> None:
    worker = FakeWorker()
    previous = signal.getsignal(signal.SIGTERM)
    try:
        stop_on_sigterm(worker)
        signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert worker.stopped


def test_worker_ids_name_the_host_and_differ_per_process() -> None:
    first, second = new_worker_id(), new_worker_id()
    assert first.startswith(socket.gethostname() + "-")
    assert first != second


def test_the_worker_runs_the_report_and_template_handlers(tmp_path: Path) -> None:
    env = {
        "ENV": "test",
        "STORAGE_BACKEND": "local",
        "BLOB_LOCAL_DIR": str(tmp_path),
        "LLM_MODE": "replay",
    }
    handlers = make_handlers(env, make_unit_of_work=lambda: None)  # type: ignore[arg-type, return-value]
    assert [handler.kind for handler in handlers] == ["generate_report", "analyze_template"]
