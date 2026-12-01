"""Graph API routes — claim relations, neighbors, conflicts, paths."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from web.server.deps import ReadOnlyCtx, ServiceCtx, ok
from web.server.routers.db import require_admin
from web.server.schemas import AddRelationRequest

router = APIRouter(prefix="/api/graph", tags=["graph"])


# -- Response models for stats/audit --


class GraphStatsResponse(BaseModel):
    total_claims: int
    total_relations: int
    by_type: dict[str, int]
    avg_confidence: float | None
    top_connected: list[dict[str, Any]]
    orphan_claims: int
    top_entities: list[dict[str, Any]] | None = None
    recent_activity: dict[str, Any] | None = None


class GraphAuditResponse(BaseModel):
    low_confidence_count: int
    contradictions_count: int
    no_evidence_count: int
    total_relations: int


@router.get("/neighbors")
def graph_neighbors(
    ctx: ReadOnlyCtx,
    claim_id: str = Query(..., description="Claim ID to query"),
    depth: int = Query(default=1, ge=1, le=5, description="Traversal depth"),
    relation_type: str | None = Query(default=None, description="Filter by relation type"),
    direction: str = Query(
        default="both",
        description="Direction: out, in, or both",
        pattern="^(out|in|both)$",
    ),
) -> dict[str, Any]:
    """Query graph neighbors of a claim."""
    return ctx.graph_neighbors(
        claim_id=claim_id,
        depth=depth,
        relation_type=relation_type,
        direction=direction,
    ).to_dict()


@router.get("/explain")
def graph_explain(
    ctx: ReadOnlyCtx,
    claim_id: str = Query(..., description="Claim ID to explain"),
    depth: int = Query(default=1, ge=1, le=5),
    relation_type: str | None = Query(default=None),
) -> dict[str, Any]:
    """Explain graph relations of a claim."""
    return ctx.graph_explain(
        claim_id=claim_id,
        depth=depth,
        relation_type=relation_type,
    ).to_dict()


@router.get("/conflicts")
def graph_explain_conflicts(
    ctx: ReadOnlyCtx,
    claim_id: str = Query(..., description="Claim ID to analyze"),
    depth: int = Query(default=1, ge=1, le=5),
) -> dict[str, Any]:
    """Explain conflicting relations of a claim."""
    return ctx.graph_explain_conflicts(
        claim_id=claim_id,
        depth=depth,
    ).to_dict()


@router.get("/paths")
def graph_paths(
    ctx: ReadOnlyCtx,
    source_claim_id: str = Query(..., description="Source claim ID"),
    target_claim_id: str = Query(..., description="Target claim ID"),
    depth: int = Query(default=3, ge=1, le=10),
    max_paths: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    """Find graph paths between two claims."""
    return ctx.graph_paths(
        source_claim_id=source_claim_id,
        target_claim_id=target_claim_id,
        depth=depth,
        max_paths=max_paths,
    ).to_dict()


@router.post("/relations")
def add_relation(ctx: ServiceCtx, req: AddRelationRequest) -> dict[str, Any]:
    """Create a graph relation between two claims."""
    return ctx.add_relation(
        source_claim_id=req.source_claim_id,
        target_claim_id=req.target_claim_id,
        relation_type=req.relation_type,
        confidence=req.confidence,
        evidence_ids=req.evidence_ids,
    ).to_dict()


class _PruneRequest(BaseModel):
    min_confidence: float = Field(..., ge=0.0, le=1.0)
    dry_run: bool = Field(default=True)


@router.post("/prune", dependencies=[Depends(require_admin)])
def graph_prune(req: _PruneRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Remove low-confidence relations below threshold."""
    from openeternal.infrastructure.db.graph_store import GraphStore

    store = GraphStore(ctx.session)
    result = store.prune_low_confidence_relations(
        req.min_confidence,
        dry_run=req.dry_run,
    )
    return ok(
        action="prune",
        pruned_count=result["pruned_count"],
        remaining_count=result["remaining_count"],
        threshold=result["threshold"],
    )


