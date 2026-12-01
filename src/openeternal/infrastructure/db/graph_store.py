"""Graph Store - Claim 关系图谱存储层

MVP 仅支持：IMPLIES / CONTRADICTS / RELATED_TO
参考：plan-claim-graph-relations.md

Batch commit strategy: this store never calls session.commit() directly.
All writes are flushed (flush()) and the single commit is handled by
SessionScope.__exit__ in connection.py.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, cast

from loguru import logger
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from openeternal.core.graph import build_stored_relation_explanation
from openeternal.infrastructure.db._sql_utils import merge_unique_values as _merge_unique_values
from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM
from openeternal.utils.json import json_dumps

# Python 3.10 compat: sqlite3 module-level constants added in 3.11
_SQLITE_CONSTRAINT_FOREIGNKEY = getattr(sqlite3, "SQLITE_CONSTRAINT_FOREIGNKEY", 787)
_SQLITE_CONSTRAINT_UNIQUE = getattr(sqlite3, "SQLITE_CONSTRAINT_UNIQUE", 2067)
_SQLITE_CONSTRAINT_PRIMARYKEY = getattr(sqlite3, "SQLITE_CONSTRAINT_PRIMARYKEY", 1555)

GRAPH_RELATION_SUPPORT_MODE = "speculative"
GRAPH_RELATION_SUPPORT_NOTE = (
    "Graph relation output is inferred context and should not be treated as a grounded fact."
)


class RelationType(str, Enum):
    """MVP 仅支持 3 种关系"""

    IMPLIES = "IMPLIES"  # A 隐含/推导出 B
    CONTRADICTS = "CONTRADICTS"  # A 与 B 矛盾
    RELATED_TO = "RELATED_TO"  # A 与 B 相关


@dataclass(frozen=True)
class ClaimRelation:
    """Claim 关系数据对象"""

    id: str
    source_claim_id: str
    target_claim_id: str
    relation_type: str
    confidence: float
    evidence_ids: list[str]
    inferred_by: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source_claim_id": self.source_claim_id,
            "target_claim_id": self.target_claim_id,
            "relation_type": self.relation_type,
            "confidence": self.confidence,
            "evidence_ids": self.evidence_ids,
            "inferred_by": self.inferred_by,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class ClaimRelationWriteResult:
    """Claim relation upsert audit result."""

    relation: ClaimRelation
    created: bool
    updated: bool


@dataclass(frozen=True)
class ClaimRelationWriteRejected:
    """Claim relation write rejection with stable reason semantics."""

    reason: str
    message: str


@dataclass(frozen=True)
class RelationTraversal:
    relation: ClaimRelation
    distance: int


class GraphStore:
    """Claim 关系图谱存储

    负责 Claim 关系的 CRUD 与查询。

    Cache Invalidation Strategy:
    - add_relation() invalidates neighbor and overview caches
    - prune_low_confidence_relations() invalidates all caches
    - External mutations (claim creation/deletion) do NOT invalidate caches
    - If external mutations are added, must call _invalidate_neighbor_cache_all()
    """

    MAX_DEPTH = 10
    MAX_VISITED_NODES = 10000
    _NEIGHBOR_CACHE_MAX = 256
    _OVERVIEW_STATS_TTL = 300  # 5 minutes in seconds

    def __init__(self, session: Session) -> None:
        self._session = session
        self._migrated_schema_contract_enforced: bool | None = None
        self._neighbor_cache: OrderedDict[
            tuple[str, str | None, str, float], list[ClaimRelation]
        ] = OrderedDict()
        # In-memory cache for graph_overview_stats() to avoid repeated heavy
        # aggregate queries. Stored as (timestamp, result_dict) and refreshed
        # only when the TTL expires or the graph mutates via add_relation().
        self._overview_stats_cache: tuple[float, dict[str, Any]] | None = None

    def relation_stats(self) -> dict[str, Any]:
        """Return relation quality statistics."""
        total = (
            self._session.execute(select(func.count()).select_from(ClaimRelationORM)).scalar() or 0
        )

        # By type
        type_rows = self._session.execute(
            select(ClaimRelationORM.relation_type, func.count()).group_by(
                ClaimRelationORM.relation_type
            )
        ).all()
        by_type = {row[0]: row[1] for row in type_rows}

        # By inferred_by
        inferred_rows = self._session.execute(
            select(ClaimRelationORM.inferred_by, func.count()).group_by(
                ClaimRelationORM.inferred_by
            )
        ).all()
        by_inferred_by = {row[0]: row[1] for row in inferred_rows}

        # Confidence distribution
        conf_rows = self._session.execute(
            select(ClaimRelationORM.confidence, func.count()).group_by(ClaimRelationORM.confidence)
        ).all()
        confidence_distribution = {str(row[0]): row[1] for row in conf_rows}

        # Low confidence (below 0.5)
        low_confidence_count = (
            self._session.execute(
                select(func.count())
                .select_from(ClaimRelationORM)
                .where(ClaimRelationORM.confidence < 0.5)
            ).scalar()
            or 0
        )

        return {
            "total": total,
            "by_type": by_type,
            "by_inferred_by": by_inferred_by,
            "confidence_distribution": confidence_distribution,
            "low_confidence_count": low_confidence_count,
        }

    def graph_overview_stats(self) -> dict[str, Any]:
        """Return overall graph statistics including claim coverage and top connected claims.

        Results are cached in memory for ``_OVERVIEW_STATS_TTL`` seconds (5 min).
        The cache is invalidated automatically whenever ``add_relation()`` mutates
        the graph, so callers always see a reasonably fresh snapshot without
        paying the aggregate-query cost on every invocation.
        """
        now = time.monotonic()
        if self._overview_stats_cache is not None:
            cached_ts, cached_result = self._overview_stats_cache
            if (now - cached_ts) < self._OVERVIEW_STATS_TTL:
                return cached_result

        total_claims = (
            self._session.execute(
                select(func.count()).select_from(ClaimORM).where(ClaimORM.state == "active")
            ).scalar()
            or 0
        )
        total_relations = (
            self._session.execute(select(func.count()).select_from(ClaimRelationORM)).scalar() or 0
        )

        # Claims with at least one relation (as source or target)
        claims_with_relations = (
            self._session.execute(
                select(func.count()).select_from(
                    select(ClaimRelationORM.source_claim_id)
                    .union(select(ClaimRelationORM.target_claim_id))
                    .subquery()
                )
            ).scalar()
            or 0
        )

        # Top connected claims by relation count
        source_counts = self._session.execute(
            select(
                ClaimRelationORM.source_claim_id.label("claim_id"),
                func.count().label("cnt"),
            )
            .group_by(ClaimRelationORM.source_claim_id)
            .order_by(func.count().desc())
            .limit(10)
        ).all()

        target_counts = self._session.execute(
            select(
                ClaimRelationORM.target_claim_id.label("claim_id"),
                func.count().label("cnt"),
            )
            .group_by(ClaimRelationORM.target_claim_id)
            .order_by(func.count().desc())
            .limit(10)
        ).all()

        # Merge source + target counts
        claim_relation_counts: dict[str, int] = {}
        for row in source_counts:
            claim_relation_counts[row[0]] = claim_relation_counts.get(row[0], 0) + row[1]
        for row in target_counts:
            claim_relation_counts[row[0]] = claim_relation_counts.get(row[0], 0) + row[1]

        top_claims = sorted(claim_relation_counts.items(), key=lambda x: x[1], reverse=True)[:10]

        # Fetch claim content for top claims
        top_claims_detail = []
        if top_claims:
            top_ids = [cid for cid, _ in top_claims]
            claim_rows = self._session.execute(
                select(ClaimORM.id, ClaimORM.content, ClaimORM.entity_key).where(
                    ClaimORM.id.in_(top_ids)
                )
            ).all()
            claim_map = {row[0]: (row[1], row[2]) for row in claim_rows}
            for cid, count in top_claims:
                content, entity_key = claim_map.get(cid, ("(unknown)", None))
                top_claims_detail.append(
                    {
                        "claim_id": cid,
                        "relation_count": count,
                        "content": content[:100],
                        "entity_key": entity_key,
                    }
                )

        coverage_pct = (
            round(claims_with_relations / total_claims * 100, 1) if total_claims > 0 else 0.0
        )

        result = {
            "total_active_claims": total_claims,
            "total_relations": total_relations,
            "claims_with_relations": claims_with_relations,
            "coverage_pct": coverage_pct,
            "top_connected_claims": top_claims_detail,
        }
        self._overview_stats_cache = (time.monotonic(), result)
        return result

    def prune_low_confidence_relations(
        self,
        min_confidence: float,
        *,
        relation_type: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Delete relations below min_confidence threshold.

        Args:
            min_confidence: Minimum confidence to keep
            relation_type: Optional filter by relation type (e.g. "RELATED_TO")
            dry_run: If True, only count without deleting

        Returns:
            Dict with pruned_count, remaining_count, threshold
        """
        base_query = select(ClaimRelationORM).where(ClaimRelationORM.confidence < min_confidence)
        if relation_type:
            base_query = base_query.where(ClaimRelationORM.relation_type == relation_type)

        pruned_count = len(self._session.execute(base_query).scalars().all())

        total_count = (
            self._session.execute(select(func.count()).select_from(ClaimRelationORM)).scalar() or 0
        )

        if not dry_run and pruned_count > 0:
            from sqlalchemy import delete

            delete_stmt = delete(ClaimRelationORM).where(
                ClaimRelationORM.confidence < min_confidence
            )
            if relation_type:
                delete_stmt = delete_stmt.where(ClaimRelationORM.relation_type == relation_type)
            self._session.execute(delete_stmt)
            self._session.flush()
            self._invalidate_neighbor_cache_all()
            self._invalidate_overview_stats_cache()

        remaining = (
            self._session.execute(select(func.count()).select_from(ClaimRelationORM)).scalar() or 0
        )

        return {
            "pruned_count": pruned_count,
            "remaining_count": total_count - pruned_count if dry_run else remaining,
            "threshold": min_confidence,
            "relation_type": relation_type,
            "dry_run": dry_run,
        }

    def add_relation(
        self,
        *,
        relation_id: str,
        source_claim_id: str,
        target_claim_id: str,
        relation_type: str,
        confidence: float = 0.5,
        evidence_ids: list[str] | None = None,
        inferred_by: str = "system",
        created_at: str,
        updated_at: str,
    ) -> ClaimRelationWriteResult | ClaimRelationWriteRejected:
        """添加关系，幂等（同 source/target/type 已存在则更新）

        Returns:
            ClaimRelationWriteResult: 新增或更新成功后的审计结果
            ClaimRelationWriteRejected: 已知 rejection 路径
        """
        if relation_type not in {t.value for t in RelationType}:
            return self._reject(
                reason="invalid_relation_type",
                message=f"unsupported relation_type: {relation_type}",
            )
        if confidence < 0.0 or confidence > 1.0:
            original = confidence
            confidence = max(0.0, min(1.0, confidence))
            logger.warning(
                "confidence clamped from {} to {} (relation_id={})",
                original,
                confidence,
                relation_id,
            )
        if self._claim_relations_schema_contract_enforced():
            result = self._add_relation_migrated_schema(
                relation_id=relation_id,
                source_claim_id=source_claim_id,
                target_claim_id=target_claim_id,
                relation_type=relation_type,
                confidence=confidence,
                evidence_ids=evidence_ids,
                inferred_by=inferred_by,
                created_at=created_at,
                updated_at=updated_at,
            )
            self._invalidate_neighbor_cache(source_claim_id)
            self._invalidate_neighbor_cache(target_claim_id)
            self._invalidate_overview_stats_cache()
            return result
        result = self._add_relation_legacy(
            relation_id=relation_id,
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=relation_type,
            confidence=confidence,
            evidence_ids=evidence_ids,
            inferred_by=inferred_by,
            created_at=created_at,
            updated_at=updated_at,
        )
        self._invalidate_neighbor_cache(source_claim_id)
        self._invalidate_neighbor_cache(target_claim_id)
        self._invalidate_overview_stats_cache()
        return result

    def _add_relation_legacy(
        self,
        *,
        relation_id: str,
        source_claim_id: str,
        target_claim_id: str,
        relation_type: str,
        confidence: float,
        evidence_ids: list[str] | None,
        inferred_by: str,
        created_at: str,
        updated_at: str,
    ) -> ClaimRelationWriteResult | ClaimRelationWriteRejected:
        if not self._relation_endpoints_exist(
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
        ):
            return self._reject(
                reason="missing_claim_endpoint",
                message=("source_claim_id and target_claim_id must refer to existing claim rows"),
            )

        existing = self._get_existing_relation(
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=relation_type,
        )
        merged_evidence_ids = _merge_unique_values((), evidence_ids or [])
        evidence_ids_json = json_dumps(merged_evidence_ids)

        if existing is not None:
            return self._update_existing_relation(
                existing,
                confidence=confidence,
                evidence_ids=evidence_ids or [],
                inferred_by=inferred_by,
                updated_at=updated_at,
            )

        orm = ClaimRelationORM(
            id=relation_id,
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=relation_type,
            confidence=confidence,
            evidence_ids=evidence_ids_json,
            inferred_by=inferred_by,
            created_at=created_at,
            updated_at=updated_at,
        )
        self._session.add(orm)
        savepoint = None
        try:
            savepoint = self._session.begin_nested()
            self._session.flush()
            savepoint.commit()
        except IntegrityError:
            if savepoint is not None and savepoint.is_active:
                savepoint.rollback()
            existing = self._get_existing_relation(
                source_claim_id=source_claim_id,
                target_claim_id=target_claim_id,
                relation_type=relation_type,
            )
            if existing is None:
                if not self._relation_endpoints_exist(
                    source_claim_id=source_claim_id,
                    target_claim_id=target_claim_id,
                ):
                    return self._reject(
                        reason="referential_integrity_lost",
                        message=(
                            "claim endpoint disappeared before the relation write "
                            "could be committed"
                        ),
                    )
                raise
            return self._update_existing_relation(
                existing,
                confidence=confidence,
                evidence_ids=evidence_ids or [],
                inferred_by=inferred_by,
                updated_at=updated_at,
            )

        self._session.refresh(orm)
        return ClaimRelationWriteResult(
            relation=self._to_dataclass(orm),
            created=True,
            updated=False,
        )

    def _add_relation_migrated_schema(
        self,
        *,
        relation_id: str,
        source_claim_id: str,
        target_claim_id: str,
        relation_type: str,
        confidence: float,
        evidence_ids: list[str] | None,
        inferred_by: str,
        created_at: str,
        updated_at: str,
    ) -> ClaimRelationWriteResult | ClaimRelationWriteRejected:
        merged_evidence_ids = _merge_unique_values((), evidence_ids or [])
        insert_stmt = sqlite_insert(ClaimRelationORM).values(
            id=relation_id,
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=relation_type,
            confidence=confidence,
            evidence_ids=json_dumps(merged_evidence_ids),
            inferred_by=inferred_by,
            created_at=created_at,
            updated_at=updated_at,
        )
        insert_stmt = insert_stmt.on_conflict_do_nothing(
            index_elements=[
                ClaimRelationORM.source_claim_id,
                ClaimRelationORM.target_claim_id,
                ClaimRelationORM.relation_type,
            ]
        )
        savepoint = self._session.begin_nested()
        try:
            result = cast(CursorResult, self._session.execute(insert_stmt))
            if result.rowcount:
                self._session.flush()
                savepoint.commit()
            else:
                savepoint.rollback()
                existing = self._get_existing_relation(
                    source_claim_id=source_claim_id,
                    target_claim_id=target_claim_id,
                    relation_type=relation_type,
                )
                if existing is None:
                    raise RuntimeError(
                        "directed-edge conflict insert was skipped but no existing relation "
                        "was found"
                    )
                return self._update_existing_relation(
                    existing,
                    confidence=confidence,
                    evidence_ids=evidence_ids or [],
                    inferred_by=inferred_by,
                    updated_at=updated_at,
                )
        except IntegrityError as exc:
            savepoint.rollback()
            integrity_kind = self._classify_sqlite_integrity_error(exc)
            if integrity_kind == "foreign_key":
                return self._reject(
                    reason="referential_integrity_lost",
                    message=(
                        "claim endpoint disappeared before the relation write could be committed"
                    ),
                )
            if integrity_kind == "primary_key" and self._is_claim_relation_id_primary_key_conflict(
                exc
            ):
                return self._reject(
                    reason="relation_id_conflict",
                    message="relation_id already exists on claim_relations.id",
                )
            raise

        orm = self._session.get(ClaimRelationORM, relation_id)
        if orm is None:
            raise RuntimeError(f"created relation {relation_id} was not readable after commit")
        return ClaimRelationWriteResult(
            relation=self._to_dataclass(orm),
            created=True,
            updated=False,
        )

    @staticmethod
    def _reject(*, reason: str, message: str) -> ClaimRelationWriteRejected:
        return ClaimRelationWriteRejected(reason=reason, message=message)

    @staticmethod
    def _classify_sqlite_integrity_error(exc: IntegrityError) -> str | None:
        orig = getattr(exc, "orig", None)
        error_name = getattr(orig, "sqlite_errorname", None)
        error_code = getattr(orig, "sqlite_errorcode", None)

        if error_name == "SQLITE_CONSTRAINT_FOREIGNKEY":
            return "foreign_key"
        if error_name == "SQLITE_CONSTRAINT_UNIQUE":
            return "unique"
        if error_name == "SQLITE_CONSTRAINT_PRIMARYKEY":
            return "primary_key"
        if error_code == _SQLITE_CONSTRAINT_FOREIGNKEY:
            return "foreign_key"
        if error_code == _SQLITE_CONSTRAINT_UNIQUE:
            return "unique"
        if error_code == _SQLITE_CONSTRAINT_PRIMARYKEY:
            return "primary_key"
        return None

    @staticmethod
    def _is_claim_relation_id_primary_key_conflict(exc: IntegrityError) -> bool:
        orig = getattr(exc, "orig", None)
        return "claim_relations.id" in str(orig or exc)

    def _claim_relations_schema_contract_enforced(self) -> bool:
        if self._migrated_schema_contract_enforced is not None:
            return self._migrated_schema_contract_enforced
        conn = self._session.connection()
        index_rows = conn.exec_driver_sql("PRAGMA index_list(claim_relations)").fetchall()
        unique_index_names = {str(row[1]) for row in index_rows if len(row) > 2 and int(row[2])}
        foreign_key_rows = conn.exec_driver_sql(
            "PRAGMA foreign_key_list(claim_relations)"
        ).fetchall()
        fk_columns = {
            str(row[3]) for row in foreign_key_rows if len(row) > 3 and str(row[2]) == "claim"
        }
        self._migrated_schema_contract_enforced = (
            "uq_claim_relations_directed_edge" in unique_index_names
            and {"source_claim_id", "target_claim_id"}.issubset(fk_columns)
        )
        return self._migrated_schema_contract_enforced

    def _relation_endpoints_exist(
        self,
        *,
        source_claim_id: str,
        target_claim_id: str,
    ) -> bool:
        required_ids = {source_claim_id, target_claim_id}
        stmt = select(ClaimORM.id).where(ClaimORM.id.in_(required_ids))
        existing_ids = set(self._session.execute(stmt).scalars().all())
        return required_ids.issubset(existing_ids)

    def _get_existing_relation(
        self,
        *,
        source_claim_id: str,
        target_claim_id: str,
        relation_type: str,
    ) -> ClaimRelationORM | None:
        stmt = (
            select(ClaimRelationORM)
            .where(ClaimRelationORM.source_claim_id == source_claim_id)
            .where(ClaimRelationORM.target_claim_id == target_claim_id)
            .where(ClaimRelationORM.relation_type == relation_type)
        )
        return self._session.execute(stmt).scalars().first()

    def _update_existing_relation(
        self,
        existing: ClaimRelationORM,
        *,
        confidence: float,
        evidence_ids: list[str],
        inferred_by: str,
        updated_at: str,
    ) -> ClaimRelationWriteResult:
        existing_evidence_ids = _load_relation_evidence_ids(existing.evidence_ids)
        merged_evidence_ids = _merge_unique_values(existing_evidence_ids, evidence_ids)
        preserve_user_metadata = existing.inferred_by == "user" and inferred_by != "user"
        if not preserve_user_metadata:
            if existing.inferred_by != "user" and inferred_by != "user":
                if confidence > existing.confidence:
                    existing.confidence = confidence
                    existing.inferred_by = inferred_by
            else:
                existing.confidence = confidence
                existing.inferred_by = inferred_by
        existing.evidence_ids = json_dumps(merged_evidence_ids)
        existing.updated_at = updated_at
        self._session.flush()
        self._session.refresh(existing)
        return ClaimRelationWriteResult(
            relation=self._to_dataclass(existing),
            created=False,
            updated=True,
        )

    def get_neighbors(
        self,
        claim_id: str,
        *,
        relation_type: str | None = None,
        direction: str = "both",  # out | in | both
        depth: int = 1,
        min_confidence: float = 0.0,
    ) -> list[ClaimRelation]:
        """获取某 Claim 的邻居关系

        Args:
            claim_id: 查询的 Claim ID
            relation_type: 可选过滤关系类型
            direction: 方向（out= outgoing, in= incoming, both=双向）
            depth: 遍历深度（1=直接邻居，2=两跳，依此类推）
            min_confidence: 最低 confidence 过滤（0.0=不过滤）
        """
        if depth < 1:
            raise ValueError("depth must be >= 1")
        return [
            traversal.relation
            for traversal in self._walk_relations(
                claim_id,
                relation_type=relation_type,
                direction=direction,
                depth=depth,
                min_confidence=min_confidence,
            )
        ]

    def get_neighbors_batch(
        self,
        claim_ids: set[str],
        *,
        relation_type: str | None = None,
        direction: str = "both",
        min_confidence: float = 0.0,
    ) -> list[ClaimRelation]:
        """Fetch 1-hop neighbor relations for multiple claim IDs in one query.

        Returns deduplicated ClaimRelation objects where either source or
        target is in *claim_ids*.
        """
        if not claim_ids:
            return []

        conditions = []
        if direction in ("out", "both"):
            conditions.append(ClaimRelationORM.source_claim_id.in_(claim_ids))
        if direction in ("in", "both"):
            conditions.append(ClaimRelationORM.target_claim_id.in_(claim_ids))
        if not conditions:
            return []

        stmt = (
            select(ClaimRelationORM)
            .where(or_(*conditions))
            .order_by(ClaimRelationORM.created_at.asc(), ClaimRelationORM.id.asc())
        )
        if relation_type:
            stmt = stmt.where(ClaimRelationORM.relation_type == relation_type)
        if min_confidence > 0:
            stmt = stmt.where(ClaimRelationORM.confidence >= min_confidence)

        rows = self._session.execute(stmt).scalars().all()
        seen: set[str] = set()
        results: list[ClaimRelation] = []
        for row in rows:
            relation = self._to_dataclass(row)
            if relation.id not in seen:
                seen.add(relation.id)
                results.append(relation)
        return results

    def get_neighbor_traversals(
        self,
        claim_id: str,
        *,
        relation_type: str | None = None,
        direction: str = "both",
        depth: int = 1,
        min_confidence: float = 0.0,
    ) -> list[RelationTraversal]:
        """获取带距离信息的关系遍历结果。"""
        if depth < 1:
            raise ValueError("depth must be >= 1")
        return self._walk_relations(
            claim_id,
            relation_type=relation_type,
            direction=direction,
            depth=depth,
            min_confidence=min_confidence,
        )

    def detect_conflicts(
        self, claim_id: str, *, depth: int = 1, min_confidence: float = 0.0
    ) -> list[ClaimRelation]:
        """检测某 Claim 的 CONTRADICTS 关系（冲突）

        Returns:
            所有与该 Claim 有 CONTRADICTS 关系的边
        """
        return [
            traversal.relation
            for traversal in self._walk_relations(
                claim_id,
                relation_type=None,
                direction="both",
                depth=depth,
                min_confidence=min_confidence,
            )
            if traversal.relation.relation_type == RelationType.CONTRADICTS.value
        ]

    def _explain_traversals(
        self,
        claim_id: str,
        traversals: list[RelationTraversal],
    ) -> list[dict[str, Any]]:
        """Batch-fetch claim snapshots and build explanations for traversals.

        Shared helper for explain_neighbors and explain_conflicts to avoid
        duplicating the snapshot-collection + batch-fetch + explain loop.
        """
        snap_ids: set[str] = set()
        for t in traversals:
            snap_ids.add(t.relation.source_claim_id)
            snap_ids.add(t.relation.target_claim_id)
        snapshot_cache = self._get_claim_snap_batch(snap_ids)
        return [
            self._build_relation_explanation(
                claim_id,
                t.relation,
                distance=t.distance,
                snapshot_cache=snapshot_cache,
            )
            for t in traversals
        ]

    def explain_neighbors(
        self,
        claim_id: str,
        *,
        relation_type: str | None = None,
        direction: str = "both",
        depth: int = 1,
        min_confidence: float = 0.0,
    ) -> list[dict[str, Any]]:
        traversals = self._walk_relations(
            claim_id,
            relation_type=relation_type,
            direction=direction,
            depth=depth,
            min_confidence=min_confidence,
        )
        return self._explain_traversals(claim_id, traversals)

    def explain_conflicts(
        self, claim_id: str, *, depth: int = 1, min_confidence: float = 0.0
    ) -> list[dict[str, Any]]:
        traversals = self._walk_relations(
            claim_id,
            relation_type=None,
            direction="both",
            depth=depth,
            min_confidence=min_confidence,
        )
        ranked = sorted(
            (t for t in traversals if t.relation.relation_type == RelationType.CONTRADICTS.value),
            key=lambda t: (
                t.distance,
                -t.relation.confidence,
                t.relation.id,
            ),
        )
        return self._explain_traversals(claim_id, ranked)

    def summarize_conflicts(self, claim_id: str, *, depth: int = 1) -> list[dict[str, Any]]:
        return self.summarize_conflict_explanations(
            claim_id,
            self.explain_conflicts(claim_id, depth=depth),
        )

    def summarize_conflict_explanations(
        self,
        claim_id: str,
        explanations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for explanation in explanations:
            relation = explanation["relation"]
            source_claim = explanation["source_claim"]
            target_claim = explanation["target_claim"]
            counterparty_claim = target_claim if source_claim["id"] == claim_id else source_claim
            counterparty_claim_id = str(counterparty_claim["id"])
            existing = grouped.get(counterparty_claim_id)
            if existing is None:
                grouped[counterparty_claim_id] = {
                    "counterparty_claim_id": counterparty_claim_id,
                    "counterparty_claim": counterparty_claim,
                    "distance": explanation["distance"],
                    "conflict_count": 1,
                    "max_confidence": relation["confidence"],
                    "relation_ids": [relation["id"]],
                }
                continue

            existing["distance"] = min(existing["distance"], explanation["distance"])
            existing["conflict_count"] += 1
            existing["max_confidence"] = max(
                existing["max_confidence"],
                relation["confidence"],
            )
            existing["relation_ids"].append(relation["id"])

        summaries = []
        for summary in grouped.values():
            relation_ids = sorted(summary["relation_ids"])
            summaries.append(
                {
                    **summary,
                    "relation_ids": relation_ids,
                    "summary": (
                        f"{claim_id} conflicts with {summary['counterparty_claim_id']} "
                        f"via {summary['conflict_count']} stored relation(s)"
                    ),
                }
            )

        return sorted(
            summaries,
            key=lambda item: (
                item["distance"],
                -item["max_confidence"],
                item["counterparty_claim_id"],
            ),
        )

    def find_paths(
        self,
        source_claim_id: str,
        target_claim_id: str,
        *,
        max_depth: int = 3,
        max_paths: int = 5,
    ) -> list[list[ClaimRelation]]:
        return [
            [step["relation"] for step in path]
            for path in self._find_path_steps(
                source_claim_id,
                target_claim_id,
                max_depth=max_depth,
                max_paths=max_paths,
            )
        ]

    def explain_paths(
        self,
        source_claim_id: str,
        target_claim_id: str,
        *,
        max_depth: int = 3,
        max_paths: int = 5,
        min_confidence: float = 0.0,
    ) -> list[dict[str, Any]]:
        paths = self._find_path_steps(
            source_claim_id,
            target_claim_id,
            max_depth=max_depth,
            max_paths=max_paths,
            min_confidence=min_confidence,
        )
        ranked_paths = sorted(paths, key=self._path_sort_key)
        # Batch-fetch all claim snapshots across all paths
        snap_ids: set[str] = {source_claim_id, target_claim_id}
        for path in ranked_paths:
            for step in path:
                snap_ids.add(step["from_claim_id"])
                snap_ids.add(step["to_claim_id"])
        snapshot_cache = self._get_claim_snap_batch(snap_ids)
        return [
            self._build_path_explanation(
                source_claim_id,
                target_claim_id,
                path,
                index=index,
                snapshot_cache=snapshot_cache,
            )
            for index, path in enumerate(ranked_paths, start=1)
        ]

    def _invalidate_neighbor_cache(self, claim_id: str) -> None:
        """Invalidate cached neighbor lookups for a given claim_id."""
        keys_to_remove = [key for key in self._neighbor_cache if key[0] == claim_id]
        for key in keys_to_remove:
            del self._neighbor_cache[key]

    def _invalidate_neighbor_cache_all(self) -> None:
        """Invalidate the entire neighbor cache (used after bulk mutations)."""
        self._neighbor_cache.clear()

    def _invalidate_overview_stats_cache(self) -> None:
        """Invalidate the cached ``graph_overview_stats()`` result.

        Called by ``add_relation()`` whenever the graph mutates so that the
        next call to ``graph_overview_stats()`` re-queries the database and
        returns a fresh snapshot.
        """
        self._overview_stats_cache = None

    def _fetch_neighbors_once(
        self,
        claim_id: str,
        *,
        relation_type: str | None,
        direction: str,
        min_confidence: float = 0.0,
    ) -> list[ClaimRelation]:
        cache_key = (claim_id, relation_type, direction, min_confidence)
        if cache_key in self._neighbor_cache:
            self._neighbor_cache.move_to_end(cache_key)
            return list(self._neighbor_cache[cache_key])

        results: list[ClaimRelation] = []
        seen_relations: set[str] = set()

        if direction in ("out", "both"):
            stmt = (
                select(ClaimRelationORM)
                .where(ClaimRelationORM.source_claim_id == claim_id)
                .order_by(ClaimRelationORM.created_at.asc(), ClaimRelationORM.id.asc())
            )
            if relation_type:
                stmt = stmt.where(ClaimRelationORM.relation_type == relation_type)
            if min_confidence > 0:
                stmt = stmt.where(ClaimRelationORM.confidence >= min_confidence)
            rows = self._session.execute(stmt).scalars().all()
            for row in rows:
                relation = self._to_dataclass(row)
                if relation.id in seen_relations:
                    continue
                seen_relations.add(relation.id)
                results.append(relation)

        if direction in ("in", "both"):
            stmt = (
                select(ClaimRelationORM)
                .where(ClaimRelationORM.target_claim_id == claim_id)
                .order_by(ClaimRelationORM.created_at.asc(), ClaimRelationORM.id.asc())
            )
            if relation_type:
                stmt = stmt.where(ClaimRelationORM.relation_type == relation_type)
            if min_confidence > 0:
                stmt = stmt.where(ClaimRelationORM.confidence >= min_confidence)
            rows = self._session.execute(stmt).scalars().all()
            for row in rows:
                relation = self._to_dataclass(row)
                if relation.id in seen_relations:
                    continue
                seen_relations.add(relation.id)
                results.append(relation)

        self._neighbor_cache[cache_key] = list(results)
        if len(self._neighbor_cache) > self._NEIGHBOR_CACHE_MAX:
            self._neighbor_cache.popitem(last=False)
        return results

    def _walk_relations(
        self,
        claim_id: str,
        *,
        relation_type: str | None,
        direction: str,
        depth: int,
        min_confidence: float = 0.0,
    ) -> list[RelationTraversal]:
        if depth > self.MAX_DEPTH:
            depth = self.MAX_DEPTH
        queue = deque([(claim_id, 0)])
        visited_nodes = {claim_id}
        seen_relations: set[str] = set()
        results: list[RelationTraversal] = []

        while queue:
            if len(visited_nodes) > self.MAX_VISITED_NODES:
                break
            current_claim_id, current_depth = queue.popleft()
            if current_depth >= depth:
                continue

            one_hop = self._fetch_neighbors_once(
                current_claim_id,
                relation_type=relation_type,
                direction=direction,
                min_confidence=min_confidence,
            )
            for relation in one_hop:
                relation_distance = current_depth + 1
                if relation.id not in seen_relations:
                    seen_relations.add(relation.id)
                    results.append(
                        RelationTraversal(
                            relation=relation,
                            distance=relation_distance,
                        )
                    )

                for next_claim_id in self._neighbor_nodes_for_relation(current_claim_id, relation):
                    if next_claim_id in visited_nodes:
                        continue
                    visited_nodes.add(next_claim_id)
                    queue.append((next_claim_id, current_depth + 1))

        return results

    @staticmethod
    def _neighbor_nodes_for_relation(claim_id: str, relation: ClaimRelation) -> list[str]:
        next_nodes: list[str] = []
        if relation.source_claim_id == claim_id and relation.target_claim_id != claim_id:
            next_nodes.append(relation.target_claim_id)
        if relation.target_claim_id == claim_id and relation.source_claim_id != claim_id:
            next_nodes.append(relation.source_claim_id)
        return next_nodes

    def _build_relation_explanation(
        self,
        claim_id: str,
        relation: ClaimRelation,
        *,
        distance: int | None = None,
        snapshot_cache: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if snapshot_cache is not None:
            source_claim = snapshot_cache.get(relation.source_claim_id) or self._get_claim_snapshot(
                relation.source_claim_id
            )
            target_claim = snapshot_cache.get(relation.target_claim_id) or self._get_claim_snapshot(
                relation.target_claim_id
            )
        else:
            source_claim = self._get_claim_snapshot(relation.source_claim_id)
            target_claim = self._get_claim_snapshot(relation.target_claim_id)
        explanation = build_stored_relation_explanation(
            source_content=source_claim["content"],
            target_content=target_claim["content"],
            relation_type=relation.relation_type,
            inferred_by=relation.inferred_by,
        )
        payload: dict[str, Any] = {
            "relation": relation.to_dict(),
            "direction": self._direction_for_claim(claim_id, relation),
            "source_claim": source_claim,
            "target_claim": target_claim,
            "explanation": explanation,
            "support_mode": GRAPH_RELATION_SUPPORT_MODE,
            "support_note": GRAPH_RELATION_SUPPORT_NOTE,
        }
        if distance is not None:
            payload["distance"] = distance
        return payload

    def _build_path_explanation(
        self,
        source_claim_id: str,
        target_claim_id: str,
        path: list[dict[str, Any]],
        *,
        index: int,
        snapshot_cache: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        steps: list[dict[str, Any]] = []
        node_ids = [source_claim_id]
        confidences: list[float] = []

        for hop, step in enumerate(path, start=1):
            relation = step["relation"]
            from_claim_id = step["from_claim_id"]
            to_claim_id = step["to_claim_id"]
            node_ids.append(to_claim_id)
            confidences.append(relation.confidence)
            steps.append(
                {
                    "hop": hop,
                    "from_claim_id": from_claim_id,
                    "to_claim_id": to_claim_id,
                    "traversal_direction": self._path_step_traversal_direction(
                        from_claim_id,
                        to_claim_id,
                        relation,
                    ),
                    "relation": relation.to_dict(),
                    "support_mode": GRAPH_RELATION_SUPPORT_MODE,
                    "support_note": GRAPH_RELATION_SUPPORT_NOTE,
                    "explanation": self._build_relation_explanation(
                        from_claim_id,
                        relation,
                        distance=hop,
                        snapshot_cache=snapshot_cache,
                    )["explanation"],
                }
            )

        path_confidence = min(confidences) if confidences else 0.0
        node_chain = " -> ".join(node_ids)
        relation_path = [step["relation"]["relation_type"] for step in steps]
        relation_ids = [step["relation"]["id"] for step in steps]
        return {
            "rank": index,
            "path_index": index,
            "hop_count": len(path),
            "path_confidence": path_confidence,
            "node_path": node_ids,
            "relation_path": relation_path,
            "relation_ids": relation_ids,
            "support_mode": GRAPH_RELATION_SUPPORT_MODE,
            "support_note": GRAPH_RELATION_SUPPORT_NOTE,
            "summary": (
                f"path {index}: {source_claim_id} reaches {target_claim_id} "
                f"in {len(path)} hops via {node_chain} "
                f"({', '.join(relation_path)})"
            ),
            "steps": steps,
        }

    @staticmethod
    def _path_step_traversal_direction(
        from_claim_id: str,
        to_claim_id: str,
        relation: ClaimRelation,
    ) -> str:
        if relation.source_claim_id == from_claim_id and relation.target_claim_id == to_claim_id:
            return "forward"
        if relation.source_claim_id == to_claim_id and relation.target_claim_id == from_claim_id:
            return "reverse"
        if relation.source_claim_id == from_claim_id == to_claim_id:
            return "self"
        return "indirect"

    @staticmethod
    def _direction_for_claim(claim_id: str, relation: ClaimRelation) -> str:
        if relation.source_claim_id == claim_id and relation.target_claim_id == claim_id:
            return "self"
        if relation.source_claim_id == claim_id:
            return "out"
        if relation.target_claim_id == claim_id:
            return "in"
        return "indirect"

    def _get_claim_snapshot(self, claim_id: str) -> dict[str, Any]:
        stmt = select(ClaimORM).where(ClaimORM.id == claim_id).limit(1)
        claim = self._session.execute(stmt).scalars().first()
        if claim is None:
            return {
                "id": claim_id,
                "claim_type": None,
                "entity_key": None,
                "content": "[missing claim]",
                "confidence": None,
                "state": None,
            }
        return {
            "id": claim.id,
            "claim_type": claim.claim_type,
            "entity_key": claim.entity_key,
            "content": claim.content,
            "confidence": claim.confidence,
            "state": claim.state,
        }

    def _get_claim_snap_batch(self, claim_ids: set[str]) -> dict[str, dict[str, Any]]:
        """Batch-fetch claim snapshots for a set of claim IDs.

        Returns a dict mapping claim_id to its snapshot dict.
        Missing claims get a placeholder entry.
        """
        if not claim_ids:
            return {}
        missing = {
            "claim_type": None,
            "entity_key": None,
            "content": "[missing claim]",
            "confidence": None,
            "state": None,
        }
        result: dict[str, dict[str, Any]] = {cid: {"id": cid, **missing} for cid in claim_ids}
        rows = (
            self._session.execute(select(ClaimORM).where(ClaimORM.id.in_(claim_ids)))
            .scalars()
            .all()
        )
        for claim in rows:
            result[str(claim.id)] = {
                "id": claim.id,
                "claim_type": claim.claim_type,
                "entity_key": claim.entity_key,
                "content": claim.content,
                "confidence": claim.confidence,
                "state": claim.state,
            }
        return result

    def _find_path_steps(
        self,
        source_claim_id: str,
        target_claim_id: str,
        *,
        max_depth: int,
        max_paths: int,
        min_confidence: float = 0.0,
    ) -> list[list[dict[str, Any]]]:
        if max_depth < 1:
            raise ValueError("max_depth must be >= 1")
        if max_paths < 1:
            raise ValueError("max_paths must be >= 1")
        if source_claim_id == target_claim_id:
            return [[]]

        queue: deque[tuple[str, list[dict[str, Any]], set[str]]] = deque(
            [(source_claim_id, [], {source_claim_id})]
        )
        paths: list[list[dict[str, Any]]] = []
        seen_signatures: set[tuple[str, ...]] = set()

        while queue:
            current_claim_id, current_path, visited_nodes = queue.popleft()
            if len(current_path) >= max_depth:
                continue
            if self._can_stop_path_search(
                current_path=current_path,
                ranked_paths=paths,
                max_paths=max_paths,
            ):
                break

            one_hop = self._fetch_neighbors_once(
                current_claim_id,
                relation_type=None,
                direction="both",
                min_confidence=min_confidence,
            )
            for relation in one_hop:
                for next_claim_id in self._neighbor_nodes_for_relation(current_claim_id, relation):
                    if next_claim_id in visited_nodes:
                        continue
                    next_step = {
                        "from_claim_id": current_claim_id,
                        "to_claim_id": next_claim_id,
                        "relation": relation,
                    }
                    next_path = [*current_path, next_step]
                    if next_claim_id == target_claim_id:
                        signature = tuple(step["relation"].id for step in next_path)
                        if signature in seen_signatures:
                            continue
                        seen_signatures.add(signature)
                        paths.append(next_path)
                        paths = sorted(paths, key=self._path_sort_key)[:max_paths]
                        continue
                    queue.append(
                        (
                            next_claim_id,
                            next_path,
                            {*visited_nodes, next_claim_id},
                        )
                    )

        return paths

    @staticmethod
    def _can_stop_path_search(
        *,
        current_path: list[dict[str, Any]],
        ranked_paths: list[list[dict[str, Any]]],
        max_paths: int,
    ) -> bool:
        if len(ranked_paths) < max_paths:
            return False
        shortest_possible_hop_count = len(current_path) + 1
        worst_ranked_hop_count = len(ranked_paths[-1])
        return shortest_possible_hop_count > worst_ranked_hop_count

    @staticmethod
    def _path_sort_key(path: list[dict[str, Any]]) -> tuple[int, float, tuple[str, ...]]:
        confidences = [step["relation"].confidence for step in path]
        relation_ids = tuple(step["relation"].id for step in path)
        path_confidence = min(confidences) if confidences else 0.0
        return (len(path), -path_confidence, relation_ids)

    def _to_dataclass(self, orm: ClaimRelationORM) -> ClaimRelation:
        """ORM 转 dataclass"""
        return ClaimRelation(
            id=orm.id,
            source_claim_id=orm.source_claim_id,
            target_claim_id=orm.target_claim_id,
            relation_type=orm.relation_type,
            confidence=orm.confidence,
            evidence_ids=_load_relation_evidence_ids(orm.evidence_ids),
            inferred_by=orm.inferred_by,
            created_at=orm.created_at,
            updated_at=orm.updated_at,
        )


def _load_relation_evidence_ids(raw: str | None) -> list[str]:
    try:
        evidence_ids = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        return []
    if not isinstance(evidence_ids, list):
        return []
    return [str(evidence_id) for evidence_id in evidence_ids]
