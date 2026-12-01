"""Evidence search + export API routes."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from openeternal.infrastructure.db.models import EvidenceORM

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.responses import Response

from openeternal.infrastructure.config import get_config
from openeternal.interfaces.errors import NotFoundError
from web.server.deps import ReadOnlyCtx, ServiceCtx, ok, parse_ids_param
from web.server.routers.db import require_admin

logger = logging.getLogger(__name__)

_config = get_config()
_pagination = _config.pagination if _config else None

router = APIRouter(prefix="/api/evidence", tags=["evidence"])


@router.get("/search")
def search_evidence(
    ctx: ReadOnlyCtx,
    query: str = Query(..., min_length=1),
    source_type: str | None = Query(default=None),
    limit: int = Query(
        default=10, ge=1,
        le=_pagination.evidence_max if _pagination else 100,
    ),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Search evidence by keyword."""
    return ctx.search_evidence(
        query=query,
        source_type=source_type,
        limit=limit,
        offset=offset,
    ).to_dict()


@router.get("/list")
def list_evidence(
    ctx: ReadOnlyCtx,
    limit: int = Query(
        default=20, ge=1,
        le=_pagination.evidence_max if _pagination else 100,
        description="Page size",
    ),
    offset: int = Query(default=0, ge=0, description="Offset (ignored when cursor is set)"),
    cursor: str | None = Query(default=None, description="Keyset cursor: last seen evidence ID"),
    source_type: str | None = Query(default=None, description="Filter by evidence type"),
    since: str | None = Query(default=None, description="Start date (YYYY-MM-DD)"),
    until: str | None = Query(default=None, description="End date (YYYY-MM-DD)"),
) -> dict[str, Any]:
    """List evidence with keyset pagination (cursor) or offset pagination."""
    return ctx.list_evidence(
        limit=limit,
        offset=offset,
        cursor=cursor,
        source_type=source_type,
        since=since,
        until=until,
    ).to_dict()


# ---------------------------------------------------------------------------
# Text ingestion
# ---------------------------------------------------------------------------


class TextIngestRequest(BaseModel):
    """Request to add text content as evidence."""
    text: str = Field(..., min_length=1, max_length=100_000, description="Text content")
    source_type: str = Field(default="text", description="Evidence type")


@router.post("/text")
def add_evidence_text(ctx: ServiceCtx, req: TextIngestRequest) -> dict[str, Any]:
    """Add text content as evidence."""
    return ctx.ingest_text(req.text, req.source_type).to_dict()


# ---------------------------------------------------------------------------
# Evidence export (must be before /{evidence_id} to avoid route shadowing)
# ---------------------------------------------------------------------------

_EXPORT_PAGE_SIZE = 200


def _evidence_to_dict(ev: EvidenceORM) -> dict[str, Any]:
    """Serialize an EvidenceORM row for export."""
    return {
        "id": ev.id,
        "content": ev.content,
        "source": ev.source,
        "type": ev.type,
        "captured_at": ev.captured_at,
        "ingested_at": ev.ingested_at,
        "metadata": ev.metadata_dict(),
    }


_EXPORT_MAX_RECORDS = 50_000


@router.get("/export")
def export_evidence(
    ctx: ReadOnlyCtx,
    export_format: str = Query(
        default="json", alias="format",
        description="Export format: json or jsonl",
    ),
    source_type: str | None = Query(default=None, description="Filter by evidence type"),
    since: str | None = Query(default=None, description="Start date (YYYY-MM-DD)"),
    until: str | None = Query(default=None, description="End date (YYYY-MM-DD)"),
) -> Response:
    """Export filtered evidence as downloadable JSON or JSONL.

    Collects matching evidence eagerly, then returns the serialized
    result with the appropriate Content-Type header. Capped at
    ``_EXPORT_MAX_RECORDS`` to prevent unbounded memory usage;
    use ``/api/evidence/list`` with pagination for larger datasets.
    """
    if export_format not in ("json", "jsonl"):
        raise HTTPException(status_code=400, detail="format must be 'json' or 'jsonl'")

    store = ctx.evidence_store

    # Collect matching evidence eagerly (session is open during this block)
    all_rows: list[dict[str, Any]] = []
    offset = 0
    while len(all_rows) < _EXPORT_MAX_RECORDS:
        remaining = _EXPORT_MAX_RECORDS - len(all_rows)
        page = store.list_evidence(
            limit=min(_EXPORT_PAGE_SIZE, remaining),
            offset=offset,
            source_type=source_type,
            since=since,
            until=until,
        )
        if not page:
            break
        for ev in page:
            all_rows.append(_evidence_to_dict(ev))
        offset += len(page)
        if len(page) < _EXPORT_PAGE_SIZE:
            break

    media_type = "application/json" if export_format == "json" else "application/x-ndjson"

    if export_format == "json":
        payload = json.dumps(all_rows, ensure_ascii=False)
        return Response(content=payload, media_type=media_type)

    # JSONL: one object per line
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in all_rows)
    return Response(content=lines, media_type=media_type)


