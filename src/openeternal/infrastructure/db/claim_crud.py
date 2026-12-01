"""Claim CRUD Store - Core create/read/update/delete operations for Claims.

Batch commit strategy: this store never calls session.commit() directly.
All writes are flushed (flush()) and the single commit is handled by
SessionScope.__exit__ in connection.py.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from openeternal.core.memory.model import Claim, ClaimState
from openeternal.infrastructure.db._sql_utils import (
    merge_unique_values as _merge_unique_values,
)
from openeternal.infrastructure.db.models import (
    ClaimORM,
    ConflictAuditORM,
    MemoryAccessLogORM,
)
from openeternal.utils.ids import uuid7_str
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso

# entity_key 命名空间白名单
_VALID_ENTITY_KEY_PREFIXES = ("person:", "user.", "topic:")


def _validate_entity_key(entity_key: str) -> str:
    """Strip and validate entity_key namespace.

    Returns the stripped key on success.
    Raises ValueError on invalid key.
    """
    stripped = entity_key.strip()
    if not stripped:
        raise ValueError("entity_key must not be empty")
    if not any(stripped.startswith(prefix) for prefix in _VALID_ENTITY_KEY_PREFIXES):
        raise ValueError(
            f"entity_key must start with one of {_VALID_ENTITY_KEY_PREFIXES}, got: {stripped!r}"
        )
    return stripped


def _normalize_content(content: str) -> str:
    """Strip and collapse internal whitespace."""
    return re.sub(r"\s+", " ", content.strip())


def _orm_from_claim(claim: Claim) -> ClaimORM:
    """Build a ClaimORM from a Claim domain object."""
    return ClaimORM(
        id=claim.id,
        claim_type=claim.claim_type,
        entity_key=_validate_entity_key(claim.entity_key),
        content=_normalize_content(claim.content),
        confidence=claim.confidence,
        evidence_ids=json_dumps(claim.evidence_ids),
        state=claim.state,
        created_at=claim.created_at,
        superseded_by=claim.superseded_by,
        metadata_json=(
            json_dumps(claim.metadata_json) if claim.metadata_json else None
        ),
        valid_from=claim.created_at,
        valid_to=None,
        memory_level=claim.memory_level,
        last_accessed_at=claim.last_accessed_at or None,
        access_count=claim.access_count,
        expires_at=claim.expires_at,
        promoted_from=claim.promoted_from,
    )


def _normalize_claim_content(content: str) -> str:
    return " ".join(content.strip().casefold().split())


def _content_tokens(content: str) -> set[str]:
    return set(_normalize_claim_content(content).split())


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    intersection = len(a & b)
    union = len(a | b)
    return intersection / union if union > 0 else 0.0


def _chunked(values: list[str], size: int) -> Iterable[list[str]]:
    if size <= 0:
        raise ValueError("size must be > 0")
    for index in range(0, len(values), size):
        yield values[index : index + size]


class ClaimCRUDStore:
    """Core CRUD operations for Claim records."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def insert(self, claim: Claim) -> None:
        """插入新 Claim"""
        self._session.add(_orm_from_claim(claim))
        self._session.flush()

    def insert_many(self, claims: Iterable[Claim]) -> int:
        """批量插入 Claim"""
        count = 0
        for claim in claims:
            self._session.add(_orm_from_claim(claim))
            count += 1
        self._session.flush()
        return count

    def insert_conflict_audit(self, audit: ConflictAuditORM) -> None:
        self._session.add(audit)
        self._session.flush()

    def get_by_id(self, claim_id: str) -> ClaimORM | None:
        """根据 ID 获取 Claim"""
        stmt = select(ClaimORM).where(ClaimORM.id == claim_id).limit(1)
        return self._session.execute(stmt).scalars().first()

    def get_by_ids(self, claim_ids: list[str]) -> list[ClaimORM]:
        """Batch fetch claim records by IDs (single query)."""
        if not claim_ids:
            return []
        stmt = select(ClaimORM).where(ClaimORM.id.in_(claim_ids))
        return list(self._session.execute(stmt).scalars().all())

    def get_active_by_entity_key(self, entity_key: str) -> list[ClaimORM]:
        """获取指定 entity_key 的所有活跃 Claim"""
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.entity_key == entity_key)
            .where(ClaimORM.state == ClaimState.ACTIVE.value)
            .order_by(ClaimORM.created_at.desc())
        )
        return list(self._session.execute(stmt).scalars().all())

    def find_exact_active_duplicate(self, claim: Claim) -> ClaimORM | None:
        """查找与新 Claim 完全重复的活跃 Claim。

        SQL-level filtering by entity_key + claim_type + state reduces the
        candidate set before the (necessarily Python-level) content
        normalization comparison.
        """
        normalized_entity_key = claim.entity_key.strip()
        normalized_content = _normalize_claim_content(claim.content)
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.entity_key == normalized_entity_key)
            .where(ClaimORM.claim_type == claim.claim_type)
            .where(ClaimORM.state == ClaimState.ACTIVE.value)
        )
        for existing in self._session.execute(stmt).scalars().all():
            if _normalize_claim_content(existing.content) == normalized_content:
                return existing
        return None

    def find_fuzzy_duplicate(self, claim: Claim, *, threshold: float = 0.8) -> ClaimORM | None:
        """Find an active claim with same entity_key and similar content.

        Uses Jaccard similarity on word tokens. Returns the existing claim
        if similarity >= threshold, else None.

        Complexity: O(N) where N is the number of active claims for the
        entity_key. This is acceptable because entity clusters are small
        (< 100 claims in practice).
        """
        normalized_entity_key = claim.entity_key.strip()
        new_tokens = _content_tokens(claim.content)
        if not new_tokens:
            return None
        for existing in self.get_active_by_entity_key(normalized_entity_key):
            if existing.claim_type != claim.claim_type:
                continue
            existing_tokens = _content_tokens(str(existing.content or ""))
            if not existing_tokens:
                continue
            sim = _jaccard_similarity(new_tokens, existing_tokens)
            if sim >= threshold:
                return existing
        return None

    def merge_evidence_ids(self, claim_id: str, evidence_ids: Iterable[str]) -> ClaimORM:
        """将新的 evidence ids 合并到已有 Claim，保持去重和稳定顺序。"""
        claim = self.get_by_id(claim_id)
        if claim is None:
            raise ValueError(f"claim not found: {claim_id}")

        existing_ids = claim.evidence_ids_list()
        merged_ids = _merge_unique_values(existing_ids, evidence_ids)
        if merged_ids != existing_ids:
            claim.evidence_ids = json_dumps(merged_ids)
            self._session.add(claim)
            self._session.flush()
        return claim

    def merge_reinforce(self, existing: ClaimORM, new_claim: Claim) -> None:
        """Merge evidence_ids from a new Claim into an existing ClaimORM.

        Called during extraction when an exact duplicate is found.
        Merges evidence_ids from the new claim into the existing claim,
        ensuring deduplication. Other fields are not modified.

        Args:
            existing: The existing ClaimORM row (already persisted).
            new_claim: The new Claim domain object being processed.
        """
        existing_ids = existing.evidence_ids_list()
        new_ids = list(new_claim.evidence_ids) if hasattr(new_claim, "evidence_ids") else []
        merged_ids = _merge_unique_values(existing_ids, new_ids)
        if merged_ids != existing_ids:
            existing.evidence_ids = json_dumps(merged_ids)
            self._session.add(existing)
            self._session.flush()

    def list_claimed_evidence_ids(
        self,
        *,
        state: str | None = ClaimState.ACTIVE.value,
    ) -> set[str]:
        """列出已被 Claim 引用过的 Evidence IDs。"""
        stmt = select(ClaimORM.evidence_ids)
        if state:
            stmt = stmt.where(ClaimORM.state == state)

        claimed_ids: set[str] = set()
        for raw in self._session.execute(stmt).scalars():
            try:
                evidence_ids = json.loads(raw) if raw else []
            except json.JSONDecodeError:
                continue
            if not isinstance(evidence_ids, list):
                continue
            claimed_ids.update(str(evidence_id) for evidence_id in evidence_ids)
        return claimed_ids

    def list_recent(
        self,
        *,
        limit: int = 50,
        state: str | None = None,
        memory_level: str | None = None,
    ) -> list[ClaimORM]:
        """列出最近的 Claim"""
        stmt = select(ClaimORM).order_by(ClaimORM.created_at.desc())
        if state:
            stmt = stmt.where(ClaimORM.state == state)
        if memory_level:
            stmt = stmt.where(ClaimORM.memory_level == memory_level)
        stmt = stmt.limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def update_state(self, claim_id: str, new_state: str, superseded_by: str | None = None) -> None:
        """更新 Claim 状态"""
        values: dict[str, Any] = {"state": new_state, "superseded_by": superseded_by}
        if new_state == ClaimState.SUPERSEDED.value:
            values["valid_to"] = utc_now_iso()
        stmt = update(ClaimORM).where(ClaimORM.id == claim_id).values(**values)
        self._session.execute(stmt)
        self._session.flush()

    def batch_update_state(self, claim_ids: list[str], new_state: str) -> int:
        """批量更新 Claim 状态。返回实际更新的行数。"""
        if not claim_ids:
            return 0
        stmt = update(ClaimORM).where(ClaimORM.id.in_(claim_ids)).values(state=new_state)
        result = cast(CursorResult, self._session.execute(stmt))
        self._session.flush()
        return result.rowcount

    def batch_delete(self, claim_ids: list[str]) -> int:
        """批量 soft-delete Claim (state -> incorrect)。返回实际更新的行数。"""
        if not claim_ids:
            return 0
        stmt = (
            update(ClaimORM)
            .where(ClaimORM.id.in_(claim_ids))
            .values(state=ClaimState.INCORRECT.value)
        )
        result = cast(CursorResult, self._session.execute(stmt))
        self._session.flush()
        return result.rowcount

    def update_access_stats(self, claim_id: str, *, accessed_at: str | None = None) -> bool:
        timestamp = accessed_at or utc_now_iso()
        stmt = (
            update(ClaimORM)
            .where(ClaimORM.id == claim_id)
            .values(
                last_accessed_at=timestamp,
                access_count=ClaimORM.access_count + 1,
            )
        )
        result = cast(CursorResult, self._session.execute(stmt))
        if result.rowcount:
            self._session.add(
                MemoryAccessLogORM(
                    id=uuid7_str(),
                    claim_id=claim_id,
                    access_type="recall",
                    track_access=True,
                    created_at=timestamp,
                )
            )
        self._session.flush()
        return bool(result.rowcount)

    def update_feedback(self, claim_id: str, signal: str) -> dict[str, Any] | None:
        """Store user feedback signal in claim metadata_json.

        Args:
            claim_id: target claim id
            signal: one of "useful", "wrong", "outdated"

        Returns:
            Updated metadata dict, or None if claim not found.
        """
        row = self._session.get(ClaimORM, claim_id)
        if row is None:
            return None
        try:
            metadata = json.loads(row.metadata_json) if row.metadata_json else {}
            if not isinstance(metadata, dict):
                metadata = {}
        except (json.JSONDecodeError, TypeError):
            metadata = {}
        metadata["feedback"] = {"signal": signal, "at": utc_now_iso()}
        row.metadata_json = json_dumps(metadata)
        self._session.flush()
        return metadata

    def latest_claim_time(self) -> str | None:
        """Return created_at of the most recent claim, or None if no claims."""
        stmt = select(ClaimORM.created_at).order_by(ClaimORM.created_at.desc()).limit(1)
        row = self._session.execute(stmt).scalars().first()
        return str(row) if row is not None else None

    def iter_all(self, page_size: int = 1000) -> Iterable[ClaimORM]:
        """Iterate all claims in pages to avoid OOM on large tables."""
        offset = 0
        while True:
            rows = (
                self._session.execute(
                    select(ClaimORM)
                    .order_by(ClaimORM.created_at.asc())
                    .offset(offset)
                    .limit(page_size)
                )
                .scalars()
                .all()
            )
            if not rows:
                break
            yield from rows
            offset += page_size
