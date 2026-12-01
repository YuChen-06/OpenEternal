"""Database API routes — backup, restore, and audit operations."""

from __future__ import annotations

import json
import os
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.diagnostics import (
    backup_database,
    collect_db_status,
    doctor_database,
    restore_database,
)
from openeternal.utils.audit import OperationContext, write_operation_log
from web.server.deps import ReadOnlyCtx, ServiceCtx, _is_dev_mode, ok
from web.server.rate_limit import limiter

router = APIRouter(prefix="/api/db", tags=["db"])

# In-memory history for doctor runs (last 20 runs)
_doctor_history: deque[dict[str, Any]] = deque(maxlen=20)

# Module-level flag so the admin-token warning is logged at most once.
_admin_token_warned: bool = False


def _get_admin_token() -> str | None:
    """Return admin token from env, or None if not configured."""
    global _admin_token_warned
    token = os.getenv("OPENETERNAL_ADMIN_TOKEN", "").strip() or None
    if token is None and _is_dev_mode() and not _admin_token_warned:
        _admin_token_warned = True
        logger.warning(
            "OPENETERNAL_ADMIN_TOKEN not set — admin endpoints are unprotected in dev mode. "
            "Set the env var for production use."
        )
    return token


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """FastAPI dependency: require X-Admin-Token header for destructive ops.

    Skips validation in development mode when no admin token is configured.
    """
    expected = _get_admin_token()

    # Dev mode: skip if no token configured (same pattern as require_auth)
    if expected is None and _is_dev_mode():
        return

    if expected is None:
        raise HTTPException(
            status_code=403,
            detail="Admin token not configured on server",
        )
    if x_admin_token is None:
        raise HTTPException(status_code=403, detail="Missing X-Admin-Token header")
    if not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=403, detail="Invalid admin token")


# -- Request / Response models --


class BackupResponse(BaseModel):
    success: bool = True
    backup_path: str
    backup_size: int


class RestoreRequest(BaseModel):
    backup_path: str = Field(..., description="Path to the backup .db file")
    confirm: Literal["RESTORE"] = Field(
        ...,
        description="Explicit confirmation required for destructive restore",
    )


class RestoreResponse(BaseModel):
    success: bool = True
    message: str
    safety_backup_path: str | None = None


# -- Endpoints --


@router.get("/status")
def db_status(ctx: ReadOnlyCtx) -> dict:
    """Return database status: paths, schema version, table counts, integrity."""
    return collect_db_status(db_path=ctx._db_path)


@router.post("/backup", response_model=BackupResponse, dependencies=[Depends(require_admin)])
@limiter.limit("10/minute")
async def create_backup(request: Request) -> BackupResponse:
    """Create a database backup in .openeternal/exports/backups/."""
    try:
        result = backup_database()
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("Database backup failed")
        raise HTTPException(status_code=500, detail="Backup failed") from e

    return BackupResponse(
        success=True,
        backup_path=result["backup_path"],
        backup_size=result["bytes"],
    )


@router.post("/restore", response_model=RestoreResponse, dependencies=[Depends(require_admin)])
@limiter.limit("5/minute")
async def create_restore(request: Request, req: RestoreRequest) -> RestoreResponse:
    """Restore the database from a backup file."""
    started_at = time.monotonic()
    backup = Path(req.backup_path).resolve()
    from openeternal.infrastructure.paths import get_data_dir

    backups_dir = (get_data_dir() / "exports" / "backups").resolve()
    if not backup.is_relative_to(backups_dir):
        raise HTTPException(
            status_code=403,
            detail="Backup path must be within the backup directory",
        )
    if not backup.exists():
        raise HTTPException(status_code=404, detail=f"Backup not found: {req.backup_path}")

    # Validate SQLite file header before restore
    try:
        with open(backup, "rb") as f:
            header = f.read(16)
            if not header.startswith(b"SQLite format 3"):
                raise HTTPException(status_code=400, detail="Invalid backup file format")
    except HTTPException:
        raise
    except OSError as e:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot read backup file: {e}",
        ) from e

    try:
        result = restore_database(source_backup=backup)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("Database restore failed")
        raise HTTPException(status_code=500, detail="Restore failed") from e

    from openeternal.infrastructure.db.connection import open_session

    audit_session = open_session()
    try:
        write_operation_log(
            audit_session,
            OperationContext(
                command_group="db",
                command_name="restore",
                source="web",
                params={"backup_path": str(backup)},
            ),
            int((time.monotonic() - started_at) * 1000),
        )
    finally:
        audit_session.close()

    return RestoreResponse(
        success=True,
        message=(
            f"Restored {result['bytes']} bytes from {result['backup_path']} "
            f"to {result['restored_db']}"
        ),
        safety_backup_path=result["safety_backup_path"],
    )


