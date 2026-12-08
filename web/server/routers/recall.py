"""Person recall + ingest + tag + feedback API routes."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from openeternal.core.recall.person_card import invalidate_person_card_cache
from openeternal.infrastructure.paths import get_data_dir
from openeternal.interfaces.errors import ServiceError
from web.server.deps import ServiceCtx, ok, validate_file_path
from web.server.rate_limit import limiter
from web.server.routers.db import require_admin
from web.server.schemas import IngestFileRequest, RecallFeedbackRequest, TagPersonRequest

router = APIRouter(prefix="/api", tags=["recall"])
logger = logging.getLogger(__name__)


@router.get("/persons/{name}/card")
def get_person_card(
    ctx: ServiceCtx,
    name: str,
    max_claims: int = Query(default=20, ge=1, le=100),
    include_session: bool = Query(default=False),
    track_access: bool = Query(default=False),
    limit_neighbor_claims: int = Query(default=0, ge=0, le=50),
    include_timeline: bool = Query(default=False, description="Include timeline data"),
    include_category_suggestions: bool = Query(default=False, description="Include category suggestions"),
    timeline_granularity: str = Query(
        default="day", description="Timeline bucket granularity: day or month",
    ),
    timeline_bucket_limit: int = Query(default=10, ge=1, le=50),
    graph_depth: int = Query(default=1, ge=1, le=5, description="Graph traversal depth"),
    min_confidence: float | None = Query(
        default=None, ge=0.0, le=1.0,
        description="Filter claims by minimum confidence (0.0-1.0)",
    ),
    claim_type: str | None = Query(
        default=None, description="Filter by claim type (e.g. fact, preference, event)",
    ),
) -> dict[str, Any]:
    """Get person memory card."""
    return ctx.recall_person(
        person_name=name,
        max_claims=max_claims,
        include_session=include_session,
        track_access=track_access,
        limit_neighbor_claims=limit_neighbor_claims,
        include_timeline=include_timeline,
        include_category_suggestions=include_category_suggestions,
        timeline_granularity=timeline_granularity,
        timeline_bucket_limit=timeline_bucket_limit,
        graph_depth=graph_depth,
        min_confidence=min_confidence,
        claim_type=claim_type,
    ).to_dict()


@router.post("/recall/feedback")
def recall_feedback(
    ctx: ServiceCtx,
    req: RecallFeedbackRequest,
) -> dict[str, Any]:
    """Record user feedback on a claim to improve recall quality."""
    return ctx.recall_feedback(
        claim_id=req.claim_id,
        signal=req.feedback,
    ).to_dict()


@router.post("/ingest", dependencies=[Depends(require_admin)])
@limiter.limit("20/minute")
async def ingest_file(request: Request, ctx: ServiceCtx, req: IngestFileRequest) -> dict[str, Any]:
    """Import a file into the Evidence store."""
    # Security: restrict file_path to within the data directory
    data_dir = get_data_dir().resolve()
    target = validate_file_path(req.file_path, data_dir)
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    invalidate_person_card_cache()  # new evidence may affect any person card
    try:
        return ctx.ingest_file(
            file_path=req.file_path,
            source_type=req.source_type,
        ).to_dict()
    except ServiceError as exc:
        raise type(exc)("Ingest failed") from None


@router.post("/tag")
def tag_person(ctx: ServiceCtx, req: TagPersonRequest) -> dict[str, Any]:
    """Tag or untag an evidence-person association."""
    invalidate_person_card_cache(req.person_key)
    return ctx.tag_person(
        evidence_id=req.evidence_id,
        person_key=req.person_key,
        remove=req.remove,
    ).to_dict()


class BatchIngestRequest(BaseModel):
    file_paths: list[str] = Field(..., min_length=1, max_length=20, description="List of file paths to ingest")
    source_type: str = Field(default="file", description="Data source type")


@router.post("/ingest/batch", dependencies=[Depends(require_admin)])
@limiter.limit("10/minute")
async def ingest_batch(request: Request, ctx: ServiceCtx, req: BatchIngestRequest) -> dict[str, Any]:
    """Ingest multiple files into the Evidence store.

    Returns per-file success/failure status.
    """
    data_dir = get_data_dir().resolve()
    results: list[dict[str, Any]] = []
    success_count = 0
    failure_count = 0

    for file_path in req.file_paths:
        try:
            target = Path(file_path).expanduser().resolve()
            if not target.is_relative_to(data_dir):
                results.append({
                    "file_path": file_path,
                    "success": False,
                    "error": "file_path must be within the data directory",
                })
                failure_count += 1
                continue

            if target.is_symlink():
                results.append({
                    "file_path": file_path,
                    "success": False,
                    "error": "Symlinks are not allowed",
                })
                failure_count += 1
                continue

            if not target.exists():
                results.append({
                    "file_path": file_path,
                    "success": False,
                    "error": "File not found",
                })
                failure_count += 1
                continue

            result = ctx.ingest_file(file_path=file_path, source_type=req.source_type)
            results.append({
                "file_path": file_path,
                "success": True,
                "evidence_id": result.to_dict().get("evidence_id"),
            })
            success_count += 1

        except Exception:
            logger.warning("Ingest failed")
            results.append({
                "file_path": file_path,
                "success": False,
                "error": "Ingest failed",
            })
            failure_count += 1

    if success_count > 0:
        invalidate_person_card_cache()

    return ok(
        total=len(req.file_paths),
        success_count=success_count,
        failure_count=failure_count,
        results=results,
    )
