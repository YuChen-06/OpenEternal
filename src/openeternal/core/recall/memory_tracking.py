"""Memory tracking service extracted from PersonCardService.

Handles recall access tracking, auto-promotion, session memory loading,
and memory audit computation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from openeternal.core.memory.multi_level import MemoryLevelManager
from openeternal.core.recall.card_helpers import parse_iso_utc, promotion_decision_basis_payload
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.memory_store import SessionMemoryStore
from openeternal.utils.time import utc_now_iso

if TYPE_CHECKING:
    from openeternal.core.recall.person_card import SessionMemorySelection


class MemoryTrackingService:
    """Encapsulates memory-level tracking, auto-promotion, and session memory logic."""

    def __init__(
        self,
        *,
        claim_store: ClaimStore | None = None,
        session_memory_store: SessionMemoryStore | None = None,
        memory_manager: MemoryLevelManager | None = None,
    ) -> None:
        self._claim_store = claim_store
        self._session_memory_store = session_memory_store
        self._memory_manager = memory_manager or MemoryLevelManager()

    def record_recall_accesses(
        self,
        claims: list[dict[str, Any]],
        claim_rows_by_id: dict[str, Any],
        *,
        track_access: bool,
        allowed_levels: set[str],
        now_iso: str | None = None,
    ) -> list[dict[str, Any]]:
        if not track_access or self._claim_store is None:
            return claims

        accessed_at = utc_now_iso()
        visible_claims: list[dict[str, Any]] = []
        for claim in claims:
            claim_id = claim.get("id")
            if not isinstance(claim_id, str):
                continue

            row = claim_rows_by_id.get(claim_id)
            if row is None:
                continue

            updated = self._claim_store.update_access_stats(claim_id, accessed_at=accessed_at)
            if updated:
                claim["access_count"] = int(claim.get("access_count") or 0) + 1
                claim["last_accessed_at"] = accessed_at
                row.access_count = claim["access_count"]
                row.last_accessed_at = accessed_at

            auto_promotion = self._maybe_auto_promote(row, now_iso=now_iso)
            final_level = str(
                getattr(row, "memory_level", claim.get("memory_level"))
                or claim.get("memory_level")
                or ""
            )
            if final_level not in allowed_levels:
                continue
            claim["memory_level"] = final_level
            if auto_promotion is not None:
                claim["memory_level"] = auto_promotion["to_level"]
                claim["auto_promotion"] = auto_promotion
            visible_claims.append(claim)
        return visible_claims

    def _maybe_auto_promote(self, row: Any, *, now_iso: str | None = None) -> dict[str, Any] | None:
        if self._claim_store is None:
            return None

        current_level = getattr(row, "memory_level", "working") or "working"
        next_level = self._memory_manager.get_next_level(current_level, "promote")
        if next_level is None:
            return None

        created_at = parse_iso_utc(getattr(row, "created_at", ""))
        if created_at is None:
            return None

        now = parse_iso_utc(now_iso) if now_iso else datetime.now(timezone.utc)
        if now is None:
            now = datetime.now(timezone.utc)
        last_accessed_at = parse_iso_utc(getattr(row, "last_accessed_at", ""))
        if last_accessed_at is None:
            last_accessed_at = now
        days_since_created = max((now - created_at).days, 0)

        decision_basis = self._memory_manager.evaluate_promotion_basis(row, days_since_created)
        if decision_basis is None:
            return None

        # Ambiguous guard: if the claim is also demote-eligible, skip
        # auto-promotion to match batch/operator conservative behavior.
        days_since_accessed = max((now - last_accessed_at).days, 0)
        if self._memory_manager.evaluate_demotion_basis(row, days_since_accessed) is not None:
            return None

        result = self._claim_store.set_memory_level(
            row.id,
            new_level=next_level,
            reason="auto_promote_recall",
            triggered_by="recall",
            decision_basis=promotion_decision_basis_payload(decision_basis),
            promoted_from=getattr(row, "promoted_from", None),
        )
        if result.current_level is not None:
            row.memory_level = result.current_level
        if not result.changed:
            return None

        row.memory_level = next_level
        return {
            "from_level": current_level,
            "to_level": next_level,
            "reason": "auto_promote_recall",
            "triggered_by": "recall",
            "decision_basis": promotion_decision_basis_payload(decision_basis),
        }

    def load_session_memories(
        self,
        *,
        include_session: bool,
        session_id: str | None,
        user_id: str | None,
        limit: int,
        now_iso: str | None,
    ) -> SessionMemorySelection:
        from openeternal.core.recall.person_card import SessionMemorySelection

        if not include_session or not session_id or limit < 1 or self._session_memory_store is None:
            return SessionMemorySelection(
                visible_memories=[],
                timeline_memories=[],
                total_count=0,
            )

        rows = self._session_memory_store.list_by_session(
            session_id=session_id,
            include_expired=False,
            now_iso=now_iso,
        )
        if user_id:
            rows = [row for row in rows if row.user_id == user_id]

        rows.sort(key=lambda row: row.created_at or "", reverse=True)
        payload = [
            {
                "id": row.id,
                "session_id": row.session_id,
                "user_id": row.user_id,
                "content": row.content,
                "memory_type": row.memory_type,
                "created_at": row.created_at,
                "expires_at": row.expires_at,
            }
            for row in rows
        ]
        return SessionMemorySelection(
            visible_memories=payload[:limit],
            timeline_memories=payload,
            total_count=len(rows),
        )

    def build_memory_audit(
        self,
        *,
        claims: list[dict[str, Any]],
        claim_rows_by_id: dict[str, Any],
        include_memory_audit: bool,
        now_iso: str | None,
    ) -> dict[str, Any] | None:
        if not include_memory_audit:
            return None

        level_counts = {"session": 0, "working": 0, "long_term": 0}
        promote_eligible_count = 0
        demote_eligible_count = 0
        mixed_eligibility_count = 0
        auto_promoted_claim_count = 0

        for claim in claims:
            claim_id = str(claim.get("id") or "")
            row = claim_rows_by_id.get(claim_id)
            if row is None:
                continue
            inspection = self._memory_manager.inspect_claim(row, now_iso=now_iso)
            audit_payload = {
                "eligible_actions": list(inspection.eligible_actions),
                "actions": {
                    action: action_inspection.to_dict()
                    for action, action_inspection in inspection.actions.items()
                },
            }
            claim["memory_audit"] = audit_payload

            current_level = str(claim.get("memory_level") or "")
            if current_level in level_counts:
                level_counts[current_level] += 1
            if "promote" in inspection.eligible_actions:
                promote_eligible_count += 1
            if "demote" in inspection.eligible_actions:
                demote_eligible_count += 1
            if {"promote", "demote"}.issubset(set(inspection.eligible_actions)):
                mixed_eligibility_count += 1
            if "auto_promotion" in claim:
                auto_promoted_claim_count += 1

        return {
            "scope": "visible_claims_only",
            "visible_claim_count": len(claims),
            "level_counts": level_counts,
            "promote_eligible_count": promote_eligible_count,
            "demote_eligible_count": demote_eligible_count,
            "mixed_eligibility_count": mixed_eligibility_count,
            "auto_promoted_claim_count": auto_promoted_claim_count,
        }