# ---------------------------------------------------------------------------
# GET /api/db/doctor
# ---------------------------------------------------------------------------


def _run_consistency_check(session: Session) -> tuple[list[dict], list[dict], set[str]]:
    """Check for orphan claims and broken evidence refs. Returns (orphans, broken, active_ids)."""
    from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM

    ev_active_ids: set[str] = {
        row[0]
        for row in session.query(EvidenceORM.id).filter(EvidenceORM.is_deleted == 0).all()
    }
    claims = session.query(ClaimORM).all()

    orphan_claims: list[dict] = []
    broken_refs: list[dict] = []

    for claim in claims:
        ev_ids = claim.evidence_ids_list()
        if not ev_ids:
            orphan_claims.append({"claim_id": claim.id, "entity_key": claim.entity_key})
            continue
        missing = [eid for eid in ev_ids if eid not in ev_active_ids]
        if missing:
            broken_refs.append({
                "claim_id": claim.id,
                "entity_key": claim.entity_key,
                "missing_evidence_ids": missing,
            })

    return orphan_claims, broken_refs, ev_active_ids


def _compute_person_coverage(session: Session, ev_active_ids: set[str]) -> dict[str, Any]:
    """Count evidence with person metadata and compute coverage percentage."""

    from openeternal.infrastructure.db.models import EvidenceORM

    person_evidence_count = 0
    for ev in session.query(EvidenceORM).filter(EvidenceORM.is_deleted == 0).all():
        try:
            meta = json.loads(ev.metadata_json) if ev.metadata_json else {}
        except (ValueError, TypeError):
            meta = {}
        if meta.get("people"):
            person_evidence_count += 1

    return {
        "evidence_with_person": person_evidence_count,
        "total_active_evidence": len(ev_active_ids),
        "coverage_pct": (
            round(person_evidence_count / len(ev_active_ids) * 100, 2)
            if ev_active_ids else 0.0
        ),
    }


@router.get("/doctor", dependencies=[Depends(require_admin)])
def db_doctor(ctx: ReadOnlyCtx) -> dict:
    """Run comprehensive DB audit: consistency, orphans, broken refs, person coverage."""
    from openeternal.utils.time import utc_now_iso

    base = doctor_database(db_path=ctx._db_path)
    orphan_claims, broken_refs, ev_active_ids = _run_consistency_check(ctx.session)
    person_coverage = _compute_person_coverage(ctx.session, ev_active_ids)

    result = ok(
        ok=base.get("ok", False),
        db_path=base.get("resolved_db_path"),
        schema_version=base.get("schema_version"),
        tables=base.get("tables", {}),
        counts=base.get("counts", {}),
        evidence_audits=base.get("evidence_audits", {}),
        claim_relations_audit=base.get("claim_relations_audit", {}),
        identity_audit=base.get("identity_audit", {}),
        pragmas=base.get("pragmas", {}),
        warnings=base.get("warnings", []),
        consistency={
            "orphan_claims_count": len(orphan_claims),
            "orphan_claims_sample": orphan_claims[:20],
            "broken_refs_count": len(broken_refs),
            "broken_refs_sample": broken_refs[:20],
        },
        person_coverage=person_coverage,
    )

    # Store in history
    _doctor_history.append({
        "timestamp": utc_now_iso(),
        "ok": result["ok"],
        "warning_count": len(result["warnings"]),
        "orphan_claims_count": result["consistency"]["orphan_claims_count"],
        "broken_refs_count": result["consistency"]["broken_refs_count"],
    })

    return result


@router.get("/doctor/history", dependencies=[Depends(require_admin)])
def doctor_history() -> dict[str, Any]:
    """Return recent doctor run results.

    Returns timestamps, ok status, and warning counts from the last 20 runs.
    """
    return ok(
        history=list(_doctor_history),
        total_runs=len(_doctor_history),
    )


# ---------------------------------------------------------------------------
# GET /api/db/dashboard
# ---------------------------------------------------------------------------


def _collect_quality_metrics(session: Session) -> dict[str, Any]:
    """Extraction quality: counts, avg confidence, type & confidence distributions."""
    from sqlalchemy import func, select

    from openeternal.infrastructure.db.models import ClaimORM

    total_claims = session.scalar(select(func.count(ClaimORM.id))) or 0
    avg_confidence = session.scalar(select(func.avg(ClaimORM.confidence))) or 0.0

    claim_type_rows = session.execute(
        select(ClaimORM.claim_type, func.count(ClaimORM.id)).group_by(ClaimORM.claim_type)
    ).all()

    high = session.scalar(select(func.count(ClaimORM.id)).where(ClaimORM.confidence >= 0.8)) or 0
    medium = session.scalar(
        select(func.count(ClaimORM.id)).where(ClaimORM.confidence >= 0.5, ClaimORM.confidence < 0.8)
    ) or 0
    low = session.scalar(select(func.count(ClaimORM.id)).where(ClaimORM.confidence < 0.5)) or 0

    return {
        "total_claims": total_claims,
        "avg_confidence": round(float(avg_confidence), 3),
        "claim_type_distribution": {row[0]: row[1] for row in claim_type_rows},
        "confidence_distribution": {"high": high, "medium": medium, "low": low},
    }


