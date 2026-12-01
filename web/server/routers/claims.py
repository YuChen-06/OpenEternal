"""Claims API routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from openeternal.infrastructure.db.models import ClaimORM

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from openeternal.core.recall.person_card import invalidate_person_card_cache
from openeternal.infrastructure.config import get_config
from web.server.deps import ReadOnlyCtx, ServiceCtx, ok, parse_ids_param, require_entity
from web.server.routers.db import require_admin
from web.server.schemas import AddClaimRequest

_config = get_config()
_pagination = _config.pagination if _config else None

router = APIRouter(prefix="/api/claims", tags=["claims"])


@router.get("/flagged")
def get_flagged_claims(
    ctx: ReadOnlyCtx,
    limit: int = Query(
        default=20, ge=1,
        le=_pagination.claims_max if _pagination else 100,
    ),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Get flagged claims with evidence details.

    Combines listClaims(state=flagged) + evidence batch fetch in one call.
    Returns claims with their associated evidence content.
    """
    result = ctx.list_claims(state="flagged", limit=limit, offset=offset)
    data = result.to_dict()

    # Collect all evidence IDs from flagged claims
    all_evidence_ids: set[str] = set()
    for claim in data.get("claims", []):
        all_evidence_ids.update(claim.get("evidence_ids", []))

    # Batch fetch evidence via single query (replaces N+1 per-ID lookups)
    evidence_map: dict[str, dict[str, Any]] = {}
    if all_evidence_ids:
        evidence_list = list(all_evidence_ids)[:100]  # Cap at 100
        evidence_rows = ctx.evidence_store.get_by_ids(evidence_list)
        for ev in evidence_rows:
            evidence_map[ev.id] = {
                "id": ev.id,
                "content": ev.content[:500] if ev.content else "",
                "source": ev.source,
                "type": ev.type,
                "captured_at": ev.captured_at,
            }

    # Enrich claims with evidence details
    for claim in data.get("claims", []):
        claim["evidence_details"] = [
            evidence_map[eid]
            for eid in claim.get("evidence_ids", [])
            if eid in evidence_map
        ]

    return ok(**data, evidence_count=len(evidence_map))


def _claim_summary(c: ClaimORM) -> dict[str, Any]:
    """Serialize a claim ORM row to a summary dict (common fields)."""
    return {
        "id": c.id,
        "entity_key": c.entity_key,
        "claim_type": c.claim_type,
        "content": c.content,
        "confidence": c.confidence,
        "state": c.state,
        "memory_level": getattr(c, "memory_level", "working"),
        "evidence_ids": c.evidence_ids_list() if hasattr(c, "evidence_ids_list") else [],
        "created_at": c.created_at,
    }


# -- Request models -----------------------------------------------------------


class UpdateClaimStateRequest(BaseModel):
    state: str = Field(
        ...,
        description="New state: active, superseded, flagged, incorrect, outdated",
        pattern="^(active|superseded|flagged|incorrect|outdated)$",
    )


class BatchUpdateStateRequest(BaseModel):
    claim_ids: list[str] = Field(..., min_length=1, max_length=100, description="Claim IDs to update")
    state: str = Field(
        ...,
        description="New state: active, superseded, flagged, incorrect, outdated",
        pattern="^(active|superseded|flagged|incorrect|outdated)$",
    )


class BatchDeleteRequest(BaseModel):
    claim_ids: list[str] = Field(..., min_length=1, max_length=100, description="Claim IDs to delete")


# -- Routes -------------------------------------------------------------------

# Static routes first to avoid {claim_id} path parameter conflicts.


@router.get("/search")
def search_claims(
    ctx: ReadOnlyCtx,
    q: str = Query(..., min_length=1, description="Content keyword to search"),
    entity_key: str | None = Query(default=None, description="Filter by entity_key"),
    claim_type: str | None = Query(default=None, description="Filter by claim_type"),
    state: str | None = Query(default=None, description="Filter by state"),
    limit: int = Query(
        default=20, ge=1,
        le=_pagination.claims_max if _pagination else 100,
    ),
) -> dict[str, Any]:
    """Full-text search claims by content keyword (FTS5 with ILIKE fallback)."""
    claims = ctx.claim_store.search_claims(
        q,
        entity_key=entity_key,
        claim_type=claim_type,
        state=state,
        limit=limit,
    )
    return ok(
        query=q,
        count=len(claims),
        claims=[_claim_summary(c) for c in claims],
    )


