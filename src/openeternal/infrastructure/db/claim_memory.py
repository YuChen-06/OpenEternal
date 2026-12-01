"""Claim Memory Manager - Memory level transitions, demotion, and promotion logic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import cast

from loguru import logger
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from openeternal.core.memory.model import ClaimState
from openeternal.infrastructure.db.claim_crud import ClaimCRUDStore
from openeternal.infrastructure.db.models import (
    ClaimORM,
    MemoryAccessLogORM,
    MemoryLevelTransitionORM,
)
from openeternal.utils.ids import uuid7_str
from openeternal.utils.json import json_dumps
from openeternal.utils.time import parse_iso_utc as _parse_iso_utc
from openeternal.utils.time import utc_now_iso


@dataclass(frozen=True)
class MemoryLevelChangeResult:
    found: bool
    changed: bool
    previous_level: str | None
    current_level: str | None


@dataclass(frozen=True)
class MemoryLevelTransitionRecord:
    id: str
    claim_id: str
    from_level: str
    to_level: str
    reason: str
    triggered_by: str | None
    created_at: str
    decision_basis_json: str | None = None

    def decision_basis_dict(self) -> dict[str, object] | None:
        from openeternal.infrastructure.db.models import _parse_json_dict_or_none

        return _parse_json_dict_or_none(self.decision_basis_json)


class ClaimMemoryManager:
    """Memory level management: transitions, demotion, and promotion."""

    def __init__(self, session: Session, crud: ClaimCRUDStore) -> None:
        self._session = session
        self._crud = crud

    def set_memory_level(
        self,
        claim_id: str,
        *,
        new_level: str,
        reason: str,
        triggered_by: str | None = None,
        decision_basis: dict[str, object] | None = None,
        promoted_from: str | None = None,
        update_last_accessed_at: bool = False,
    ) -> MemoryLevelChangeResult:
        valid_levels = {"session", "working", "long_term"}
        if new_level not in valid_levels:
            raise ValueError(f"invalid memory_level: {new_level}")

        claim = self._crud.get_by_id(claim_id)
        if claim is None:
            return MemoryLevelChangeResult(
                found=False,
                changed=False,
                previous_level=None,
                current_level=None,
            )

        previous_level = claim.memory_level
        if previous_level == new_level:
            return MemoryLevelChangeResult(
                found=True,
                changed=False,
                previous_level=previous_level,
                current_level=previous_level,
            )

        values: dict[str, str] = {"memory_level": new_level}
        if update_last_accessed_at:
            values["last_accessed_at"] = utc_now_iso()
        if promoted_from is not None:
            values["promoted_from"] = promoted_from

        stmt = (
            update(ClaimORM)
            .where(ClaimORM.id == claim_id)
            .where(ClaimORM.memory_level == previous_level)
            .values(**values)
        )
        result = cast(CursorResult, self._session.execute(stmt))
        if not result.rowcount:
            self._session.expire(claim)
            refreshed = self._crud.get_by_id(claim_id)
            current_level = refreshed.memory_level if refreshed is not None else None
            return MemoryLevelChangeResult(
                found=refreshed is not None,
                changed=False,
                previous_level=previous_level,
                current_level=current_level,
            )

        self._session.add(
            MemoryLevelTransitionORM(
                id=f"memory_level_transition:{uuid7_str()}",
                claim_id=claim_id,
                from_level=previous_level,
                to_level=new_level,
                reason=reason,
                triggered_by=triggered_by,
                decision_basis_json=(
                    json_dumps(decision_basis)
                    if decision_basis is not None
                    else None
                ),
                created_at=utc_now_iso(),
            )
        )
        self._session.flush()
        return MemoryLevelChangeResult(
            found=True,
            changed=True,
            previous_level=previous_level,
            current_level=new_level,
        )

    def list_transitions(
        self,
        *,
        claim_id: str | None = None,
        reason: str | None = None,
        limit: int = 50,
        days: int | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[MemoryLevelTransitionRecord]:
        columns = {
            row[1]
            for row in self._session.execute(text("PRAGMA table_info(memory_level_transitions)"))
        }
        decision_basis_select = (
            "decision_basis_json"
            if "decision_basis_json" in columns
            else "NULL AS decision_basis_json"
        )
        sql = [
            "SELECT id, claim_id, from_level, to_level, reason, triggered_by,",
            f"       {decision_basis_select},",
            "       created_at",
            "FROM memory_level_transitions",
        ]
        filters: list[str] = []
        params: dict[str, object] = {"limit": limit}
        if claim_id:
            filters.append("claim_id = :claim_id")
            params["claim_id"] = claim_id
        if reason:
            filters.append("reason = :reason")
            params["reason"] = reason
        if days is not None:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            filters.append("created_at >= :cutoff")
            params["cutoff"] = cutoff
        if since:
            filters.append("created_at >= :since")
            params["since"] = since
        if until:
            filters.append("created_at <= :until")
            params["until"] = until + "T23:59:59"
        if filters:
            sql.append("WHERE " + " AND ".join(filters))
        sql.append("ORDER BY created_at DESC")
        sql.append("LIMIT :limit")
        try:
            rows = self._session.execute(text("\n".join(sql)), params).mappings().all()
        except Exception:
            # If the table doesn't exist yet (schema migration hasn't run),
            # return empty without noise.
            logger.opt(exception=True).debug(
                "list_transitions query failed (table may not exist)"
            )
            return []

        def _str(val: object) -> str:
            return str(val) if val is not None else ""

        return [
            MemoryLevelTransitionRecord(
                id=_str(row["id"]),
                claim_id=_str(row["claim_id"]),
                from_level=_str(row["from_level"]),
                to_level=_str(row["to_level"]),
                reason=_str(row["reason"]),
                triggered_by=str(row["triggered_by"]) if row["triggered_by"] is not None else None,
                decision_basis_json=(
                    str(row["decision_basis_json"])
                    if row["decision_basis_json"] is not None
                    else None
                ),
                created_at=_str(row["created_at"]),
            )
            for row in rows
        ]

    def list_stale_for_demotion(
        self,
        *,
        memory_level: str = "working",
        days_since_access: int = 30,
        now_iso: str | None = None,
        state: str | None = ClaimState.ACTIVE.value,
        limit: int = 200,
    ) -> list[ClaimORM]:
        now_dt = _parse_iso_utc(now_iso or utc_now_iso())
        if now_dt is None:
            return []
        cutoff_iso = (
            (now_dt - timedelta(days=days_since_access))
            .isoformat()
            .replace(
                "+00:00",
                "Z",
            )
        )
        last_seen = func.coalesce(ClaimORM.last_accessed_at, ClaimORM.created_at)
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.memory_level == memory_level)
            .where(last_seen <= cutoff_iso)
            .order_by(last_seen.asc(), ClaimORM.created_at.asc(), ClaimORM.id.asc())
            .limit(limit)
        )
        if state:
            stmt = stmt.where(ClaimORM.state == state)
        return list(self._session.execute(stmt).scalars().all())

    def list_promotion_candidates(
        self,
        *,
        promote_after_accesses: int,
        promote_after_days: int,
        min_confidence_for_promote: float,
        now_iso: str | None = None,
        state: str | None = ClaimState.ACTIVE.value,
        limit: int = 200,
    ) -> list[ClaimORM]:
        now_dt = _parse_iso_utc(now_iso or utc_now_iso())
        if now_dt is None:
            return []
        cutoff_iso = (
            (now_dt - timedelta(days=promote_after_days))
            .isoformat()
            .replace(
                "+00:00",
                "Z",
            )
        )
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.memory_level.in_(("working",)))
            .where(ClaimORM.confidence >= min_confidence_for_promote)
            .where(
                or_(
                    ClaimORM.access_count >= promote_after_accesses,
                    ClaimORM.created_at <= cutoff_iso,
                )
            )
            .order_by(
                ClaimORM.access_count.desc(),
                ClaimORM.created_at.asc(),
                ClaimORM.id.asc(),
            )
            .limit(limit)
        )
        if state:
            stmt = stmt.where(ClaimORM.state == state)
        return list(self._session.execute(stmt).scalars().all())

    def demote_stale_claims(
        self,
        *,
        days_since_access: int,
        now_iso: str | None = None,
        triggered_by: str | None = None,
        reason: str = "auto_demote_stale",
        limit: int = 200,
    ) -> list[dict[str, str]]:
        stale_claims = self.list_stale_for_demotion(
            memory_level="working",
            days_since_access=days_since_access,
            now_iso=now_iso,
            limit=limit,
        )
        if not stale_claims:
            return []

        evaluated_at = _parse_iso_utc(now_iso or utc_now_iso())

        # Pre-compute per-claim metadata (pure Python, no queries)
        claim_details: list[tuple[ClaimORM, int, str | None]] = []
        for claim in stale_claims:
            last_seen_at = claim.last_accessed_at or claim.created_at
            last_seen_dt = _parse_iso_utc(last_seen_at) if last_seen_at else None
            days_since_accessed = (
                max((evaluated_at - last_seen_dt).days, 0)
                if evaluated_at is not None and last_seen_dt is not None
                else days_since_access
            )
            claim_details.append((claim, days_since_accessed, last_seen_at))

        claim_ids = [claim.id for claim, _, _ in claim_details]

        # Batch UPDATE: single SQL statement replaces per-claim set_memory_level calls
        stmt = (
            update(ClaimORM)
            .where(ClaimORM.id.in_(claim_ids))
            .where(ClaimORM.memory_level == "working")
            .values(memory_level="session")
        )
        result = cast(CursorResult, self._session.execute(stmt))
        updated_count = result.rowcount

        # Batch INSERT transition records for all demoted claims
        now = utc_now_iso()
        transitions = [
            MemoryLevelTransitionORM(
                id=f"memory_level_transition:{uuid7_str()}",
                claim_id=claim.id,
                from_level="working",
                to_level="session",
                reason=reason,
                triggered_by=triggered_by,
                decision_basis_json=json_dumps(
                    {
                        "matched_on": "stale_days",
                        "days_since_accessed": days_since_accessed,
                        "demote_after_days_no_access": days_since_access,
                        "last_seen_at": last_seen_at,
                    },
                ),
                created_at=now,
            )
            for claim, days_since_accessed, last_seen_at in claim_details
        ]
        if transitions:
            self._session.add_all(transitions)
        self._session.flush()

        demoted: list[dict[str, str]] = [
            {
                "claim_id": claim.id,
                "from_level": "working",
                "to_level": "session",
            }
            for claim, _, _ in claim_details[:updated_count]
        ]
        return demoted

    def get_transition_log(
        self,
        *,
        limit: int = 50,
        days: int | None = None,
    ) -> list[dict[str, str | None]]:
        """Return transition log entries, newest first."""
        stmt = select(MemoryLevelTransitionORM).order_by(MemoryLevelTransitionORM.created_at.desc())
        if days is not None:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            stmt = stmt.where(MemoryLevelTransitionORM.created_at >= cutoff)
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).scalars().all()
        return [
            {
                "claim_id": str(r.claim_id),
                "from_level": str(r.from_level),
                "to_level": str(r.to_level),
                "reason": str(r.reason),
                "triggered_by": str(r.triggered_by) if r.triggered_by else None,
                "created_at": str(r.created_at),
            }
            for r in rows
        ]

    def record_access(
        self,
        claim_id: str,
        *,
        access_type: str = "recall",
        track_access: bool = True,
        now_iso: str | None = None,
    ) -> None:
        """Record an access event in the access log."""
        ts = now_iso or utc_now_iso()
        entry = MemoryAccessLogORM(
            id=uuid7_str(),
            claim_id=claim_id,
            access_type=access_type,
            track_access=track_access,
            created_at=ts,
        )
        self._session.add(entry)
        self._session.flush()

    @staticmethod
    def _build_time_range_filters(
        days: int,
        *,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> tuple[list[str], dict[str, object]]:
        """Build WHERE filters and params for time-range queries."""
        filters: list[str] = []
        params: dict[str, object] = {}
        if since:
            filters.append("created_at >= :since")
            params["since"] = since
        elif not until:
            now_dt = _parse_iso_utc(now_iso) or datetime.now(timezone.utc)
            cutoff = (now_dt - timedelta(days=days)).isoformat()
            filters.append("created_at >= :cutoff")
            params["cutoff"] = cutoff
        if until:
            filters.append("created_at <= :until")
            params["until"] = until + "T23:59:59"
        return filters, params