# ---------------------------------------------------------------------------
# Batch operations (must be before /{evidence_id} to avoid route shadowing)
# ---------------------------------------------------------------------------


class BatchDeleteEvidenceRequest(BaseModel):
    evidence_ids: list[str] = Field(..., min_length=1, max_length=100, description="Evidence IDs to delete")


@router.post("/batch-delete", dependencies=[Depends(require_admin)])
def batch_delete_evidence(
    ctx: ServiceCtx,
    req: BatchDeleteEvidenceRequest,
) -> dict[str, Any]:
    """Batch soft-delete evidence records."""
    return ctx.batch_delete_evidence(req.evidence_ids).to_dict()


# ---------------------------------------------------------------------------
# Batch fetch by IDs
# ---------------------------------------------------------------------------


@router.get("/batch")
def get_evidence_batch(
    ctx: ReadOnlyCtx,
    ids: str = Query(..., description="Comma-separated Evidence IDs"),
) -> dict[str, Any]:
    """Batch fetch evidence by IDs (max 100)."""
    id_list = parse_ids_param(ids)

    # Single batch query instead of N individual lookups
    rows = ctx.evidence_store.get_by_ids(id_list[:100])
    evidence_list = [
        {
            "id": ev.id,
            "content": ev.content,
            "source": ev.source,
            "type": ev.type,
            "captured_at": ev.captured_at,
            "ingested_at": ev.ingested_at,
            "is_deleted": bool(ev.is_deleted),
            "deleted_at": ev.deleted_at,
            "metadata": ev.metadata_dict(),
        }
        for ev in rows
    ]

    return ok(
        evidence=evidence_list,
        found=len(evidence_list),
        requested=len(id_list),
    )


# ---------------------------------------------------------------------------
# Single evidence CRUD
# ---------------------------------------------------------------------------


class _VectorSearchRequest(BaseModel):
    query: str
    limit: int = 10


@router.post("/vector-search")
def evidence_vector_search(req: _VectorSearchRequest) -> dict[str, Any]:
    """Search evidence via semantic vector similarity using mem0."""
    try:
        from openeternal.adapters.mem0_adapter import Mem0Adapter, load_mem0_config

        cfg = load_mem0_config()
        adapter = Mem0Adapter(cfg)
        claims = adapter.search_memories(query=req.query)
        results = []
        for c in claims[: req.limit]:
            results.append(
                {
                    "id": c.id,
                    "type": "claim_vector",
                    "source": f"mem0:{c.entity_key}",
                    "captured_at": c.created_at,
                    "content": c.content[:200],
                    "score": round(c.confidence, 4),
                }
            )
        return ok(
            query=req.query,
            count=len(results),
            results=results,
        )
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Vector search failed: %s", exc, exc_info=True)
        from fastapi import HTTPException as _Exc

        raise _Exc(
            status_code=503,
            detail="Vector search unavailable. Please try again later.",
        ) from exc


@router.get("/{evidence_id}")
def get_evidence_detail(
    ctx: ReadOnlyCtx,
    evidence_id: str,
) -> dict[str, Any]:
    """Get full detail of a single evidence record."""
    try:
        return ctx.get_evidence_detail(evidence_id).to_dict()
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Evidence not found")
    except Exception as e:
        logger.exception("Failed to get evidence %s", evidence_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/{evidence_id}", dependencies=[Depends(require_admin)])
def delete_evidence(
    ctx: ServiceCtx,
    evidence_id: str,
) -> dict[str, Any]:
    """Soft-delete an evidence record."""
    try:
        return ctx.delete_evidence(evidence_id).to_dict()
    except Exception:
        raise HTTPException(status_code=404, detail="Evidence not found")
