"""Claim Search Service - Search, statistics, and entity key operations."""

from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from loguru import logger
from sqlalchemy import case, func, literal_column, or_, select, text
from sqlalchemy.orm import Session

from openeternal.core.memory.model import ClaimState
from openeternal.infrastructure.db._sql_utils import (
    json_text_value_like_pattern as _json_text_value_like_pattern,
)
from openeternal.infrastructure.db._sql_utils import (
    merge_unique_values as _merge_unique_values,
)
from openeternal.infrastructure.db.claim_crud import (
    ClaimCRUDStore,
    _chunked,
    _content_tokens,
    _jaccard_similarity,
)
from openeternal.infrastructure.db.fts_utils import escape_fts5_match
from openeternal.infrastructure.db.fts_utils import sanitize_fts_query as _sanitize_fts_query
from openeternal.infrastructure.db.models import (
    ClaimORM,
)
from openeternal.utils.json import json_dumps
from openeternal.utils.time import _to_utc_iso
from openeternal.utils.time import parse_iso_utc as _parse_iso_utc

PERSON_RECALL_EVIDENCE_BATCH_SIZE = 200

# Cached FTS availability check (None = not yet checked)
_fts_available: bool | None = None


class ClaimSearchService:
    """Search, statistics, and entity key operations for claims."""

    def __init__(self, session: Session, crud: ClaimCRUDStore) -> None:
        self._session = session
        self._crud = crud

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
        if entity_key:
            stmt = stmt.where(ClaimORM.entity_key == entity_key)
        if entity_key_prefixes:
            stmt = stmt.where(
                or_(*(ClaimORM.entity_key.ilike(f"{p}%") for p in entity_key_prefixes))
            )
        elif entity_key_prefix:
            stmt = stmt.where(ClaimORM.entity_key.ilike(f"{entity_key_prefix}%"))
        if claim_type:
            stmt = stmt.where(ClaimORM.claim_type == claim_type)
        if memory_level:
            stmt = stmt.where(ClaimORM.memory_level == memory_level)
        if state:
            stmt = stmt.where(ClaimORM.state == state)
        return stmt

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

        stmt = self._apply_claim_filters(
            select(ClaimORM),
            entity_key=entity_key,
            entity_key_prefix=entity_key_prefix,
            entity_key_prefixes=entity_key_prefixes,
            claim_type=claim_type,
            memory_level=memory_level,
            state=state,
        )

        if since:
            stmt = stmt.where(ClaimORM.created_at >= since)
        if until:
            stmt = stmt.where(ClaimORM.created_at <= until)

        stmt = stmt.order_by(ClaimORM.created_at.desc()).offset(offset).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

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
        stmt = self._apply_claim_filters(
            select(func.count(ClaimORM.id)),
            entity_key=entity_key,
            entity_key_prefix=entity_key_prefix,
            claim_type=claim_type,
            memory_level=memory_level,
            state=state,
        )
        return self._session.execute(stmt).scalar() or 0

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
        fts_query = _sanitize_fts_query(query.strip())
        if not fts_query:
            return []

        # Check if FTS table exists (cached in module-level variable)
        global _fts_available
        if _fts_available is None:
            check = self._session.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claims_fts'")
            ).fetchone()
            _fts_available = check is not None
        if _fts_available:
            # Escape all FTS5 special chars: \ " * + - ^ ( ) : AND OR NOT NEAR
            # Wrap in double quotes to treat the query as a literal phrase
            fts_match = escape_fts5_match(fts_query)
            stmt = select(ClaimORM).where(
                literal_column("rowid").in_(
                    text("SELECT rowid FROM claims_fts WHERE claims_fts MATCH :q").bindparams(
                        q=fts_match
                    )
                )
            )
        else:
            # Fallback to ILIKE when FTS table doesn't exist
            # Escape ILIKE wildcards to prevent user from injecting % or _
            ilike_safe = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            stmt = select(ClaimORM).where(ClaimORM.content.ilike(f"%{ilike_safe}%", escape="\\"))

        stmt = self._apply_claim_filters(
            stmt,
            entity_key=entity_key,
            claim_type=claim_type,
            state=state,
        )
        stmt = stmt.order_by(ClaimORM.created_at.desc()).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def list_entity_keys(
        self,
        *,
        prefix: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List distinct entity_keys with claim counts, optionally filtered by prefix."""
        stmt = (
            select(
                ClaimORM.entity_key,
                func.count(ClaimORM.id).label("claim_count"),
            )
            .group_by(ClaimORM.entity_key)
            .order_by(func.count(ClaimORM.id).desc())
        )
        if prefix:
            stmt = stmt.where(ClaimORM.entity_key.ilike(f"{prefix}%"))
        stmt = stmt.limit(limit)
        rows = self._session.execute(stmt).all()
        return [{"entity_key": row[0], "claim_count": row[1]} for row in rows]

    def list_for_person_recall(
        self,
        *,
        person_key: str,
        evidence_ids: set[str],
    ) -> list[ClaimORM]:
        rows_by_id: dict[str, ClaimORM] = {}

        direct_stmt = (
            select(ClaimORM)
            .where(ClaimORM.entity_key == person_key)
            .order_by(ClaimORM.created_at.asc(), ClaimORM.id.asc())
        )
        for row in self._session.execute(direct_stmt).scalars().all():
            rows_by_id[str(row.id)] = row

        normalized_evidence_ids = [
            evidence_id
            for evidence_id in sorted({str(raw or "").strip() for raw in evidence_ids})
            if evidence_id
        ]
        for batch in _chunked(normalized_evidence_ids, PERSON_RECALL_EVIDENCE_BATCH_SIZE):
            evidence_conditions = [
                ClaimORM.evidence_ids.like(_json_text_value_like_pattern(evidence_id), escape="\\")
                for evidence_id in batch
            ]
            if not evidence_conditions:
                continue
            overlap_stmt = select(ClaimORM).where(or_(*evidence_conditions))
            for row in self._session.execute(overlap_stmt).scalars().all():
                rows_by_id.setdefault(str(row.id), row)

        return sorted(
            rows_by_id.values(),
            key=lambda row: (str(row.created_at or ""), str(row.id or "")),
        )

    def get_active_relation_by_scope_key(self, scope_key: str) -> list[ClaimORM]:
        """获取指定 relation scope 下的所有活跃 relation claims。"""
        normalized_scope_key = str(scope_key or "").strip()
        if not normalized_scope_key:
            return []

        stmt = (
            select(ClaimORM)
            .where(ClaimORM.claim_type == "relation")
            .where(ClaimORM.state == ClaimState.ACTIVE.value)
            .where(
                or_(
                    ClaimORM.entity_key == normalized_scope_key,
                    ClaimORM.entity_key.startswith(f"{normalized_scope_key}."),
                )
            )
            .order_by(ClaimORM.created_at.desc())
        )
        return list(self._session.execute(stmt).scalars().all())

    def find_similar_claims(
        self,
        *,
        entity_key: str,
        threshold: float = 0.8,
    ) -> list[list[ClaimORM]]:
        """Find groups of similar claims under the same entity_key.

        Uses Jaccard similarity on normalized content tokens.
        Returns groups of 2+ similar claims.
        """
        stmt = (
            select(ClaimORM)
            .where(ClaimORM.entity_key == entity_key)
            .where(ClaimORM.state == ClaimState.ACTIVE.value)
            .order_by(ClaimORM.created_at.asc())
        )
        claims = list(self._session.execute(stmt).scalars().all())
        if len(claims) < 2:
            return []

        groups: list[list[ClaimORM]] = []
        assigned: set[str] = set()

        for i, claim_a in enumerate(claims):
            if str(claim_a.id) in assigned:
                continue
            group: list[ClaimORM] = [claim_a]
            tokens_a = _content_tokens(str(claim_a.content or ""))
            for claim_b in claims[i + 1 :]:
                if str(claim_b.id) in assigned:
                    continue
                tokens_b = _content_tokens(str(claim_b.content or ""))
                if _jaccard_similarity(tokens_a, tokens_b) >= threshold:
                    group.append(claim_b)
                    assigned.add(str(claim_b.id))
            if len(group) >= 2:
                assigned.add(str(claim_a.id))
                groups.append(group)

        return groups

    def merge_duplicate_claims(
        self,
        group: list[ClaimORM],
        *,
        dry_run: bool = True,
    ) -> dict:
        """Merge a group of similar claims into one.

        Keeps the claim with highest confidence as primary.
        Merges evidence_ids from all claims.
        Marks others as superseded.

        Returns a summary dict with primary_id, merged_ids, evidence_count.
        """
        if len(group) < 2:
            return {"primary_id": None, "merged_ids": [], "evidence_count": 0}

        # Sort by confidence desc, then created_at asc
        sorted_claims = sorted(
            group,
            key=lambda c: (-(float(c.confidence or 0)), str(c.created_at or "")),
        )
        primary = sorted_claims[0]
        to_merge = sorted_claims[1:]

        # Collect all evidence_ids
        all_evidence: list[str] = []
        for claim in group:
            with contextlib.suppress(json.JSONDecodeError, TypeError):
                ids = json.loads(str(claim.evidence_ids or "[]"))
                if isinstance(ids, list):
                    all_evidence.extend(str(eid) for eid in ids)
        merged_evidence = _merge_unique_values([], all_evidence)

        if not dry_run:
            primary.evidence_ids = json_dumps(merged_evidence)
            for claim in to_merge:
                claim.state = "superseded"
                claim.superseded_by = str(primary.id)
            self._session.flush()

        return {
            "primary_id": str(primary.id),
            "primary_content": str(primary.content or ""),
            "merged_ids": [str(c.id) for c in to_merge],
            "evidence_count": len(merged_evidence),
        }

    def stats_by_level(self) -> dict[str, int]:
        """Return claim count grouped by memory_level."""
        stmt = select(ClaimORM.memory_level, func.count(ClaimORM.id)).group_by(
            ClaimORM.memory_level
        )
        rows = self._session.execute(stmt).all()
        return {str(row[0]): int(row[1]) for row in rows}

    def stats_by_state(self) -> dict[str, int]:
        """Return claim count grouped by state."""
        stmt = select(ClaimORM.state, func.count(ClaimORM.id)).group_by(ClaimORM.state)
        rows = self._session.execute(stmt).all()
        return {str(row[0]): int(row[1]) for row in rows}

    def transition_log_stats(
        self,
        days: int = 7,
        *,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> dict[str, int]:
        """Return transition log stats for the last N days, grouped by from_level->to_level."""
        try:
            filters, params = self._build_time_range_filters(
                days,
                now_iso=now_iso,
                since=since,
                until=until,
            )
            where_clause = " AND ".join(filters) if filters else "1=1"
            sql = text(
                f"SELECT from_level || '->' || to_level AS transition, COUNT(*) AS cnt "
                f"FROM memory_level_transitions "
                f"WHERE {where_clause} "
                f"GROUP BY from_level, to_level "
                f"ORDER BY cnt DESC"
            )
            rows = self._session.execute(sql, params).all()
            return {str(row[0]): int(row[1]) for row in rows}
        except Exception:
            logger.error("claim_store operation failed", exc_info=True)
            logger.opt(exception=True).debug("transition_log_stats query failed")
            return {}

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
        try:
            filters, params = self._build_time_range_filters(
                days,
                now_iso=now_iso,
                since=since,
                until=until,
            )
            params["limit"] = limit
            where_clause = " AND ".join(filters) if filters else "1=1"
            sql = text(
                f"SELECT claim_id, COUNT(*) AS cnt "
                f"FROM memory_access_log "
                f"WHERE {where_clause} "
                f"GROUP BY claim_id "
                f"ORDER BY cnt DESC "
                f"LIMIT :limit"
            )
            rows = self._session.execute(sql, params).all()
            return [{"claim_id": str(row[0]), "access_count": int(row[1])} for row in rows]
        except Exception:
            logger.error("claim_store operation failed", exc_info=True)
            logger.opt(exception=True).debug("access_log_stats query failed")
            return []

    def claim_stats(self) -> dict[str, Any]:
        """Aggregate statistics about the claim table.

        Uses two consolidated queries with conditional aggregation instead
        of many individual COUNT(*) queries.
        """
        # --- Query 1: counts by state + memory_level, with confidence buckets ---
        state_level_rows = self._session.execute(
            select(
                ClaimORM.state,
                ClaimORM.memory_level,
                func.count().label("cnt"),
                func.sum(case((ClaimORM.confidence >= 0.7, 1), else_=0)).label("high_conf"),
                func.sum(
                    case(
                        (ClaimORM.confidence >= 0.4, case((ClaimORM.confidence < 0.7, 1), else_=0)),
                        else_=0,
                    )
                ).label("med_conf"),
                func.sum(case((ClaimORM.confidence < 0.4, 1), else_=0)).label("low_conf"),
            ).group_by(ClaimORM.state, ClaimORM.memory_level)
        ).all()

        total = 0
        by_state: dict[str, int] = {}
        by_memory_level: dict[str, int] = {}
        high_conf = 0
        med_conf = 0
        low_conf = 0
        for row in state_level_rows:
            cnt = row[2]
            total += cnt
            state_key = str(row[0])
            by_state[state_key] = by_state.get(state_key, 0) + cnt
            level_key = str(row[1] or "unknown")
            by_memory_level[level_key] = by_memory_level.get(level_key, 0) + cnt
            high_conf += row[3] or 0
            med_conf += row[4] or 0
            low_conf += row[5] or 0

        # --- Query 2: total active + recent (last 7 days) ---
        since = _to_utc_iso(datetime.now(timezone.utc) - timedelta(days=7))
        active_row = self._session.execute(
            select(
                func.count().label("total"),
                func.count(case((ClaimORM.created_at >= since, 1))).label("recent"),
            ).where(ClaimORM.state == "active")
        ).one()
        active_total = active_row[0] or 0
        recent_count = active_row[1] or 0

        # --- Queries 3-5: dimensions that need their own GROUP BY ---
        # By namespace prefix
        ns_rows = self._session.execute(
            select(
                func.substr(
                    ClaimORM.entity_key,
                    1,
                    func.instr(ClaimORM.entity_key, ":") - 1,
                ).label("ns"),
                func.count(),
            ).group_by("ns")
        ).all()
        by_namespace: dict[str, int] = {}
        for row in ns_rows:
            ns = str(row[0]) if row[0] else "unknown"
            by_namespace[ns] = row[1]

        # By claim_type
        type_rows = self._session.execute(
            select(ClaimORM.claim_type, func.count()).group_by(ClaimORM.claim_type)
        ).all()
        by_claim_type = {str(row[0]): row[1] for row in type_rows}

        # Top 5 entity_keys (active only)
        top_rows = self._session.execute(
            select(ClaimORM.entity_key, func.count().label("cnt"))
            .where(ClaimORM.state == "active")
            .group_by(ClaimORM.entity_key)
            .order_by(func.count().desc())
            .limit(5)
        ).all()
        top_entity_keys = [{"entity_key": str(row[0]), "count": row[1]} for row in top_rows]

        return {
            "total": total,
            "active_total": active_total,
            "recent_count": recent_count,
            "by_state": by_state,
            "by_namespace": by_namespace,
            "by_claim_type": by_claim_type,
            "top_entity_keys": top_entity_keys,
            "confidence_distribution": {
                "high": high_conf,
                "medium": med_conf,
                "low": low_conf,
            },
            "by_memory_level": by_memory_level,
        }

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
