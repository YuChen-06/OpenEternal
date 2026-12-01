"""Memory management API routes — stats, list, promote, demote, candidates, inspect, transitions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from openeternal.core.memory.multi_level import MemoryLevelManager
    from openeternal.infrastructure.db.claim_store import ClaimStore

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from openeternal.core.recall.card_helpers import (
    decision_basis_payload as _decision_basis_payload,
    inspection_actions_payload as _inspection_actions_payload,
    memory_claim_payload as _claim_payload,
)
from web.server.deps import ReadOnlyCtx, ServiceCtx, ok, require_entity
from web.server.routers.db import require_admin

router = APIRouter(prefix="/api/memory", tags=["memory"])

# ---------------------------------------------------------------------------
# Level ordering (for promote/demote)
# ---------------------------------------------------------------------------

_LEVEL_ORDER = ["session", "working", "long_term"]


def _next_level(current: str, direction: int) -> str | None:
    """Return the adjacent level in *direction* (+1 = promote, -1 = demote)."""
    try:
        idx = _LEVEL_ORDER.index(current)
    except ValueError:
        return None
    target = idx + direction
    if target < 0 or target >= len(_LEVEL_ORDER):
        return None
    return _LEVEL_ORDER[target]


# ---------------------------------------------------------------------------
# GET /api/memory/stats
# ---------------------------------------------------------------------------


@router.get("/stats")
def memory_stats(ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Return memory level distribution, state distribution, and total claim count."""
    level_dist = ctx.claim_store.stats_by_level()
    state_dist = ctx.claim_store.stats_by_state()
    total = sum(level_dist.values())
    return ok(
        total_claims=total,
        by_level=level_dist,
        by_state=state_dist,
    )


# ---------------------------------------------------------------------------
# GET /api/memory/list
# ---------------------------------------------------------------------------


