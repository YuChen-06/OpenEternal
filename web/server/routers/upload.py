"""File upload API routes."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from loguru import logger

from openeternal.infrastructure.config import get_config
from openeternal.infrastructure.paths import get_uploads_dir
from web.server.deps import ok
from web.server.rate_limit import limiter

router = APIRouter(prefix="/api", tags=["upload"])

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


def _validate_file(filename: str, size: int) -> str:
    """Validate file extension and size. Returns the MIME type."""
    ext = Path(filename).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {allowed}",
        )
    if size > _MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({size / 1024 / 1024:.1f} MB). Max size is {_MAX_FILE_SIZE / 1024 / 1024:.1f} MB.",
        )
    return _ALLOWED_EXTENSIONS[ext]


# ---------------------------------------------------------------------------
# Upload endpoint
# ---------------------------------------------------------------------------


@router.post("/upload")
@limiter.limit(lambda: _upload_limit)
async def upload_file(request: Request, file: UploadFile) -> dict[str, object]:
    """Accept a multipart file upload and store it in the uploads directory.

    Returns metadata: { id, filename, url, size, mime_type }.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    # Read full content to validate size before writing
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    mime_type = _validate_file(file.filename, len(content))

    # Sanitize filename: extract only the basename to prevent path traversal
    safe_name = Path(file.filename).name
    # Generate unique filename with UUID prefix
    unique_name = f"{uuid.uuid4().hex}_{safe_name}"
    # Ensure the stored name always has the correct extension
    stored_path = get_uploads_dir() / unique_name
    stored_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        stored_path.write_bytes(content)
    except OSError as e:
        logger.exception("Failed to write uploaded file")
        raise HTTPException(status_code=500, detail="Failed to save file") from e

    file_id = uuid.uuid4().hex[:12]
    logger.info("Uploaded file: {} ({} bytes)", unique_name, len(content))

    return ok(
        id=file_id,
        filename=file.filename,
        stored_name=unique_name,
        url=f"/api/files/{unique_name}",
        size=len(content),
        mime_type=mime_type,
    )


# ---------------------------------------------------------------------------
# File serving endpoint
# ---------------------------------------------------------------------------


@router.get("/files/{filename}")
async def serve_file(filename: str):
    """Serve an uploaded file by its stored filename.

    Security: resolves the path and ensures it stays within the uploads directory.
    """
    uploads = get_uploads_dir()
    file_path = (uploads / filename).resolve()

    # Prevent path traversal
    if not file_path.is_relative_to(uploads.resolve()):
        raise HTTPException(status_code=404, detail="File not found")

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    # Determine MIME type from extension
    ext = file_path.suffix.lower()
    media_type = _ALLOWED_EXTENSIONS.get(ext, "application/octet-stream")

    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=file_path.name,
    )
