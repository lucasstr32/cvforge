"""Streams a stored file to the caller. Also the route that stops a report.

The route has already checked the caller's role (require_role) and found the blob key in the
database. Blobs have no public URL: the API is the only way to read one.
"""

import re
import zipfile
from collections.abc import Iterator
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.errors import not_found
from reports_app.services.report_downloads import ReportDownloadService, ReportFile
from reports_app.services.report_stop import ReportStopService
from reports_app.storage.blob_store import (
    BlobNotFoundError,
    BlobStore,
    ByteStream,
    InvalidBlobKeyError,
)

CHUNK_SIZE = 64 * 1024
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class ReportStoppedOut(BaseModel):
    report_id: UUID
    status: str


def downloads_router(
    service: ReportDownloadService, store: BlobStore, stopper: ReportStopService
) -> APIRouter:
    both_roles = require_role(Role.CONSULTANT, Role.MANAGER)
    router = APIRouter()

    @router.get("/reports/{report_id}/file")
    def report_file(
        report_id: UUID, user: Annotated[CurrentUser, Depends(both_roles)]
    ) -> StreamingResponse:
        file = service.one(report_id, user)
        return blob_download(store, file.key, file.filename, DOCX)

    @router.post("/reports/{report_id}/stop")
    def stop_report(
        report_id: UUID, user: Annotated[CurrentUser, Depends(both_roles)]
    ) -> ReportStoppedOut:
        stopper.stop(report_id)
        return ReportStoppedOut(report_id=report_id, status="failed")

    @router.get("/positions/{position_id}/reports.zip")
    def position_zip(
        position_id: UUID, user: Annotated[CurrentUser, Depends(both_roles)]
    ) -> StreamingResponse:
        download = service.zip_of_position(position_id, user)
        return StreamingResponse(
            _zip_chunks(store, download.files),
            media_type="application/zip",
            headers={
                "Content-Disposition": _attachment(download.filename),
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    return router


def blob_download(store: BlobStore, key: str, filename: str, media_type: str) -> StreamingResponse:
    """`filename` is the display name kept in the database. It is personal data and a user
    supplied string, so it only ever goes into a header, encoded."""
    try:
        stream = store.open(key)
    except (BlobNotFoundError, InvalidBlobKeyError):
        raise not_found() from None
    return StreamingResponse(
        _chunks(stream),
        media_type=media_type,
        headers={
            "Content-Disposition": _attachment(filename),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


def _chunks(stream: ByteStream) -> Iterator[bytes]:
    with stream:
        while chunk := stream.read(CHUNK_SIZE):
            yield chunk


def _attachment(filename: str) -> str:
    """An ASCII fallback name plus the real name in the RFC 5987 form. Nothing in either part can
    end the header value or add a header."""
    fallback = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip() or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


class _Sink:
    """Where the zip writes. It keeps what was written until the generator hands it out, so the
    archive is never held whole in memory. It cannot seek, so the zip uses data descriptors."""

    def __init__(self) -> None:
        self._parts: list[bytes] = []

    def write(self, data: bytes, /) -> int:
        self._parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None

    def take(self) -> bytes:
        data = b"".join(self._parts)
        self._parts.clear()
        return data


def _zip_chunks(store: BlobStore, files: list[ReportFile]) -> Iterator[bytes]:
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            try:
                stream = store.open(file.key)
            except (BlobNotFoundError, InvalidBlobKeyError):
                continue  # the report row says ready but the file is gone: skip it
            with stream, archive.open(file.filename, "w") as entry:
                while chunk := stream.read(CHUNK_SIZE):
                    entry.write(chunk)
                    if data := sink.take():
                        yield data
            if data := sink.take():
                yield data
    if data := sink.take():
        yield data