@router.get("/list")
def list_by_level(
    ctx: ReadOnlyCtx,
    level: str = Query(default="working", description="Memory level: session|working|long_term"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List claims at a specific memory level."""
    if level not in _LEVEL_ORDER:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid level: {level}. Must be one of {_LEVEL_ORDER}",
        )

    result = ctx.list_claims(memory_level=level, limit=limit, offset=offset)
    return result.to_dict()


# ---------------------------------------------------------------------------
# POST /api/memory/promote
# ---------------------------------------------------------------------------


class _LevelChangeRequest(BaseModel):
    claim_id: str
    to_level: str | None = None  # None = auto (next level in direction)


def _change_level(
    req: _LevelChangeRequest,
    ctx: ServiceCtx,
    *,
    direction: int,
    verb: str,
    at_edge_msg: str,
) -> dict[str, Any]:
    """Shared logic for promote (+1) / demote (-1)."""
    claim = require_entity(ctx.claim_store.get_by_id(req.claim_id), "Claim")

    current = claim.memory_level
    target = req.to_level or _next_level(current, direction)
    if target is None:
        raise HTTPException(status_code=400, detail=at_edge_msg.format(current=current))
    if target not in _LEVEL_ORDER:
        raise HTTPException(status_code=400, detail=f"Invalid target level: {target}")

    kwargs: dict[str, Any] = {"new_level": target, "reason": "user_action"}
    if direction > 0:
        kwargs["promoted_from"] = current

    result = ctx.claim_store.set_memory_level(req.claim_id, **kwargs)
    return ok(
        changed=result.changed,
        claim_id=req.claim_id,
        from_level=result.previous_level,
        to_level=result.current_level,
    )


@router.post("/promote", dependencies=[Depends(require_admin)])
def promote_claim(req: _LevelChangeRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Promote a claim to a higher memory level."""
    return _change_level(
        req, ctx, direction=+1, verb="promote",
        at_edge_msg="Cannot promote from '{current}' — already at highest level",
    )


@router.post("/demote", dependencies=[Depends(require_admin)])
def demote_claim(req: _LevelChangeRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Demote a claim to a lower memory level."""
    return _change_level(
        req, ctx, direction=-1, verb="demote",
        at_edge_msg="Cannot demote from '{current}' — already at lowest level",
    )


# ---------------------------------------------------------------------------
# POST /api/memory/maintain
# ---------------------------------------------------------------------------


class _MaintainRequest(BaseModel):
    promote_limit: int = 50
    demote_limit: int = 200


@router.post("/maintain", dependencies=[Depends(require_admin)])
def memory_maintain(req: _MaintainRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Run a single maintenance cycle: promote eligible, demote stale, expire sessions."""
    from openeternal.core.memory.multi_level import run_maintenance_cycle
    from openeternal.infrastructure.db.memory_store import SessionMemoryStore

    session_store = SessionMemoryStore(ctx.session)
    result = run_maintenance_cycle(
        claim_store=ctx.claim_store,
        session_memory_store=session_store,
        promote_limit=req.promote_limit,
        demote_limit=req.demote_limit,
    )
    return ok(action="maintain", **result.to_dict())


# ---------------------------------------------------------------------------
# GET /api/memory/candidates
# ---------------------------------------------------------------------------


def _skip_entry(row: object, reason: str, inspection: object) -> dict[str, object]:
    """Build a skipped-candidate dict with consistent shape."""
    return {
        "claim_id": getattr(row, "id", ""),
        "reason": reason,
        "eligible_actions": getattr(inspection, "eligible_actions", []),
        "actions": _inspection_actions_payload(inspection),
    }


@router.get("/candidates")
def list_memory_candidates(
    ctx: ReadOnlyCtx,
    action: str = Query(description="promote or demote"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """List claims eligible for auto-promote or auto-demote."""
    if action not in {"promote", "demote"}:
        raise HTTPException(status_code=400, detail="action must be 'promote' or 'demote'")

    from openeternal.core.memory.multi_level import MemoryLevelManager

    store = ctx.claim_store
    manager = MemoryLevelManager()

    if action == "promote":
        rows = store.list_promotion_candidates(
            promote_after_accesses=manager.policy.promote_after_accesses,
            promote_after_days=manager.policy.promote_after_days,
            min_confidence_for_promote=manager.policy.min_confidence_for_promote,
            limit=limit,
        )
    else:
        rows = store.list_stale_for_demotion(
            days_since_access=manager.policy.demote_after_days_no_access,
            limit=limit,
        )


    candidates: list[dict[str, object]] = []
    for row in rows:
        inspection = manager.inspect_claim(row)
        if action not in inspection.eligible_actions:
            continue
        candidates.append({
            **inspection.to_dict(),
            "claim": _claim_payload(row),
        })

    return ok(
        action=action,
        count=len(candidates),
        candidates=candidates,
    )


# ---------------------------------------------------------------------------
# POST /api/memory/promote-candidates
# ---------------------------------------------------------------------------


class _PromoteCandidatesRequest(BaseModel):
    limit: int = 50
    dry_run: bool = False


@router.post("/promote-candidates", dependencies=[Depends(require_admin)])
def promote_memory_candidates(req: _PromoteCandidatesRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Batch auto-promote eligible claims to higher memory level."""
    from openeternal.core.memory.multi_level import MemoryLevelManager

    store = ctx.claim_store
    manager = MemoryLevelManager()

    rows = store.list_promotion_candidates(
        promote_after_accesses=manager.policy.promote_after_accesses,
        promote_after_days=manager.policy.promote_after_days,
        min_confidence_for_promote=manager.policy.min_confidence_for_promote,
        limit=req.limit,
    )

    promoted: list[dict[str, object]] = []
    unchanged: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []

    for row in rows:
        result = _try_promote_row(
            row, store=store, manager=manager, ctx=ctx, dry_run=req.dry_run,
        )
        {"promoted": promoted, "unchanged": unchanged, "skipped": skipped}[result["bucket"]].append(result["entry"])

    return ok(
        action="promote_candidates",
        dry_run=req.dry_run,
        limit=req.limit,
        evaluated=len(rows),
        promoted_count=len(promoted),
        unchanged_count=len(unchanged),
        skipped_count=len(skipped),
        promoted=promoted,
        unchanged=unchanged,
        skipped=skipped,
    )


def _try_promote_row(
    row: object,
    *,
    store: ClaimStore,
    manager: MemoryLevelManager,
    ctx: ServiceCtx,
    dry_run: bool,
) -> dict[str, Any]:
    """Evaluate one row for promotion. Returns {"bucket": ..., "entry": ...}."""
    inspection = manager.inspect_claim(row)
    promote_action = inspection.actions["promote"]
    demote_action = inspection.actions["demote"]

    if not promote_action.eligible:
        return {"bucket": "skipped", "entry": _skip_entry(row, "no_longer_eligible_for_promotion", inspection)}
    if demote_action.eligible:
        return {"bucket": "skipped", "entry": _skip_entry(row, "demote_also_eligible", inspection)}

    target_level = promote_action.suggested_next_level
    if target_level is None:
        return {"bucket": "skipped", "entry": _skip_entry(row, "no_higher_level_available", inspection)}

    if dry_run:
        return {"bucket": "promoted", "entry": {
            "claim_id": row.id,
            "from_level": row.memory_level,
            "to_level": target_level.value if hasattr(target_level, "value") else str(target_level),
            "decision_basis": _decision_basis_payload(promote_action),
            "dry_run": True,
        }}

    result = store.set_memory_level(
        row.id,
        new_level=target_level,
        reason="operator_promote_candidates",
        triggered_by="web_batch",
        decision_basis=_decision_basis_payload(promote_action),
        promoted_from=getattr(row, "promoted_from", None),
    )
    if result.changed:
        return {"bucket": "promoted", "entry": {
            "claim_id": row.id,
            "from_level": result.previous_level,
            "to_level": result.current_level,
            "decision_basis": _decision_basis_payload(promote_action),
        }}

    ctx.session.expire_all()
    refreshed = store.get_by_id(row.id)
    refreshed_inspection = manager.inspect_claim(refreshed) if refreshed is not None else None
    return {"bucket": "unchanged", "entry": {
        "claim_id": row.id,
        "from_level": result.previous_level,
        "to_level": result.current_level,
        "reason": "level_changed_before_apply",
        "actions": _inspection_actions_payload(refreshed_inspection) if refreshed_inspection is not None else {},
    }}


# ---------------------------------------------------------------------------
# GET /api/memory/inspect/{claim_id}
# ---------------------------------------------------------------------------


@router.get("/inspect/{claim_id}")
def inspect_memory(claim_id: str, ctx: ReadOnlyCtx) -> dict[str, Any]:
    """Inspect single claim memory state detail."""
    from openeternal.core.memory.multi_level import MemoryLevelManager

    store = ctx.claim_store
    row = require_entity(store.get_by_id(claim_id), "Claim")

    inspection = MemoryLevelManager().inspect_claim(row)


    return ok(**inspection.to_dict(), claim=_claim_payload(row))


# ---------------------------------------------------------------------------
# GET /api/memory/transitions
# ---------------------------------------------------------------------------


@router.get("/transitions")
def list_memory_transitions(
    ctx: ReadOnlyCtx,
    claim_id: str | None = Query(default=None),
    reason: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    days: int | None = Query(default=None, ge=1),
    since: str | None = Query(default=None),
    until: str | None = Query(default=None),
) -> dict[str, Any]:
    """View memory level change history."""
    rows = ctx.claim_store.list_transitions(
        claim_id=claim_id,
        reason=reason,
        limit=limit,
        days=days,
        since=since,
        until=until,
    )
    transitions = [
        {
            "id": row.id,
            "claim_id": row.claim_id,
            "from_level": row.from_level,
            "to_level": row.to_level,
            "reason": row.reason,
            "triggered_by": row.triggered_by,
            "decision_basis": row.decision_basis_dict(),
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return ok(
        count=len(transitions),
        transitions=transitions,
    )


# ---------------------------------------------------------------------------
# POST /api/memory/dream
# ---------------------------------------------------------------------------


class _CleanupRequest(BaseModel):
    level: str = "session"
    days_no_access: int | None = None


@router.post("/cleanup", dependencies=[Depends(require_admin)])
def memory_cleanup(req: _CleanupRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Clean up expired sessions and stale working-level claims."""
    from openeternal.infrastructure.db.memory_store import SessionMemoryStore

    if req.level == "session":
        session_store = SessionMemoryStore(ctx.session)
        expired_count = session_store.cleanup_expired()
        return ok(
            action="cleanup",
            level="session",
            expired_sessions_expired=expired_count,
        )

    if req.level == "working":
        from openeternal.core.memory.multi_level import (
            MemoryLevelManager,
            MemoryLevelPolicy,
        )

        threshold_days = req.days_no_access
        if threshold_days is None:
            threshold_days = MemoryLevelManager().policy.demote_after_days_no_access

        store = ctx.claim_store
        manager = MemoryLevelManager(
            policy=MemoryLevelPolicy(demote_after_days_no_access=threshold_days)
        )
        rows = store.list_stale_for_demotion(
            days_since_access=threshold_days,
            limit=200,
        )

        demoted = 0
        skipped = 0
        for row in rows:
            ctx.session.expire_all()
            current = store.get_by_id(row.id)
            inspection = manager.inspect_claim(current) if current is not None else None
            target_level = (
                inspection.actions["demote"].suggested_next_level
                if inspection and inspection.actions["demote"].eligible
                else None
            )
            if target_level is None:
                skipped += 1
                continue
            result = store.set_memory_level(
                current.id,
                new_level=target_level,
                reason="auto_demote_stale",
                triggered_by="web_cleanup",
            )
            if result.changed:
                demoted += 1
            else:
                skipped += 1

        return ok(
            action="cleanup",
            level="working",
            days_no_access=threshold_days,
            evaluated=len(rows),
            demoted_count=demoted,
            skipped_count=skipped,
        )

    raise HTTPException(
        status_code=400,
        detail="level must be 'session' or 'working'",
    )


class _DreamRequest(BaseModel):
    halflife_days: float = 180.0
    outdated_threshold: float = 0.3
    dry_run: bool = True


@router.post("/dream", dependencies=[Depends(require_admin)])
def memory_dream(req: _DreamRequest, ctx: ServiceCtx) -> dict[str, Any]:
    """Run dream cycle: batch dedup (merge similar claims) + confidence decay."""
    from openeternal.core.memory.dream import run_dream

    result = run_dream(
        ctx.session,
        halflife_days=req.halflife_days,
        outdated_threshold=req.outdated_threshold,
        dry_run=req.dry_run,
    )
    return ok(
        action="dream",
        dry_run=result.dry_run,
        dedup_merged=result.dedup_merged,
        dedup_superseded=result.dedup_superseded,
        decay_applied=result.decay_applied,
        decay_outdated=result.decay_outdated,
    )