@router.get("/stats", response_model=GraphStatsResponse)
def graph_stats(ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Return graph statistics: totals, type breakdown, avg confidence, top nodes, orphans.

    Enhanced with top entities by relation count and recent activity metrics.
    Consolidated queries: 9 original queries reduced to 6.
    """
    from datetime import timedelta, timezone

    from sqlalchemy import func, text

    from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM
    from openeternal.utils.time import utc_now_iso

    session = ctx.session

    # Query 1: Combined counts from both tables (replaces 3 separate scalar queries)
    counts_result = session.execute(
        text(
            "SELECT "
            "  (SELECT COUNT(*) FROM claim WHERE state = 'active') AS total_claims, "
            "  (SELECT COUNT(*) FROM claim_relations) AS total_relations, "
            "  (SELECT AVG(confidence) FROM claim_relations) AS avg_confidence"
        )
    ).fetchone()
    total_claims: int = counts_result[0] or 0
    total_relations: int = counts_result[1] or 0
    avg_confidence: float | None = round(float(counts_result[2]), 4) if counts_result[2] is not None else None

    # Query 2: Relations by type
    type_rows = (
        session.query(ClaimRelationORM.relation_type, func.count(ClaimRelationORM.id))
        .group_by(ClaimRelationORM.relation_type)
        .all()
    )
    by_type: dict[str, int] = {row[0]: row[1] for row in type_rows}

    # Query 3: Top connected claims (by relation endpoint count)
    # Combine source + target counts via UNION ALL
    combined = session.execute(
        text(
            "SELECT claim_id, SUM(cnt) AS total FROM ("
            "  SELECT source_claim_id AS claim_id, COUNT(*) AS cnt"
            "  FROM claim_relations GROUP BY source_claim_id"
            "  UNION ALL"
            "  SELECT target_claim_id AS claim_id, COUNT(*) AS cnt"
            "  FROM claim_relations GROUP BY target_claim_id"
            ") GROUP BY claim_id ORDER BY total DESC LIMIT 10"
        )
    ).fetchall()

    top_connected = [{"id": row[0], "entity_key": row[0], "count": row[1]} for row in combined]

    # Query 4: Orphan claims: active claims with no relations (single SQL count)
    orphan_claims: int = session.execute(
        text(
            "SELECT COUNT(*) FROM claim c "
            "WHERE c.state = 'active' "
            "AND c.id NOT IN ("
            "  SELECT source_claim_id FROM claim_relations "
            "  UNION "
            "  SELECT target_claim_id FROM claim_relations"
            ")"
        )
    ).scalar() or 0

    # Query 5: Top entities by claim count with their relation counts
    entity_relation_query = session.execute(
        text(
            "SELECT c.entity_key, COUNT(DISTINCT c.id) AS claim_count, "
            "COUNT(DISTINCT r.id) AS relation_count "
            "FROM claim c "
            "LEFT JOIN claim_relations r ON c.id = r.source_claim_id OR c.id = r.target_claim_id "
            "WHERE c.state = 'active' "
            "GROUP BY c.entity_key "
            "ORDER BY claim_count DESC LIMIT 10"
        )
    ).fetchall()

    top_entities = [
        {
            "entity_key": row[0],
            "claim_count": row[1],
            "relation_count": row[2],
        }
        for row in entity_relation_query
    ]

    # Query 6: Recent activity — combine 7d and 30d into a single query
    now = utc_now_iso()
    try:
        from datetime import datetime

        now_dt = datetime.fromisoformat(now)
    except (ValueError, TypeError):
        now_dt = datetime.now(timezone.utc)

    cutoff_7d = (now_dt - timedelta(days=7)).isoformat()
    cutoff_30d = (now_dt - timedelta(days=30)).isoformat()

    recent_row = session.execute(
        text(
            "SELECT "
            "  SUM(CASE WHEN created_at >= :cutoff_7d THEN 1 ELSE 0 END) AS recent_7d, "
            "  SUM(CASE WHEN created_at >= :cutoff_30d THEN 1 ELSE 0 END) AS recent_30d "
            "FROM claim_relations"
        ),
        {"cutoff_7d": cutoff_7d, "cutoff_30d": cutoff_30d},
    ).fetchone()

    recent_activity = {
        "relations_last_7d": recent_row[0] or 0,
        "relations_last_30d": recent_row[1] or 0,
    }

    return ok(
        total_claims=total_claims,
        total_relations=total_relations,
        by_type=by_type,
        avg_confidence=avg_confidence,
        top_connected=top_connected,
        orphan_claims=orphan_claims,
        top_entities=top_entities,
        recent_activity=recent_activity,
    )


@router.get("/audit", response_model=GraphAuditResponse)
def graph_audit(ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Return relation quality stats: low confidence, contradictions, missing evidence."""
    from sqlalchemy import func

    from openeternal.infrastructure.db.models import ClaimRelationORM

    session = ctx.session

    total_relations: int = session.query(func.count(ClaimRelationORM.id)).scalar() or 0

    # Low confidence relations (confidence < 0.3)
    low_confidence_count: int = (
        session.query(func.count(ClaimRelationORM.id))
        .filter(ClaimRelationORM.confidence < 0.3)
        .scalar()
        or 0
    )

    # Contradictions count
    contradictions_count: int = (
        session.query(func.count(ClaimRelationORM.id))
        .filter(ClaimRelationORM.relation_type == "CONTRADICTS")
        .scalar()
        or 0
    )

    # Relations without evidence (evidence_ids is NULL or empty)
    no_evidence_count: int = (
        session.query(func.count(ClaimRelationORM.id))
        .filter(
            (ClaimRelationORM.evidence_ids.is_(None))
            | (ClaimRelationORM.evidence_ids == "")
        )
        .scalar()
        or 0
    )

    return ok(
        low_confidence_count=low_confidence_count,
        contradictions_count=contradictions_count,
        no_evidence_count=no_evidence_count,
        total_relations=total_relations,
    )