def _collect_activity_metrics(session: Session) -> dict[str, Any]:
    """Recent activity: last extraction, last evidence, last dream, errors in 24h."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func, select

    from openeternal.infrastructure.db.models import (
        ClaimORM,
        EvidenceORM,
        OperationLogORM,
    )
    from openeternal.utils.time import utc_now_iso

    now = utc_now_iso()
    try:
        now_dt = datetime.fromisoformat(now)
    except (ValueError, TypeError):
        now_dt = datetime.now(timezone.utc)

    return {
        "last_extraction": session.scalar(select(func.max(ClaimORM.created_at))),
        "last_evidence": session.scalar(select(func.max(EvidenceORM.ingested_at))),
        "last_dream": session.scalar(
            select(func.max(OperationLogORM.created_at)).where(
                OperationLogORM.command_group.like("%dream%")
            )
        ),
        "recent_errors_24h": session.scalar(
            select(func.count(OperationLogORM.id)).where(
                OperationLogORM.status == "error",
                OperationLogORM.created_at >= (now_dt - timedelta(hours=24)).isoformat(),
            )
        ) or 0,
        "total_evidence": session.scalar(select(func.count(EvidenceORM.id))) or 0,
    }


@router.get("/dashboard", dependencies=[Depends(require_admin)])
def db_dashboard(ctx: ReadOnlyCtx) -> dict:
    """Mini-dashboard: extraction quality metrics, recent activity, quick stats."""
    return ok(
        quality=_collect_quality_metrics(ctx.session),
        activity=_collect_activity_metrics(ctx.session),
    )


# ---------------------------------------------------------------------------
# POST /api/db/cleanup — Remove demo/test data
# ---------------------------------------------------------------------------


class CleanupRequest(BaseModel):
    dry_run: bool = Field(default=False, help="Preview what would be deleted without actually deleting")


@router.post("/cleanup", dependencies=[Depends(require_admin)])
@limiter.limit("5/minute")
async def db_cleanup(request: Request, ctx: ServiceCtx, req: CleanupRequest | None = None) -> dict[str, Any]:
    """Remove demo/test evidence, claims, and relations from the database.

    Targets evidence with source matching demo:* or test:* patterns,
    and claims/relations with IDs matching demo-* or test-* patterns.
    """
    from openeternal.infrastructure.db.evidence_store import EvidenceStore
    from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM, EvidenceORM

    dry_run = req.dry_run if req else False
    evidence_store = EvidenceStore(ctx.session)

    # --- Evidence cleanup ---
    ev_demo = (
        ctx.session.query(EvidenceORM)
        .filter(
            EvidenceORM.source.like("demo:%") | EvidenceORM.source.like("test:%")
        )
        .all()
    )
    ev_ids = [ev.id for ev in ev_demo]
    ev_deleted = 0
    if ev_ids and not dry_run:
        ev_deleted = evidence_store.batch_set_deleted(evidence_ids=ev_ids, deleted=True)
    elif dry_run:
        ev_deleted = len(ev_ids)

    # --- Claims cleanup ---
    claim_demo = (
        ctx.session.query(ClaimORM)
        .filter(
            ClaimORM.id.like("demo-%") | ClaimORM.id.like("test-%")
        )
        .all()
    )
    claim_deleted = 0
    if claim_demo and not dry_run:
        for claim in claim_demo:
            ctx.session.delete(claim)
        ctx.session.flush()
        claim_deleted = len(claim_demo)
    elif dry_run:
        claim_deleted = len(claim_demo)

    # --- Relations cleanup ---
    rel_demo = (
        ctx.session.query(ClaimRelationORM)
        .filter(
            ClaimRelationORM.id.like("demo-%") | ClaimRelationORM.id.like("test-%")
        )
        .all()
    )
    rel_deleted = 0
    if rel_demo and not dry_run:
        for rel in rel_demo:
            ctx.session.delete(rel)
        ctx.session.flush()
        rel_deleted = len(rel_demo)
    elif dry_run:
        rel_deleted = len(rel_demo)

    return ok(
        dry_run=dry_run,
        evidence_deleted=ev_deleted,
        claims_deleted=claim_deleted,
        relations_deleted=rel_deleted,
        total_deleted=ev_deleted + claim_deleted + rel_deleted,
    )
