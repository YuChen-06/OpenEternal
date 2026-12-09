"""File upload API routes."""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import BinaryIO

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from loguru import logger
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from openeternal.infrastructure.config import get_config
from openeternal.infrastructure.paths import get_uploads_dir
from web.server.auth import require_bearer_auth
from web.server.deps import ok
from web.server.rate_limit import limiter

router = APIRouter(prefix="/api", tags=["upload"], dependencies=[Depends(require_bearer_auth)])

# Load configurable rate limits
_config = get_config()
_upload_limit = _config.rate_limits.upload if _config and _config.rate_limits else "20/minute"

# ---------------------------------------------------------------------------
# Validation constants
# ---------------------------------------------------------------------------

_ALLOWED_EXTENSIONS: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
}

_MAX_FILE_SIZE = int(os.getenv("OPENETERNAL_MAX_UPLOAD_SIZE_BYTES", str(10 * 1024 * 1024)))
_MULTIPART_OVERHEAD = 64 * 1024
_STORED_STEM = re.compile(r"[0-9a-f]{32}(?:_.+)?", re.DOTALL)


def _upload_too_large() -> HTTPException:
    return HTTPException(
        status_code=413, detail=f"File too large. Limit is {_MAX_FILE_SIZE} bytes.",
    )


class _UploadParser(MultiPartParser):
    def __init__(self, request: Request) -> None:
        self.finished = False
        self.file_bytes = 0
        super().__init__(request.headers, self._bounded_body(request), max_files=1)

    async def _bounded_body(self, request: Request) -> AsyncGenerator[bytes, None]:
        remaining = _MAX_FILE_SIZE + _MULTIPART_OVERHEAD
        async for chunk in request.stream():
            remaining -= len(chunk)
            if remaining < 0:
                raise _upload_too_large()
            yield chunk
        if not self.finished:
            raise MultiPartException("Incomplete multipart upload")

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > _MAX_FILE_SIZE:
                raise _upload_too_large()
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.finished = True


def _store_file(source: BinaryIO, stored_name: str) -> None:
    uploads = get_uploads_dir()
    if uploads.is_symlink():
        raise OSError("Invalid uploads directory")
    with tempfile.TemporaryDirectory(dir=uploads) as staging:
        with tempfile.NamedTemporaryFile(dir=staging, delete=False) as partial:
            shutil.copyfileobj(source, partial, length=64 * 1024)
        Path(partial.name).replace(uploads / stored_name)


@router.post(
    "/upload",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    },
                },
            },
        },
    },
)
@limiter.limit(lambda: _upload_limit)
async def upload_file(request: Request) -> dict[str, object]:
    """Store one authenticated multipart upload and return its metadata."""
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(status_code=422, detail="Expected a multipart file")
    try:
        form = await _UploadParser(request).parse()
        try:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise HTTPException(status_code=422, detail="Expected a multipart file")
            if not file.filename:
                raise HTTPException(status_code=400, detail="No filename provided")
            size = file.size
            if not size:
                raise HTTPException(status_code=400, detail="Empty file")
            extension = Path(file.filename).suffix.lower()
            mime_type = _ALLOWED_EXTENSIONS.get(extension)
            if mime_type is None:
                raise HTTPException(status_code=400, detail="Unsupported file type")
            stored_name = f"{uuid.uuid4().hex}{extension}"
            await run_in_threadpool(_store_file, file.file, stored_name)
        finally:
            await form.close()
    except (MultiPartException, ClientDisconnect):
        raise HTTPException(status_code=400, detail="Invalid multipart upload") from None
    except OSError:
        logger.warning("Failed to save uploaded file")
        raise HTTPException(status_code=500, detail="Failed to save file") from None

    return ok(
        id=uuid.uuid4().hex[:12],
        filename=file.filename,
        stored_name=stored_name,
        url=f"/api/files/{stored_name}",
        size=size,
        mime_type=mime_type,
    )


# ---------------------------------------------------------------------------
# File serving endpoint
# ---------------------------------------------------------------------------


class _UploadResponse(FileResponse):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except OSError:
            raise RuntimeError("Failed to read uploaded file") from None


@router.get("/files/{filename}")
async def serve_file(filename: str) -> FileResponse:
    """Serve opaque and legacy upload references to authenticated callers."""
    name = Path(filename)
    extension = name.suffix.lower()
    if (
        filename != name.name
        or extension not in _ALLOWED_EXTENSIONS
        or not _STORED_STEM.fullmatch(name.stem)
    ):
        raise HTTPException(status_code=404, detail="File not found")

    try:
        uploads = get_uploads_dir()
        if uploads.is_symlink():
            raise HTTPException(status_code=404, detail="File not found")
        file_path = uploads / filename
        file_stat = file_path.lstat()
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="File not found") from None
    if not stat.S_ISREG(file_stat.st_mode):
        raise HTTPException(status_code=404, detail="File not found")

    return _UploadResponse(
        path=file_path,
        stat_result=file_stat,
        media_type=_ALLOWED_EXTENSIONS[extension],
        filename=f"attachment{extension}",
    )
