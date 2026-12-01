"""Claim Auditor - Orphan detection, flagged claim cleanup, and audit operations."""

from __future__ import annotations

import json
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from openeternal.core.memory.model import ClaimState
from openeternal.infrastructure.db.claim_crud import ClaimCRUDStore
from openeternal.infrastructure.db.models import (
    ClaimORM,
    PersonORM,
)
from openeternal.utils.time import utc_now_iso


def _classify_flag_reason(metadata: dict[str, Any]) -> str:
    """Classify a flagged claim's metadata into a standard reason category."""
    if not metadata:
        return "unknown"
    if metadata.get("flag_reason") == "contradictory_claims_need_review":
        return "conflict"
    sg = metadata.get("safety_gate", {})
    reasons = sg.get("reasons", [])
    for r in reasons:
        r_lower = r.lower()
        if "pii" in r_lower:
            return "pii"
        if "injection" in r_lower or "false memory" in r_lower:
            return "injection"
        if "speculative" in r_lower:
            return "speculative_identity"
        if "placeholder" in r_lower:
            return "generic_placeholder"
    return "unknown"


class ClaimAuditor:
    """Orphan detection, flagged claim cleanup, and audit operations."""

    def __init__(self, session: Session, crud: ClaimCRUDStore) -> None:
        self._session = session
        self._crud = crud

    def find_orphan_claims(self, *, limit: int = 100) -> list[dict[str, str]]:
        """Find claims whose person:* entity_key has no matching person row.

        Only checks person: namespace. user. and topic: have no FK target.
        Returns list of {claim_id, entity_key, claim_type, content_preview}.
        """
        subq = select(PersonORM.id).scalar_subquery()
        stmt = (
            select(ClaimORM.id, ClaimORM.entity_key, ClaimORM.claim_type, ClaimORM.content)
            .where(ClaimORM.entity_key.like("person:%"))
            .where(ClaimORM.entity_key.notin_(subq))
            .where(ClaimORM.state == "active")
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [
            {
                "claim_id": str(row[0]),
                "entity_key": str(row[1]),
                "claim_type": str(row[2]),
                "content_preview": str(row[3])[:120] if row[3] else "",
            }
            for row in rows
        ]

    def fix_orphan_persons(self, *, dry_run: bool = False) -> list[dict[str, str]]:
        """Create person rows for orphan person:* claims.

        Returns list of {entity_key, display_name, created}.
        """
        orphans = self.find_orphan_claims(limit=1000)
        seen_keys: set[str] = set()
        results: list[dict[str, str]] = []
        for o in orphans:
            key = o["entity_key"]
            if key in seen_keys:
                continue
            seen_keys.add(key)
            # Derive display_name from entity_key: "person:alice" -> "alice"
            display_name = key.split(":", 1)[1] if ":" in key else key
            if not dry_run:
                self._session.add(
                    PersonORM(
                        id=key,
                        display_name=display_name,
                        created_at=utc_now_iso(),
                    )
                )
            results.append(
                {
                    "entity_key": key,
                    "display_name": display_name,
                    "created": str(not dry_run),
                }
            )
        if not dry_run and results:
            self._session.flush()
        return results

    def cleanup_flagged_claims(
        self,
        *,
        min_confidence: float = 0.2,
        dry_run: bool = False,
        limit: int = 1000,
    ) -> dict[str, Any]:
        """Batch-supersede low-confidence flagged claims.

        Claims with state=flagged AND confidence < min_confidence are marked
        superseded. Returns summary with counts and affected claim IDs.
        """
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.state == ClaimState.FLAGGED.value)
            .where(ClaimORM.confidence < min_confidence)
            .order_by(ClaimORM.confidence.asc())
            .limit(limit)
        )
        targets = list(self._session.execute(stmt).scalars().all())

        superseded: list[str] = []
        for claim in targets:
            if not dry_run:
                self._crud.update_state(claim.id, ClaimState.SUPERSEDED.value)
            superseded.append(claim.id)

        logger.info(
            "cleanup_flagged_claims: min_confidence={} dry_run={} superseded={}",
            min_confidence,
            dry_run,
            len(superseded),
        )
        return {
            "total_flagged_low_conf": len(targets),
            "superseded": len(superseded),
            "dry_run": dry_run,
            "min_confidence": min_confidence,
            "claim_ids": superseded,
        }

    def flagged_summary(self) -> dict[str, Any]:
        """Return summary statistics for flagged claims.

        Uses a single query to fetch claim_type, confidence, and metadata_json
        for all flagged claims, then computes all derived stats in Python.
        """
        rows = self._session.execute(
            select(ClaimORM.claim_type, ClaimORM.confidence, ClaimORM.metadata_json).where(
                ClaimORM.state == ClaimState.FLAGGED.value
            )
        ).all()

        total = len(rows)
        by_claim_type: dict[str, int] = {}
        low = mid = high = 0
        by_reason: dict[str, int] = {}

        for claim_type, confidence, meta_raw in rows:
            # by_claim_type
            ct_key = str(claim_type or "unknown")
            by_claim_type[ct_key] = by_claim_type.get(ct_key, 0) + 1

            # confidence distribution
            conf = float(confidence or 0)
            if conf < 0.2:
                low += 1
            elif conf < 0.5:
                mid += 1
            else:
                high += 1

            # by_reason from metadata_json
            try:
                meta = json.loads(meta_raw) if isinstance(meta_raw, str) else (meta_raw or {})
            except (json.JSONDecodeError, TypeError):
                meta = {}
            reason = _classify_flag_reason(meta)
            by_reason[reason] = by_reason.get(reason, 0) + 1

        return {
            "total_flagged": total,
            "by_claim_type": by_claim_type,
            "confidence_distribution": {"low": low, "mid": mid, "high": high},
            "by_reason": by_reason,
        }

    def dismiss_by_reason(
        self,
        reason_category: str,
        *,
        new_state: str = ClaimState.ACTIVE.value,
        dry_run: bool = False,
        limit: int = 1000,
    ) -> dict[str, Any]:
        """Batch-dismiss flagged claims matching a reason category.

        Args:
            reason_category: One of 'pii', 'speculative_identity', 'conflict',
                'injection', 'generic_placeholder', 'unknown'.
            new_state: Target state (default 'active').
            dry_run: If True, report without modifying.
            limit: Max claims to process.

        Returns:
            Summary with matched and updated counts.
        """
        stmt = select(ClaimORM).where(ClaimORM.state == ClaimState.FLAGGED.value).limit(limit)
        all_flagged = list(self._session.execute(stmt).scalars().all())

        matched: list[str] = []
        for claim in all_flagged:
            try:
                meta = (
                    json.loads(claim.metadata_json)
                    if isinstance(claim.metadata_json, str)
                    else (claim.metadata_json or {})
                )
            except (json.JSONDecodeError, TypeError):
                meta = {}
            if _classify_flag_reason(meta) == reason_category:
                matched.append(claim.id)

        updated = 0
        for claim_id in matched:
            if not dry_run:
                self._crud.update_state(claim_id, new_state)
            updated += 1

        logger.info(
            "dismiss_by_reason: reason={} new_state={} dry_run={} matched={} updated={}",
            reason_category,
            new_state,
            dry_run,
            len(matched),
            updated,
        )
        return {
            "reason_category": reason_category,
            "new_state": new_state,
            "matched": len(matched),
            "updated": updated,
            "dry_run": dry_run,
            "claim_ids": matched,
        }
