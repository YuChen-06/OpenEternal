"""Claim Store - Facade delegating to focused sub-stores.

Batch commit strategy: this store never calls session.commit() directly.
All writes are flushed (flush()) and the single commit is handled by
SessionScope.__exit__ in connection.py.

Sub-stores:
    ClaimCRUDStore   - Core CRUD (insert, get, update, delete, merge)
    ClaimMemoryManager - Memory level transitions, demotion, promotion
    ClaimAuditor     - Orphan detection, flagged claim cleanup
    ClaimSearchService - Search, statistics, entity key operations
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from openeternal.core.memory.model import Claim

# Backward-compatible re-exports.
from openeternal.infrastructure.db.claim_audit import (
    ClaimAuditor,
    _classify_flag_reason,  # noqa: F401
)
from openeternal.infrastructure.db.claim_crud import (
    ClaimCRUDStore,
)
from openeternal.infrastructure.db.claim_crud import (
    _chunked as _chunked,
)
from openeternal.infrastructure.db.claim_crud import (
    _content_tokens as _content_tokens,
)
from openeternal.infrastructure.db.claim_crud import (
    _jaccard_similarity as _jaccard_similarity,
)
from openeternal.infrastructure.db.claim_crud import (
    _normalize_claim_content as _normalize_claim_content,
)
from openeternal.infrastructure.db.claim_crud import (
    _normalize_content as _normalize_content,
)
from openeternal.infrastructure.db.claim_crud import (
    _orm_from_claim as _orm_from_claim,
)
from openeternal.infrastructure.db.claim_crud import (
    _validate_entity_key as _validate_entity_key,
)
from openeternal.infrastructure.db.claim_memory import (
    ClaimMemoryManager,
)
from openeternal.infrastructure.db.claim_memory import (
    MemoryLevelChangeResult as _MemoryLevelChangeResult,
)
from openeternal.infrastructure.db.claim_memory import (
    MemoryLevelTransitionRecord as _MemoryLevelTransitionRecord,
)
from openeternal.infrastructure.db.claim_search import ClaimSearchService
from openeternal.infrastructure.db.models import (
    ClaimORM,
    ConflictAuditORM,
)

PERSON_RECALL_EVIDENCE_BATCH_SIZE = 200


class ClaimStore:
    """Claim 数据存储 — Facade delegating to focused sub-stores.

    Maintains full backward compatibility: all 47 original methods are
    delegated to ClaimCRUDStore, ClaimMemoryManager, ClaimAuditor, or
    ClaimSearchService.
    """

    # Inner dataclasses preserved as class attributes for backward compat.
    # Code like ``ClaimStore.MemoryLevelChangeResult`` or
    # ``self.MemoryLevelChangeResult`` in subclasses still works.
    MemoryLevelChangeResult = _MemoryLevelChangeResult
    MemoryLevelTransitionRecord = _MemoryLevelTransitionRecord

    def __init__(self, session: Session) -> None:
        self._session = session
        self._crud = ClaimCRUDStore(session)
        self._memory = ClaimMemoryManager(session, self._crud)
        self._audit = ClaimAuditor(session, self._crud)
        self._search = ClaimSearchService(session, self._crud)

    # ── Static / module-level helpers (delegated) ──────────────────────

    @staticmethod
    def _apply_claim_filters(
        stmt: Any,
        *,
        entity_key: str | None = None,
        entity_key_prefix: str | None = None,
        entity_key_prefixes: list[str] | None = None,
        claim_type: str | None = None,
        memory_level: str | None = None,
        state: str | None = None,
    ) -> Any:
        """Apply shared entity_key/claim_type/memory_level/state filters."""
        return ClaimSearchService._apply_claim_filters(
            stmt,
            entity_key=entity_key,
            entity_key_prefix=entity_key_prefix,
            entity_key_prefixes=entity_key_prefixes,
            claim_type=claim_type,
            memory_level=memory_level,
            state=state,
        )

    @staticmethod
    def _build_time_range_filters(
        days: int,
        *,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> tuple[list[str], dict[str, object]]:
        """Build WHERE filters and params for time-range queries."""
        return ClaimMemoryManager._build_time_range_filters(
            days, now_iso=now_iso, since=since, until=until,
        )

    # ── CRUD methods (delegate to _crud) ───────────────────────────────

    def insert(self, claim: Claim) -> None:
        """插入新 Claim"""
        return self._crud.insert(claim)

    def insert_many(self, claims: Iterable[Claim]) -> int:
        """批量插入 Claim"""
        return self._crud.insert_many(claims)

    def insert_conflict_audit(self, audit: ConflictAuditORM) -> None:
        return self._crud.insert_conflict_audit(audit)

    def get_by_id(self, claim_id: str) -> ClaimORM | None:
        """根据 ID 获取 Claim"""
        return self._crud.get_by_id(claim_id)

    def get_by_ids(self, claim_ids: list[str]) -> list[ClaimORM]:
        """Batch fetch claim records by IDs (single query)."""
        return self._crud.get_by_ids(claim_ids)

    def get_active_by_entity_key(self, entity_key: str) -> list[ClaimORM]:
        """获取指定 entity_key 的所有活跃 Claim"""
        return self._crud.get_active_by_entity_key(entity_key)

    def find_exact_active_duplicate(self, claim: Claim) -> ClaimORM | None:
        """查找与新 Claim 完全重复的活跃 Claim。"""
        return self._crud.find_exact_active_duplicate(claim)

    def find_fuzzy_duplicate(self, claim: Claim, *, threshold: float = 0.8) -> ClaimORM | None:
        """Find an active claim with same entity_key and similar content."""
        return self._crud.find_fuzzy_duplicate(claim, threshold=threshold)

    def merge_evidence_ids(self, claim_id: str, evidence_ids: Iterable[str]) -> ClaimORM:
        """将新的 evidence ids 合并到已有 Claim，保持去重和稳定顺序。"""
        return self._crud.merge_evidence_ids(claim_id, evidence_ids)

    def merge_reinforce(self, existing: ClaimORM, new_claim: Claim) -> None:
        """Merge evidence_ids from a new Claim into an existing ClaimORM."""
        return self._crud.merge_reinforce(existing, new_claim)

    def list_claimed_evidence_ids(
        self,
        *,
        state: str | None = "active",
    ) -> set[str]:
        """列出已被 Claim 引用过的 Evidence IDs。"""
        return self._crud.list_claimed_evidence_ids(state=state)

    def list_recent(
        self,
        *,
        limit: int = 50,
        state: str | None = None,
        memory_level: str | None = None,
    ) -> list[ClaimORM]:
        """列出最近的 Claim"""
        return self._crud.list_recent(limit=limit, state=state, memory_level=memory_level)

    def update_state(self, claim_id: str, new_state: str, superseded_by: str | None = None) -> None:
        """更新 Claim 状态"""
        return self._crud.update_state(claim_id, new_state, superseded_by=superseded_by)

    def update_access_stats(self, claim_id: str, *, accessed_at: str | None = None) -> bool:
        return self._crud.update_access_stats(claim_id, accessed_at=accessed_at)

    def update_feedback(self, claim_id: str, signal: str) -> dict[str, Any] | None:
        """Store user feedback signal in claim metadata_json."""
        return self._crud.update_feedback(claim_id, signal)

    def batch_update_state(self, claim_ids: list[str], new_state: str) -> int:
        """批量更新 Claim 状态。返回实际更新的行数。"""
        return self._crud.batch_update_state(claim_ids, new_state)

    def batch_delete(self, claim_ids: list[str]) -> int:
        """批量 soft-delete Claim (state -> incorrect)。返回实际更新的行数。"""
        return self._crud.batch_delete(claim_ids)

    def latest_claim_time(self) -> str | None:
        """Return created_at of the most recent claim, or None if no claims."""
        return self._crud.latest_claim_time()

    def iter_all(self, page_size: int = 1000) -> Iterable[ClaimORM]:
        """Iterate all claims in pages to avoid OOM on large tables."""
        return self._crud.iter_all(page_size)

    # ── Memory methods (delegate to _memory) ───────────────────────────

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
    ) -> _MemoryLevelChangeResult:
        return self._memory.set_memory_level(
            claim_id,
            new_level=new_level,
            reason=reason,
            triggered_by=triggered_by,
            decision_basis=decision_basis,
            promoted_from=promoted_from,
            update_last_accessed_at=update_last_accessed_at,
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
    ) -> list[_MemoryLevelTransitionRecord]:
        return self._memory.list_transitions(
            claim_id=claim_id, reason=reason, limit=limit,
            days=days, since=since, until=until,
        )

    def list_stale_for_demotion(
        self,
        *,
        memory_level: str = "working",
        days_since_access: int = 30,
        now_iso: str | None = None,
        state: str | None = "active",
        limit: int = 200,
    ) -> list[ClaimORM]:
        return self._memory.list_stale_for_demotion(
            memory_level=memory_level, days_since_access=days_since_access,
            now_iso=now_iso, state=state, limit=limit,
        )

    def list_promotion_candidates(
        self,
        *,
        promote_after_accesses: int,
        promote_after_days: int,
        min_confidence_for_promote: float,
        now_iso: str | None = None,
        state: str | None = "active",
        limit: int = 200,
    ) -> list[ClaimORM]:
        return self._memory.list_promotion_candidates(
            promote_after_accesses=promote_after_accesses,
            promote_after_days=promote_after_days,
            min_confidence_for_promote=min_confidence_for_promote,
            now_iso=now_iso, state=state, limit=limit,
        )

    def demote_stale_claims(
        self,
        *,
        days_since_access: int,
        now_iso: str | None = None,
        triggered_by: str | None = None,
        reason: str = "auto_demote_stale",
        limit: int = 200,
    ) -> list[dict[str, str]]:
        return self._memory.demote_stale_claims(
            days_since_access=days_since_access, now_iso=now_iso,
            triggered_by=triggered_by, reason=reason, limit=limit,
        )

    def get_transition_log(
        self,
        *,
        limit: int = 50,
        days: int | None = None,
    ) -> list[dict[str, str | None]]:
        """Return transition log entries, newest first."""
        return self._memory.get_transition_log(limit=limit, days=days)

    def record_access(
        self,
        claim_id: str,
        *,
        access_type: str = "recall",
        track_access: bool = True,
        now_iso: str | None = None,
    ) -> None:
        """Record an access event in the access log."""
        return self._memory.record_access(
            claim_id, access_type=access_type,
            track_access=track_access, now_iso=now_iso,
        )

    # ── Audit methods (delegate to _audit) ─────────────────────────────

    def find_orphan_claims(self, *, limit: int = 100) -> list[dict[str, str]]:
        """Find claims whose person:* entity_key has no matching person row."""
        return self._audit.find_orphan_claims(limit=limit)

    def fix_orphan_persons(self, *, dry_run: bool = False) -> list[dict[str, str]]:
        """Create person rows for orphan person:* claims."""
        return self._audit.fix_orphan_persons(dry_run=dry_run)

    def cleanup_flagged_claims(
        self,
        *,
        min_confidence: float = 0.2,
        dry_run: bool = False,
        limit: int = 1000,
    ) -> dict[str, Any]:
        """Batch-supersede low-confidence flagged claims."""
        return self._audit.cleanup_flagged_claims(
            min_confidence=min_confidence, dry_run=dry_run, limit=limit,
        )

    def flagged_summary(self) -> dict[str, Any]:
        """Return summary statistics for flagged claims."""
        return self._audit.flagged_summary()

    def dismiss_by_reason(
        self,
        reason_category: str,
        *,
        new_state: str = "active",
        dry_run: bool = False,
        limit: int = 1000,
    ) -> dict[str, Any]:
        """Batch-dismiss flagged claims matching a reason category."""
        return self._audit.dismiss_by_reason(
            reason_category, new_state=new_state, dry_run=dry_run, limit=limit,
        )

    # ── Search / stats methods (delegate to _search) ───────────────────

    def search(
        self,
        *,
        entity_key: str | None = None,
        entity_key_prefix: str | None = None,
        entity_key_prefixes: list[str] | None = None,
        claim_type: str | None = None,
        memory_level: str | None = None,
        state: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[ClaimORM]:
        return self._search.search(
            entity_key=entity_key, entity_key_prefix=entity_key_prefix,
            entity_key_prefixes=entity_key_prefixes, claim_type=claim_type,
            memory_level=memory_level, state=state, since=since,
            until=until, limit=limit, offset=offset,
        )

    def count_claims(
        self,
        *,
        entity_key: str | None = None,
        entity_key_prefix: str | None = None,
        claim_type: str | None = None,
        memory_level: str | None = None,
        state: str | None = None,
    ) -> int:
        """Count claims matching the given filters."""
        return self._search.count_claims(
            entity_key=entity_key, entity_key_prefix=entity_key_prefix,
            claim_type=claim_type, memory_level=memory_level, state=state,
        )

    def search_claims(
        self,
        query: str,
        *,
        entity_key: str | None = None,
        claim_type: str | None = None,
        state: str | None = None,
        limit: int = 20,
    ) -> list[ClaimORM]:
        """Search claims by content keyword (FTS5 MATCH with ILIKE fallback)."""
        return self._search.search_claims(
            query, entity_key=entity_key, claim_type=claim_type,
            state=state, limit=limit,
        )

    def list_entity_keys(
        self,
        *,
        prefix: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List distinct entity_keys with claim counts, optionally filtered by prefix."""
        return self._search.list_entity_keys(prefix=prefix, limit=limit)

    def list_for_person_recall(
        self,
        *,
        person_key: str,
        evidence_ids: set[str],
    ) -> list[ClaimORM]:
        return self._search.list_for_person_recall(
            person_key=person_key, evidence_ids=evidence_ids,
        )

    def get_active_relation_by_scope_key(self, scope_key: str) -> list[ClaimORM]:
        """获取指定 relation scope 下的所有活跃 relation claims。"""
        return self._search.get_active_relation_by_scope_key(scope_key)

    def find_similar_claims(
        self,
        *,
        entity_key: str,
        threshold: float = 0.8,
    ) -> list[list[ClaimORM]]:
        """Find groups of similar claims under the same entity_key."""
        return self._search.find_similar_claims(
            entity_key=entity_key, threshold=threshold,
        )

    def merge_duplicate_claims(
        self,
        group: list[ClaimORM],
        *,
        dry_run: bool = True,
    ) -> dict:
        """Merge a group of similar claims into one."""
        return self._search.merge_duplicate_claims(group, dry_run=dry_run)

    def stats_by_level(self) -> dict[str, int]:
        """Return claim count grouped by memory_level."""
        return self._search.stats_by_level()

    def stats_by_state(self) -> dict[str, int]:
        """Return claim count grouped by state."""
        return self._search.stats_by_state()

    def transition_log_stats(
        self,
        days: int = 7,
        *,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> dict[str, int]:
        """Return transition log stats for the last N days, grouped by from_level->to_level."""
        return self._search.transition_log_stats(
            days, now_iso=now_iso, since=since, until=until,
        )

    def access_log_stats(
        self,
        days: int = 7,
        limit: int = 10,
        *,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[dict[str, object]]:
        """Return top accessed claims from the access log for the last N days."""
        return self._search.access_log_stats(
            days, limit, now_iso=now_iso, since=since, until=until,
        )

    def claim_stats(self) -> dict[str, Any]:
        """Aggregate statistics about the claim table."""
        return self._search.claim_stats()