@router.get("/stats")
def claim_stats(ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Aggregate claim statistics: counts by state, type, memory_level, namespace."""
    return ok(**ctx.claim_store.claim_stats())


@router.get("")
def list_claims(
    ctx: ReadOnlyCtx,
    entity_key: str | None = Query(default=None),
    claim_type: str | None = Query(default=None),
    memory_level: str | None = Query(default=None),
    state: str | None = Query(default=None, description="Filter by claim state"),
    limit: int = Query(
        default=20, ge=1,
        le=_pagination.claims_max if _pagination else 100,
    ),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List claims with optional filters and pagination."""
    return ctx.list_claims(
        entity_key=entity_key,
        claim_type=claim_type,
        memory_level=memory_level,
        state=state,
        limit=limit,
        offset=offset,
    ).to_dict()


@router.get("/batch")
def get_claims_batch(
    ctx: ReadOnlyCtx,
    ids: str = Query(..., description="Comma-separated Claim IDs"),
) -> dict[str, Any]:
    """Batch fetch claims by IDs (max 100)."""
    id_list = parse_ids_param(ids)

    # Single batch query instead of N individual get_by_id calls
    rows = ctx.claim_store.get_by_ids(id_list)
    claims = [_claim_summary(c) for c in rows]

    return ok(
        claims=claims,
        found=len(claims),
        requested=len(id_list),
    )


@router.get("/entities")
def list_entity_keys(
    ctx: ReadOnlyCtx,
    prefix: str | None = Query(default=None),
    limit: int = Query(
        default=20, ge=1,
        le=_pagination.claims_max if _pagination else 100,
    ),
) -> dict[str, Any]:
    """List distinct entity_keys with claim counts, with optional prefix filter."""
    return ctx.list_entity_keys(
        prefix=prefix,
        limit=limit,
    ).to_dict()


@router.post("/batch-update-state", dependencies=[Depends(require_admin)])
def batch_update_state(
    ctx: ServiceCtx,
    req: BatchUpdateStateRequest,
) -> dict[str, Any]:
    """Batch update claim states."""
    invalidate_person_card_cache()  # claim state changes affect person cards
    return ctx.batch_update_claim_state(req.claim_ids, req.state).to_dict()


@router.post("/batch-delete", dependencies=[Depends(require_admin)])
def batch_delete_claims(
    ctx: ServiceCtx,
    req: BatchDeleteRequest,
) -> dict[str, Any]:
    """Batch soft-delete claims (state -> incorrect)."""
    invalidate_person_card_cache()  # claim deletions affect person cards
    return ctx.batch_delete_claims(req.claim_ids).to_dict()


@router.get("/audit")
def claim_audit(ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Audit claims for orphan references and consistency issues."""
    orphans = ctx.claim_store.find_orphan_claims(limit=100)
    flagged = ctx.claim_store.flagged_summary()
    return ok(
        orphan_claims=orphans,
        orphan_count=len(orphans),
        flagged_summary=flagged,
    )


class ReviewFlagsRequest(BaseModel):
    dismiss_reason: str | None = Field(
        default=None,
        description="Batch-dismiss flagged claims by reason category to active state.",
    )
    dry_run: bool = Field(default=False, description="Preview without modifying the database.")


@router.post("/review-flags", dependencies=[Depends(require_admin)])
def review_flags(
    ctx: ServiceCtx,
    req: ReviewFlagsRequest,
) -> dict[str, Any]:
    """Review and clean up flagged claims."""
    summary = ctx.claim_store.flagged_summary()
    dismiss_result = None
    if req.dismiss_reason:
        dismiss_result = ctx.claim_store.dismiss_by_reason(
            req.dismiss_reason, dry_run=req.dry_run,
        )
    cleanup_result = ctx.claim_store.cleanup_flagged_claims(dry_run=req.dry_run)
    return ok(
        summary=summary,
        cleanup=cleanup_result,
        dismiss=dismiss_result,
    )


@router.post("", dependencies=[Depends(require_admin)])
def add_claim(ctx: ServiceCtx, req: AddClaimRequest) -> dict[str, Any]:
    """Manually create a claim."""
    return ctx.add_claim(
        claim_type=req.claim_type,
        entity_key=req.entity_key,
        content=req.content,
        evidence_id=req.evidence_id,
        confidence=req.confidence,
    ).to_dict()


@router.get("/{claim_id}")
def get_claim(ctx: ReadOnlyCtx, claim_id: str) -> dict[str, Any]:
    """Get full details of a single claim."""
    claim = require_entity(ctx.claim_store.get_by_id(claim_id), "Claim")
    detail = _claim_summary(claim)
    detail.update({
        "evidence_ids": claim.evidence_ids_list(),
        "access_count": claim.access_count,
        "last_accessed_at": claim.last_accessed_at,
        "expires_at": claim.expires_at,
        "promoted_from": claim.promoted_from,
        "superseded_by": claim.superseded_by,
        "metadata": claim.metadata_dict(),
    })
    return ok(claim=detail)


@router.patch("/{claim_id}/state", dependencies=[Depends(require_admin)])
def update_claim_state(
    ctx: ServiceCtx,
    claim_id: str,
    req: UpdateClaimStateRequest,
) -> dict[str, Any]:
    """Update the state of a claim."""
    require_entity(ctx.claim_store.get_by_id(claim_id), "Claim")
    ctx.claim_store.update_state(claim_id, req.state)
    invalidate_person_card_cache()
    return ok(claim_id=claim_id, new_state=req.state)


@router.delete("/{claim_id}", dependencies=[Depends(require_admin)])
def delete_claim(ctx: ServiceCtx, claim_id: str) -> dict[str, Any]:
    """Soft-delete a claim (state -> 'incorrect')."""
    require_entity(ctx.claim_store.get_by_id(claim_id), "Claim")
    ctx.claim_store.update_state(claim_id, new_state="incorrect")
    return ok(claim_id=claim_id, new_state="incorrect")
