"""PersonCard + Graph 集成

在 PersonCard 中集成 Claim Graph 关系，展示人物关联网络。

参考：plan-claim-graph-relations.md
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from openeternal.core.recall.answer_contract import RecallAnswerContract
from openeternal.infrastructure.db.identity_store import IdentityStore

GRAPH_RELATION_SUPPORT_NOTE = (
    "Graph relation output is inferred context and should not be treated as a grounded fact."
)


class FrozenDict(dict[str, Any]):
    """dict-compatible immutable mapping for nested graph payloads."""

    def _blocked(self, *args: object, **kwargs: object) -> None:
        raise TypeError("FrozenDict is immutable")

    __setitem__ = _blocked
    __delitem__ = _blocked
    clear = _blocked
    pop = _blocked
    popitem = _blocked  # type: ignore[assignment]
    setdefault = _blocked
    update = _blocked

    def __ior__(self, other: object) -> FrozenDict:  # type: ignore[override,misc]
        self._blocked(other)
        return self

    def copy(self) -> FrozenDict:
        return FrozenDict(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> FrozenDict:
        copied = FrozenDict(
            {copy.deepcopy(key, memo): copy.deepcopy(value, memo) for key, value in self.items()}
        )
        memo[id(self)] = copied
        return copied


@dataclass(frozen=True)
class ClaimPersonRef:
    person_key: str
    used_evidence_people_fallback: bool = False


@dataclass(frozen=True)
class PersonRelation:
    """人物关系"""

    target_person_key: str  # 目标人物 person_key
    target_person: str  # 目标人物展示名
    relation_type: str  # IMPLIES | CONTRADICTS | RELATED_TO
    related_claim_ids: Sequence[str]  # 聚合到该人物的 related claim IDs
    relation_ids: Sequence[str]  # 聚合命中的 stored relation IDs
    evidence_ids: Sequence[str]  # stored relation provenance evidence IDs
    inferred_by: Sequence[str]  # 聚合命中的 relation 来源
    graph_distance: int = 1
    is_direct: bool = True
    used_evidence_people_fallback: bool = False
    provenance_evidence_count: int = 0
    relation_count: int = 1
    summary: str = ""
    confidence: float = 0.5
    support_mode: str = "speculative"
    support_note: str = GRAPH_RELATION_SUPPORT_NOTE
    representative_path: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "related_claim_ids", _freeze_sequence(self.related_claim_ids))
        object.__setattr__(self, "relation_ids", _freeze_sequence(self.relation_ids))
        object.__setattr__(self, "evidence_ids", _freeze_sequence(self.evidence_ids))
        object.__setattr__(self, "inferred_by", _freeze_sequence(self.inferred_by))
        object.__setattr__(
            self,
            "representative_path",
            None if self.representative_path is None else _freeze_mapping(self.representative_path),
        )

    @property
    def evidence_count(self) -> int:
        """兼容旧契约：保留 claim-count-like 代理值。"""
        return len(self.related_claim_ids)

    @property
    def claim_count(self) -> int:
        """当前 relation-level canonical related-claim 计数。"""
        return len(self.related_claim_ids)


@dataclass(frozen=True)
class PersonCardWithGraph:
    """带图谱关系的人物卡片"""

    person_key: str
    name: str
    aliases: Sequence[str]
    first_seen: str
    last_seen: str
    evidence_count: int
    claim_count: int
    claims: Sequence[Mapping[str, Any]]
    evidences: Sequence[Mapping[str, Any]]
    evidence_ids: Sequence[str]
    category_suggestions: Sequence[Mapping[str, Any]]
    session_memory_count: int
    session_memories: Sequence[Mapping[str, Any]]
    timeline_bucket_count: int
    timeline: Sequence[Mapping[str, Any]]
    answer_contract: RecallAnswerContract

    # 图谱关系
    related_persons: Sequence[PersonRelation]
    graph_overview: Mapping[str, Any]
    conflict_spotlight: Mapping[str, Any]
    graph_stats: Mapping[str, Any]  # 图谱统计

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", _freeze_sequence(self.aliases))
        object.__setattr__(self, "claims", _freeze_sequence(self.claims))
        object.__setattr__(self, "evidences", _freeze_sequence(self.evidences))
        object.__setattr__(self, "evidence_ids", _freeze_sequence(self.evidence_ids))
        object.__setattr__(
            self,
            "category_suggestions",
            _freeze_sequence(self.category_suggestions),
        )
        object.__setattr__(self, "session_memories", _freeze_sequence(self.session_memories))
        object.__setattr__(self, "timeline", _freeze_sequence(self.timeline))
        object.__setattr__(self, "related_persons", tuple(self.related_persons))
        object.__setattr__(self, "graph_overview", _freeze_mapping(self.graph_overview))
        object.__setattr__(self, "conflict_spotlight", _freeze_mapping(self.conflict_spotlight))
        object.__setattr__(self, "graph_stats", _freeze_mapping(self.graph_stats))

    @property
    def mentions_count(self) -> int:
        """兼容旧 surface：保留 mentions_count 读取入口。"""
        return self.evidence_count


class PersonCardGraphBuilder:
    """PersonCard + Graph 构建器

    整合 PersonCard 和 Claim Graph，构建人物关联网络。
    """

    def __init__(self, session: Session) -> None:
        """初始化

        Args:
            session: 数据库会话
        """
        self.session = session

    def build(
        self,
        person_name: str,
        *,
        limit_evidence: int = 50,
        limit_claims: int = 50,
        include_graph: bool = True,
        graph_depth: int = 1,
        include_category_suggestions: bool = False,
        include_session: bool = False,
        include_working: bool = True,
        include_long_term: bool = True,
        track_access: bool = False,
        session_id: str | None = None,
        user_id: str | None = None,
        limit_session_memories: int = 10,
        show_scores: bool = False,
        include_timeline: bool = False,
        timeline_granularity: str = "day",
        timeline_bucket_limit: int = 10,
        now_iso: str | None = None,
        min_confidence: float | None = None,
        claim_type: str | None = None,
        graph_min_confidence: float = 0.70,
        level_budgets: dict[str, float] | None = None,
        limit_neighbor_claims: int = 0,
    ) -> PersonCardWithGraph:
        """构建带图谱关系的人物卡片

        Args:
            person_name: 人物名称或 person_key
            limit_evidence: 最大证据数
            limit_claims: 最大 Claim 数
            include_graph: 是否包含图谱关系

        Returns:
            PersonCardWithGraph
        """
        if graph_depth < 1:
            raise ValueError("graph_depth must be >= 1")

        from openeternal.core.recall.person_card import PersonCardService

        # 1. 构建基础 PersonCard（使用现有 Service，与 recall.py 保持一致）
        svc = PersonCardService.from_session_for_person(
            session=self.session,
            name=person_name,
            min_confidence=min_confidence,
            claim_type=claim_type,
        )
        base_card = svc.build_person_card(
            name=person_name,
            limit_evidence=limit_evidence,
            limit_claims=limit_claims,
            show_scores=show_scores,
            include_category_suggestions=include_category_suggestions,
            include_session=include_session,
            include_working=include_working,
            include_long_term=include_long_term,
            track_access=track_access,
            session_id=session_id,
            user_id=user_id,
            limit_session_memories=limit_session_memories,
            include_timeline=include_timeline,
            timeline_granularity=timeline_granularity,
            timeline_bucket_limit=timeline_bucket_limit,
            now_iso=now_iso,
            level_budgets=level_budgets,
            limit_neighbor_claims=limit_neighbor_claims,
        )

        # 2. 收集用于 graph sidecar 的完整 eligible active recall claim IDs。
        selection = svc.select_person_recall_rows(
            name=person_name,
            include_session=include_session,
            include_working=include_working,
            include_long_term=include_long_term,
        )
        claim_ids = {row.id for row in selection.person_active_claim_rows}

        # 3. 构建图谱关系
        related_persons: list[PersonRelation] = []
        graph_stats = {"total_relations": 0, "implies": 0, "contradicts": 0, "related_to": 0}

        if include_graph and claim_ids:
            related_persons, graph_stats = self._build_person_relations(
                claim_ids,
                base_card.person_key,
                graph_depth=graph_depth,
                min_confidence=graph_min_confidence,
            )
        graph_overview = self._build_graph_overview(related_persons)
        conflict_spotlight = self._build_conflict_spotlight(related_persons)
        # 4. 计算时间统计（从 evidence 中提取）
        first_seen = ""
        last_seen = ""
        evidence_count = base_card.evidence_count
        visible_matched_evidence_rows = selection.visible_evidence_rows
        if visible_matched_evidence_rows:
            captured_times = [
                str(getattr(row, "captured_at", "") or "")
                for row in visible_matched_evidence_rows
                if str(getattr(row, "captured_at", "") or "").strip()
            ]
            if captured_times:
                first_seen = min(captured_times)
                last_seen = max(captured_times)

        return PersonCardWithGraph(
            person_key=base_card.person_key,
            name=base_card.display_name,
            aliases=base_card.aliases,
            first_seen=first_seen,
            last_seen=last_seen,
            evidence_count=evidence_count,
            claim_count=base_card.claim_count,
            claims=base_card.claims,
            evidences=base_card.evidences,
            evidence_ids=[e.get("id", "") for e in base_card.evidences],
            category_suggestions=base_card.category_suggestions,
            session_memory_count=base_card.session_memory_count,
            session_memories=base_card.session_memories,
            timeline_bucket_count=base_card.timeline_bucket_count,
            timeline=base_card.timeline,
            answer_contract=base_card.answer_contract,
            related_persons=related_persons,
            graph_overview=graph_overview,
            conflict_spotlight=conflict_spotlight,
            graph_stats=graph_stats,
        )

    def _build_person_relations(
        self,
        claim_ids: set[str],
        source_person: str,
        *,
        graph_depth: int,
        min_confidence: float = 0.0,
    ) -> tuple[list[PersonRelation], dict[str, int]]:
        """构建人物关系列表

        通过 Claim Graph 推导人物间关系。
        """
        from openeternal.infrastructure.db.graph_store import GraphStore

        graph_store = GraphStore(self.session)
        relations = []
        display_name_map = IdentityStore(self.session).list_person_display_names()
        path_cache: dict[tuple[str, str, int], dict[str, Any] | None] = {}

        # 收集所有相关 Claim 的关系
        relation_map: dict[str, Any] = {}
        for claim_id in claim_ids:
            traversals = graph_store.get_neighbor_traversals(
                claim_id,
                direction="both",
                depth=graph_depth,
                min_confidence=min_confidence,
            )
            for traversal in traversals:
                existing = relation_map.get(traversal.relation.id)
                if existing is None or traversal.distance < existing.distance:
                    relation_map[traversal.relation.id] = traversal
        all_traversals = list(relation_map.values())

        # 按目标人物分组
        person_relations: dict[str, dict[str, Any]] = {}
        for traversal in all_traversals:
            rel = traversal.relation
            for related_claim_id in {rel.source_claim_id, rel.target_claim_id}:
                target_person_refs = self._extract_person_refs_from_claim(
                    related_claim_id,
                    source_person=source_person,
                )
                for target_person_ref in target_person_refs:
                    target_person = target_person_ref.person_key
                    if target_person == source_person:
                        continue

                    aggregate = person_relations.setdefault(
                        target_person,
                        {
                            "claim_ids": set(),
                            "traversals": {},
                            "used_evidence_people_fallback": False,
                        },
                    )
                    aggregate["claim_ids"].add(related_claim_id)
                    aggregate["used_evidence_people_fallback"] = (
                        aggregate["used_evidence_people_fallback"]
                        or target_person_ref.used_evidence_people_fallback
                    )
                    existing = aggregate["traversals"].get(rel.id)
                    if existing is None or traversal.distance < existing.distance:
                        aggregate["traversals"][rel.id] = traversal

        projected_traversals: dict[str, Any] = {}
        for aggregate in person_relations.values():
            for traversal in aggregate["traversals"].values():
                projected_traversals.setdefault(traversal.relation.id, traversal)

        graph_stats = self._calculate_graph_stats(list(projected_traversals.values()))

        # 转换为 PersonRelation
        for target_person, aggregate in person_relations.items():
            stored_traversals = sorted(
                aggregate["traversals"].values(),
                key=lambda traversal: (traversal.distance, traversal.relation.id),
            )
            stored_relations = [traversal.relation for traversal in stored_traversals]

            related_claim_ids = sorted(aggregate["claim_ids"])
            relation_ids = [relation.id for relation in stored_relations]
            graph_distance = (
                min(traversal.distance for traversal in stored_traversals)
                if stored_traversals
                else 1
            )
            is_direct = graph_distance == 1
            nearest_relations = [
                traversal.relation
                for traversal in stored_traversals
                if traversal.distance == graph_distance
            ]
            # Only count evidence from nearest-hop relations to avoid
            # inflating provenance with downstream-hop evidence.
            evidence_ids = sorted(
                {
                    evidence_id
                    for relation in nearest_relations
                    for evidence_id in relation.evidence_ids
                }
            )
            inferred_by = sorted(
                {
                    relation.inferred_by
                    for relation in stored_relations
                    if str(relation.inferred_by).strip()
                }
            )
            used_evidence_people_fallback = bool(aggregate["used_evidence_people_fallback"])
            provenance_evidence_count = len(evidence_ids)
            relation_count = len(stored_relations)
            nearest_relation_types = {relation.relation_type for relation in nearest_relations}
            primary_type = self._select_primary_relation_type(nearest_relation_types)
            representative_confidence = (
                max(relation.confidence for relation in nearest_relations)
                if nearest_relations
                else 0.5
            )
            summary = self._build_relation_summary(
                relation_type=primary_type,
                graph_distance=graph_distance,
                is_direct=is_direct,
                used_evidence_people_fallback=used_evidence_people_fallback,
                relation_count=relation_count,
                provenance_evidence_count=len(evidence_ids),
                inferred_by=inferred_by,
            )
            representative_path = self._select_representative_path(
                graph_store=graph_store,
                source_claim_ids=claim_ids,
                target_claim_ids=related_claim_ids,
                graph_depth=graph_depth,
                path_cache=path_cache,
            )

            display_target_person = display_name_map.get(target_person, target_person)

            relations.append(
                PersonRelation(
                    target_person_key=target_person,
                    target_person=display_target_person,
                    relation_type=primary_type,
                    related_claim_ids=related_claim_ids,
                    relation_ids=relation_ids,
                    evidence_ids=evidence_ids,
                    inferred_by=inferred_by,
                    graph_distance=graph_distance,
                    is_direct=is_direct,
                    used_evidence_people_fallback=used_evidence_people_fallback,
                    provenance_evidence_count=provenance_evidence_count,
                    relation_count=relation_count,
                    summary=summary,
                    confidence=representative_confidence,
                    support_mode="speculative",
                    support_note=GRAPH_RELATION_SUPPORT_NOTE,
                    representative_path=representative_path,
                )
            )

        relations.sort(
            key=lambda relation: (
                relation.graph_distance,
                self._relation_sort_priority(relation.relation_type),
                relation.used_evidence_people_fallback,
                -relation.relation_count,
                -relation.confidence,
                relation.target_person_key,
            )
        )
        return relations, graph_stats

    def _extract_person_refs_from_claim(
        self,
        claim_id: str,
        *,
        source_person: str,
    ) -> list[ClaimPersonRef]:
        """从 Claim 中提取关联的人物 person_key 及其来源。"""
        from openeternal.infrastructure.db.claim_store import ClaimStore
        from openeternal.infrastructure.db.evidence_store import EvidenceStore

        claim_store = ClaimStore(self.session)
        claim = claim_store.get_by_id(claim_id)

        if not claim or str(getattr(claim, "state", "")).strip() != "active":
            return []

        refs: list[ClaimPersonRef] = []

        # 从 entity_key 提取 person 信息（支持 person:xxx 和 person.xxx 两种形式）
        if claim.entity_key.startswith("person:"):
            refs.append(ClaimPersonRef(person_key=claim.entity_key))
        elif claim.entity_key.startswith("person."):
            normalized = "person:" + claim.entity_key.removeprefix("person.")
            if normalized != "person:":
                refs.append(ClaimPersonRef(person_key=normalized))

        if refs:
            return _dedupe_person_refs(refs)

        evidence_store = EvidenceStore(self.session)
        fallback_person_keys: set[str] = set()
        for evidence_id in claim.evidence_ids_list():
            evidence = evidence_store.get_by_id(evidence_id)
            if evidence is None:
                continue
            metadata = evidence.metadata_dict()
            raw_people = metadata.get("people")
            if not isinstance(raw_people, list):
                continue
            for person_key in raw_people:
                norm_key = _normalize_person_key(person_key)
                if norm_key is None or norm_key == source_person:
                    continue
                fallback_person_keys.add(norm_key)

        if len(fallback_person_keys) != 1:
            return []

        refs.append(
            ClaimPersonRef(
                person_key=next(iter(fallback_person_keys)),
                used_evidence_people_fallback=True,
            )
        )

        return _dedupe_person_refs(refs)

    def _select_primary_relation_type(self, relation_types: set[str]) -> str:
        """选择主要关系类型"""
        # 优先级：CONTRADICTS > IMPLIES > RELATED_TO
        if "CONTRADICTS" in relation_types:
            return "CONTRADICTS"
        if "IMPLIES" in relation_types:
            return "IMPLIES"
        return "RELATED_TO"

    @staticmethod
    def _relation_sort_priority(relation_type: str) -> int:
        priorities = {
            "CONTRADICTS": 0,
            "IMPLIES": 1,
            "RELATED_TO": 2,
        }
        return priorities.get(relation_type, 99)

    @staticmethod
    def _build_relation_summary(
        *,
        relation_type: str,
        graph_distance: int,
        is_direct: bool,
        used_evidence_people_fallback: bool,
        relation_count: int,
        provenance_evidence_count: int,
        inferred_by: list[str],
    ) -> str:
        inferred_by_text = ", ".join(inferred_by) if inferred_by else "unknown"
        return (
            f"nearest {relation_type} relation at distance {graph_distance}; "
            f"direct: {str(is_direct).lower()}; "
            f"evidence_people_fallback: {str(used_evidence_people_fallback).lower()}; "
            f"{relation_count} stored relation(s); "
            f"{provenance_evidence_count} provenance evidence item(s); "
            f"inferred_by: {inferred_by_text}"
        )

    def _calculate_graph_stats(self, traversals: list[Any]) -> dict[str, int]:
        """计算图谱统计信息。

        graph_overview 统计的是 related-person buckets；graph_stats 则统计
        deduped stored relations，自身需要与 relation_ids / relation_count 对齐。
        """
        stats = {
            "total_relations": len(traversals),
            "implies": sum(
                1 for traversal in traversals if traversal.relation.relation_type == "IMPLIES"
            ),
            "contradicts": sum(
                1 for traversal in traversals if traversal.relation.relation_type == "CONTRADICTS"
            ),
            "related_to": sum(
                1 for traversal in traversals if traversal.relation.relation_type == "RELATED_TO"
            ),
        }
        return stats

    @staticmethod
    def _build_graph_overview(relations: list[PersonRelation]) -> dict[str, Any]:
        return {
            "related_person_count": len(relations),
            "direct_relation_count": sum(1 for relation in relations if relation.is_direct),
            "fallback_relation_count": sum(
                1 for relation in relations if relation.used_evidence_people_fallback
            ),
            "top_related_person_keys": [relation.target_person_key for relation in relations[:3]],
        }

    @staticmethod
    def _build_conflict_spotlight(relations: list[PersonRelation]) -> dict[str, Any]:
        conflicts = [relation for relation in relations if relation.relation_type == "CONTRADICTS"]
        return {
            "conflict_person_count": len(conflicts),
            "top_conflicting_person_keys": [
                relation.target_person_key for relation in conflicts[:3]
            ],
            "top_conflicts": [
                {
                    "person_key": relation.target_person_key,
                    "name": relation.target_person,
                    "relation": relation.relation_type,
                    "confidence": relation.confidence,
                    "claim_count": relation.claim_count,
                    "evidence_count": relation.evidence_count,
                    "related_claim_ids": relation.related_claim_ids,
                    "relation_ids": relation.relation_ids,
                    "evidence_ids": relation.evidence_ids,
                    "inferred_by": relation.inferred_by,
                    "graph_distance": relation.graph_distance,
                    "is_direct": relation.is_direct,
                    "used_evidence_people_fallback": relation.used_evidence_people_fallback,
                    "provenance_evidence_count": relation.provenance_evidence_count,
                    "relation_count": relation.relation_count,
                    "summary": relation.summary,
                    "support_mode": relation.support_mode,
                    "support_note": relation.support_note,
                    "representative_path": relation.representative_path,
                }
                for relation in conflicts[:3]
            ],
        }

    @staticmethod
    def _representative_path_sort_key(path: dict[str, Any]) -> tuple[int, float, tuple[str, ...]]:
        return (
            int(path.get("hop_count") or 0),
            -float(path.get("path_confidence") or 0.0),
            tuple(str(node_id) for node_id in path.get("node_path") or []),
        )

    def _select_representative_path(
        self,
        *,
        graph_store: Any,
        source_claim_ids: set[str],
        target_claim_ids: list[str],
        graph_depth: int,
        path_cache: dict[tuple[str, str, int], dict[str, Any] | None],
    ) -> dict[str, Any] | None:
        best_path: dict[str, Any] | None = None
        best_key: tuple[int, float, tuple[str, ...]] | None = None

        for source_claim_id in sorted(source_claim_ids):
            for target_claim_id in target_claim_ids:
                if source_claim_id == target_claim_id:
                    continue
                cache_key = (source_claim_id, target_claim_id, graph_depth)
                if cache_key not in path_cache:
                    paths = graph_store.explain_paths(
                        source_claim_id,
                        target_claim_id,
                        max_depth=graph_depth,
                        max_paths=1,
                    )
                    path_cache[cache_key] = (
                        self._normalize_representative_path(paths[0]) if paths else None
                    )
                candidate = path_cache[cache_key]
                if candidate is None:
                    continue
                candidate_key = self._representative_path_sort_key(candidate)
                if best_key is None or candidate_key < best_key:
                    best_key = candidate_key
                    best_path = candidate

        return best_path

    @staticmethod
    def _normalize_representative_path(path: dict[str, Any]) -> dict[str, Any]:
        node_path = [str(node_id) for node_id in path.get("node_path") or []]
        source_claim_id = node_path[0] if node_path else ""
        target_claim_id = node_path[-1] if node_path else ""
        return {
            "source_claim_id": source_claim_id,
            "target_claim_id": target_claim_id,
            "hop_count": int(path.get("hop_count") or 0),
            "path_confidence": float(path.get("path_confidence") or 0.0),
            "node_path": node_path,
            "relation_path": [str(value) for value in path.get("relation_path") or []],
            "relation_ids": [str(value) for value in path.get("relation_ids") or []],
            "steps": [
                {
                    "hop": int(step.get("hop") or 0),
                    "from_claim_id": str(step.get("from_claim_id") or ""),
                    "to_claim_id": str(step.get("to_claim_id") or ""),
                    "relation_id": str(((step.get("relation") or {}).get("id")) or ""),
                    "relation_type": str(((step.get("relation") or {}).get("relation_type")) or ""),
                    "traversal_direction": str(step.get("traversal_direction") or ""),
                }
                for step in path.get("steps") or []
            ],
            "summary": str(path.get("summary") or ""),
        }


def _relation_to_dict(relation: PersonRelation) -> dict[str, Any]:
    return {
        "person_key": relation.target_person_key,
        "name": relation.target_person,
        "relation": relation.relation_type,
        "confidence": relation.confidence,
        "claim_count": relation.claim_count,
        "evidence_count": relation.evidence_count,
        "related_claim_ids": _thaw_jsonable(relation.related_claim_ids),
        "relation_ids": _thaw_jsonable(relation.relation_ids),
        "evidence_ids": _thaw_jsonable(relation.evidence_ids),
        "inferred_by": _thaw_jsonable(relation.inferred_by),
        "graph_distance": relation.graph_distance,
        "is_direct": relation.is_direct,
        "used_evidence_people_fallback": relation.used_evidence_people_fallback,
        "provenance_evidence_count": relation.provenance_evidence_count,
        "relation_count": relation.relation_count,
        "summary": relation.summary,
        "support_mode": relation.support_mode,
        "support_note": relation.support_note,
        "representative_path": _thaw_jsonable(relation.representative_path),
    }


def person_card_to_dict(card: PersonCardWithGraph) -> dict:
    """转换为字典格式"""
    return {
        "person_key": card.person_key,
        "name": card.name,
        "aliases": _thaw_jsonable(card.aliases),
        "first_seen": card.first_seen,
        "last_seen": card.last_seen,
        "mentions_count": card.evidence_count,
        "claim_count": card.claim_count,
        "claims_count": len(card.claims),
        "claims": _thaw_jsonable(card.claims),
        "evidence_count": card.evidence_count,
        "evidences": _thaw_jsonable(card.evidences),
        "evidence_ids": _thaw_jsonable(card.evidence_ids),
        "category_suggestions": _thaw_jsonable(card.category_suggestions),
        "session_memory_count": card.session_memory_count,
        "session_memories": _thaw_jsonable(card.session_memories),
        "timeline_bucket_count": card.timeline_bucket_count,
        "timeline": _thaw_jsonable(card.timeline),
        "answer_contract": card.answer_contract.to_dict(),
        "graph_overview": _thaw_jsonable(card.graph_overview),
        "conflict_spotlight": _thaw_jsonable(card.conflict_spotlight),
        "related_persons": [_relation_to_dict(r) for r in card.related_persons],
        "graph_stats": _thaw_jsonable(card.graph_stats),
    }


def person_card_to_markdown(card: PersonCardWithGraph) -> str:
    """转换为 Markdown 格式"""
    reason_codes = ", ".join(card.answer_contract.reason_codes) or "none"

    lines = [
        f"# {card.name}",
        "",
        f"**Person Key**: {card.person_key}",
        f"**别名**: {', '.join(card.aliases) if card.aliases else '无'}",
        f"**首次提及**: {card.first_seen}",
        f"**最后提及**: {card.last_seen}",
        f"**提及次数**: {card.evidence_count}",
        f"**记忆条目（总支持）**: {card.claim_count}",
        f"**记忆条目（当前展示窗口）**: {len(card.claims)}",
        f"**Session Context**: {card.session_memory_count}",
        f"**Timeline Buckets**: {card.timeline_bucket_count}",
        "",
        "## Answer Contract",
        "",
        f"- mode: {card.answer_contract.mode}",
        f"- reason_codes: {reason_codes}",
        f"- conflict_detected: {str(card.answer_contract.conflict_detected).lower()}",
    ]
    if card.answer_contract.conflict_receipt is not None:
        receipt = card.answer_contract.conflict_receipt
        grounded = receipt.get("grounded_claim_id", "")
        counterparty = receipt.get("counterparty_claim_id", "")
        relation_ids = receipt.get("relation_ids", [])
        lines.append(
            f"- conflict_receipt: {grounded} vs {counterparty} via {', '.join(relation_ids)}"  # type: ignore[arg-type]
        )
        counterparty_claim: dict[str, Any] = receipt.get("counterparty_claim") or {}  # type: ignore[assignment]
        counterparty_content = str(counterparty_claim.get("content") or "").strip()
        if counterparty_content:
            lines.append(f"- conflict_counterparty_claim: {counterparty_content}")
    lines.extend(["", "## Session Context", ""])

    if card.session_memories:
        for memory in card.session_memories[:5]:
            mem_type = memory.get("memory_type", "unknown")
            content = memory.get("content", "")
            lines.append(f"- [{mem_type}] {content}")
    else:
        lines.append("暂无 session context")

    lines.extend(["", "## Timeline", ""])

    if card.timeline:
        for bucket in card.timeline:
            highlights = bucket.get("claim_highlights") or []
            highlight_text = "; ".join(highlights) if highlights else "no claim highlights"
            bucket_name = bucket.get("bucket", "")
            evidence_count = bucket.get("evidence_count", 0)
            claim_ids = bucket.get("claim_ids", [])
            session_count = bucket.get("session_memory_count", 0)
            lines.append(
                f"- {bucket_name} "
                f"(evidence: {evidence_count}, "
                f"claims: {len(claim_ids)}, "
                f"session: {session_count}) "
                f"{highlight_text}"
            )
    else:
        lines.append("暂无时间线组织结果")

    lines.extend(["", "## Category Suggestions", ""])

    if card.category_suggestions:
        for suggestion in card.category_suggestions:
            label = suggestion.get("label", "")
            cat_type = suggestion.get("category_type", "")
            entity_key = suggestion.get("entity_key", "")
            claim_count = suggestion.get("support_claim_count", 0)
            evidence_count = suggestion.get("support_evidence_count", 0)
            reason = suggestion.get("reason", "")
            lines.append(
                f"- {label} [{cat_type}] "
                f"({entity_key}; claims: {claim_count}, "
                f"evidence: {evidence_count}) "
                f"{reason}"
            )
    else:
        lines.append("暂无分类建议")

    lines.extend(["", "## 关联人物（推测性图关系）", ""])

    if card.related_persons:
        for rel in card.related_persons[:10]:
            inferred_by = ", ".join(rel.inferred_by) if rel.inferred_by else "unknown"
            lines.append(
                f"- **{rel.target_person}** [{rel.target_person_key}] "
                f"({rel.relation_type}, distance: {rel.graph_distance}, "
                f"direct: {str(rel.is_direct).lower()}, "
                f"fallback: {str(rel.used_evidence_people_fallback).lower()}, "
                f"置信度: {rel.confidence:.2f}; "
                f"claims: {rel.claim_count}, "
                f"stored relations: {len(rel.relation_ids)}, "
                f"provenance evidence: {rel.provenance_evidence_count}, "
                f"inferred_by: {inferred_by}; "
                f"support_mode: {rel.support_mode})"
            )
            lines.append(f"  - summary: {rel.summary}")
            lines.append(
                "  - claim_ids: "
                f"{', '.join(rel.related_claim_ids) if rel.related_claim_ids else 'none'}"
            )
            representative_path = rel.representative_path or {}
            node_path = representative_path.get("node_path") or []
            if node_path:
                lines.append(f"  - representative_path: {' -> '.join(node_path)}")
    else:
        lines.append("暂无关联人物")

    top_conflicting_people = (
        ", ".join(card.conflict_spotlight.get("top_conflicting_person_keys", [])) or "none"
    )
    lines.extend(
        [
            "",
            "## 冲突聚焦",
            "",
            f"- 冲突人物数: {card.conflict_spotlight.get('conflict_person_count', 0)}",
            f"- Top Conflicting Persons: {top_conflicting_people}",
            "",
        ]
    )

    top_conflicts = card.conflict_spotlight.get("top_conflicts") or []
    if top_conflicts:
        for conflict in top_conflicts:
            inferred_by = ", ".join(conflict.get("inferred_by") or []) or "unknown"
            name = conflict.get("name", "")
            person_key = conflict.get("person_key", "")
            relation = conflict.get("relation", "")
            distance = conflict.get("graph_distance", "?")
            is_direct = str(conflict.get("is_direct", False)).lower()
            used_fallback = str(conflict.get("used_evidence_people_fallback", False)).lower()
            confidence = conflict.get("confidence", 0.0)
            claim_count = conflict.get("claim_count", 0)
            relation_count = conflict.get("relation_count", 0)
            provenance_count = conflict.get("provenance_evidence_count", 0)
            support_mode = conflict.get("support_mode", "")
            summary_text = conflict.get("summary", "")
            lines.append(
                f"- **{name}** [{person_key}] "
                f"({relation}, distance: {distance}, "
                f"direct: {is_direct}, "
                f"fallback: {used_fallback}, "
                f"置信度: {confidence:.2f}; "
                f"claims: {claim_count}, "
                f"stored relations: {relation_count}, "
                f"provenance evidence: {provenance_count}, "
                f"inferred_by: {inferred_by}; "
                f"support_mode: {support_mode})"
            )
            lines.append(f"  - summary: {summary_text}")
            lines.append(
                f"  - claim_ids: {', '.join(conflict.get('related_claim_ids') or []) or 'none'}"
            )
            representative_path = conflict.get("representative_path") or {}
            node_path = representative_path.get("node_path") or []
            if node_path:
                lines.append(f"  - representative_path: {' -> '.join(node_path)}")
    else:
        lines.append("暂无冲突聚焦结果")

    lines.extend(
        [
            "",
            "## 图谱概览",
            "",
            f"- 关联人物数: {card.graph_overview.get('related_person_count', 0)}",
            f"- 直接关系数: {card.graph_overview.get('direct_relation_count', 0)}",
            f"- fallback 关系数: {card.graph_overview.get('fallback_relation_count', 0)}",
            (
                "- Top Related Persons: "
                f"{', '.join(card.graph_overview.get('top_related_person_keys', [])) or 'none'}"
            ),
            "",
            "## 图谱统计",
            "",
            f"- 总关系数: {card.graph_stats.get('total_relations', 0)}",
            f"- 正向关联 (IMPLIES): {card.graph_stats.get('implies', 0)}",
            f"- 矛盾 (CONTRADICTS): {card.graph_stats.get('contradicts', 0)}",
            f"- 相关 (RELATED_TO): {card.graph_stats.get('related_to', 0)}",
        ]
    )

    return "\n".join(lines)


def _normalize_person_key(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("person:"):
        return text
    if text.startswith("person."):
        suffix = text.removeprefix("person.").strip()
        if suffix:
            return f"person:{suffix}"
    return None


def _dedupe_person_refs(values: list[ClaimPersonRef]) -> list[ClaimPersonRef]:
    deduped: dict[str, ClaimPersonRef] = {}
    for value in values:
        existing = deduped.get(value.person_key)
        if existing is None:
            deduped[value.person_key] = value
            continue
        deduped[value.person_key] = ClaimPersonRef(
            person_key=value.person_key,
            used_evidence_people_fallback=(
                existing.used_evidence_people_fallback or value.used_evidence_people_fallback
            ),
        )
    return list(deduped.values())


def _freeze_sequence(values: Sequence[Any]) -> tuple[Any, ...]:
    return tuple(_freeze_jsonable(value) for value in values)


def _freeze_mapping(values: Mapping[str, Any]) -> Mapping[str, Any]:
    return FrozenDict({key: _freeze_jsonable(value) for key, value in values.items()})


def _freeze_jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _freeze_mapping(value)
    if isinstance(value, tuple):
        return tuple(_freeze_jsonable(item) for item in value)
    if isinstance(value, list):
        return tuple(_freeze_jsonable(item) for item in value)
    return value


def _thaw_jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_jsonable(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# Backward-compatible shim — tests still reference PersonGraphVisualizer
# ---------------------------------------------------------------------------
class PersonGraphVisualizer:
    """Deprecated: use person_card_to_dict/person_card_to_markdown directly."""

    to_dict = staticmethod(person_card_to_dict)
    to_markdown = staticmethod(person_card_to_markdown)
    _relation_to_dict = staticmethod(_relation_to_dict)
