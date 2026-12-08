"""Puts the synthetic base template in use on a local database.

For trying the app by hand without going through the Manager's template flow: without a template
in use, every upload is refused. It writes one confirmed, active template version and stores the
template file in the local blob folder. It does nothing if a version is already in use.

It refuses to run unless ENV is `local` or `test` and the database host is this machine, so it
cannot touch a cloud database. Run it from apps/api, with the variables of .env loaded:

    uv run --env-file ../../.env python scripts/seed_local_template.py
"""

import io
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from reports_app.config import LOCAL_ENVS, DbSettings
from reports_app.domain.entities import TemplateVersion
from reports_app.persistence.engine import make_engine
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.storage.local_blob_store import LocalBlobStore
from reports_core.llm.replay import ReplayLlmClient
from reports_core.template.analyzer import analyze_template

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "synthetic"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def main() -> int:
    env = os.environ
    if env.get("ENV") not in LOCAL_ENVS:
        print("refused: ENV must be 'local' or 'test'", file=sys.stderr)
        return 1
    if urlsplit(env.get("DATABASE_URL", "")).hostname not in LOCAL_HOSTS:
        print("refused: the database must be on this machine", file=sys.stderr)
        return 1

    blob_dir = env.get("BLOB_LOCAL_DIR") or str(
        Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "cvforge" / "blobs"
    )
    template = (FIXTURES / "templates" / "base.docx").read_bytes()
    engine = make_engine(DbSettings.app(env))
    try:
        with SqlUnitOfWork(engine) as uow:
            if uow.template_versions.get_active() is not None:
                print("a template is already in use: nothing changed")
                return 0
            analysis = analyze_template(template, ReplayLlmClient(FIXTURES / "cassettes"))
            version = TemplateVersion(
                uploaded_by="local-seed",
                blob_key="",
                sha256="local-seed",
                status="confirmed",
                number=1,
                template_map=analysis.template_map.model_dump(),
                extraction_schema=analysis.extraction_schema,
                is_active=True,
            )
            version.blob_key = f"templates/{version.id}.docx"
            LocalBlobStore(Path(blob_dir)).put(
                version.blob_key, io.BytesIO(template), "application/octet-stream"
            )
            uow.template_versions.add(version)
            uow.commit()
    finally:
        engine.dispose()
    print("the synthetic base template is now in use")
    return 0


if __name__ == "__main__":
    sys.exit(main())
