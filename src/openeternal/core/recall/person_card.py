from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, cast

from cachetools import TTLCache

from openeternal.core.memory.multi_level import (
    MemoryLevelManager,
    MultiLevelRetriever,
)
from openeternal.core.recall.answer_contract import (
    RecallAnswerContract,
)
from openeternal.core.recall.card_helpers import (
    budget_select_by_level,
    build_category_suggestions,
    build_timeline,
    claim_is_relevant,
    claim_payload,
    claim_sort_key,
    evidence_payload,
    get_attr,
    is_active_claim_state,
    is_person_entity_key,
    parse_json_list,
    row_mentions_person,
    strip_rerank_fields,
)
from openeternal.core.recall.memory_tracking import MemoryTrackingService
from openeternal.core.recall.recall_card_builder import RecallCardBuilder
from openeternal.core.recall.reranker import RuleBasedReranker
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.graph_store import GraphStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.memory_store import SessionMemoryStore
from openeternal.interfaces.errors import NotFoundError

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


@dataclass(frozen=True)
class PersonCard:
    person_key: str
    display_name: str
    aliases: list[str]
    evidence_count: int
    claim_count: int
    evidences: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    answer_contract: RecallAnswerContract
    category_suggestions: list[dict[str, Any]] = field(default_factory=list)
    session_memory_count: int = 0
    session_memories: list[dict[str, Any]] = field(default_factory=list)
    timeline_bucket_count: int = 0
    timeline: list[dict[str, Any]] = field(default_factory=list)
    memory_audit: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if payload.get("memory_audit") is None:
            payload.pop("memory_audit", None)
        return payload


# ---------------------------------------------------------------------------
# Per-entry TTL cache for PersonCard data (cachetools.TTLCache)
# ---------------------------------------------------------------------------

_TTL_SECONDS: int = 300  # 5 minutes
_MAX_SIZE: int = 256

_lock = threading.Lock()
_cache: TTLCache[str, PersonCard] = TTLCache(maxsize=_MAX_SIZE, ttl=_TTL_SECONDS)


def _cache_key(
    person_key: str,
    *,
    min_confidence: float | None = None,
    claim_type: str | None = None,
    **kwargs: Any,
) -> str:
    """Build a deterministic cache key from person_key and relevant params."""
    stable_parts = [person_key]
    if min_confidence is not None:
        stable_parts.append(f"mc={min_confidence}")
    if claim_type is not None:
        stable_parts.append(f"ct={claim_type}")
    stable_parts.extend(
        [
            str(kwargs.get("max_claims", "")),
            str(kwargs.get("include_session", "")),
            str(kwargs.get("limit_neighbor_claims", "")),
            str(kwargs.get("include_timeline", "")),
            str(kwargs.get("timeline_granularity", "")),
        ]
    )
    return "|".join(stable_parts)


def get_cached_person_card(cache_key: str) -> PersonCard | None:
    """Return cached PersonCard if valid, else None."""
    with _lock:
        return cast("PersonCard | None", _cache.get(cache_key))


def put_person_card_cache(cache_key: str, card: PersonCard) -> None:
    """Store a PersonCard in the cache."""
    with _lock:
        _cache[cache_key] = card


def invalidate_person_card_cache(person_key: str | None = None) -> int:
    """Invalidate cached PersonCard entries."""
    with _lock:
        if person_key is None:
            count = len(_cache)
            _cache.clear()
            return count
        keys = [k for k in list(_cache) if k.startswith(person_key + "|")]
        for k in keys:
            del _cache[k]
    return len(keys)


@dataclass(frozen=True)
class PersonRecallSelection:
    person_key: str
    aliases: list[str]
    matched_evidence_rows: list[Any]
    visible_evidence_rows: list[Any]
    relevant_claim_rows: list[Any]
    active_claim_rows: list[Any]
    person_active_claim_rows: list[Any]


@dataclass(frozen=True)
class SessionMemorySelection:
    visible_memories: list[dict[str, Any]]
    timeline_memories: list[dict[str, Any]]
    total_count: int


def resolve_person_key(name: str, *, alias_map: dict[str, list[str]]) -> str | None:
    n = (name or "").strip()
    if not n:
        return None

    if n.startswith("person:"):
        return n

    if n in alias_map:
        return n

    for person_key, aliases in alias_map.items():
        if n in aliases:
            return person_key

    # Fallback: try "person:{name}" as a person_key (e.g. "self" -> "person:self")
    candidate = f"person:{n}"
    if candidate in alias_map:
        return candidate

    return None


def _filter_by_allowed_levels(rows: list[Any], allowed_levels: set[str]) -> list[Any]:
    """Filter ORM rows to only include those in the allowed memory levels."""
    return [row for row in rows if str(getattr(row, "memory_level", "") or "") in allowed_levels]


class PersonCardService:
    def __init__(
        self,
        *,
        evidence_rows: list[Any],
        claim_rows: list[Any],
        alias_map: dict[str, list[str]] | None = None,
        display_name_map: dict[str, str] | None = None,
        claim_store: ClaimStore | None = None,
        graph_store: GraphStore | None = None,
        session_memory_store: SessionMemoryStore | None = None,
        memory_manager: MemoryLevelManager | None = None,
        memory_tracking: MemoryTrackingService | None = None,
    ) -> None:
        self._evidence_rows = evidence_rows
        self._claim_rows = claim_rows
        self._alias_map = alias_map or {}
        self._display_name_map = display_name_map or {}
        self._claim_store = claim_store
        self._graph_store = graph_store
        self._session_memory_store = session_memory_store
        self._memory_manager = memory_manager or MemoryLevelManager()
        self._memory_tracking = memory_tracking or MemoryTrackingService(
            claim_store=claim_store,
            session_memory_store=session_memory_store,
            memory_manager=self._memory_manager,
        )

    @classmethod
    def from_session(
        cls,
        *,
        session: Session,
        evidence_rows: list[Any],
        claim_rows: list[Any],
    ) -> PersonCardService:
        identity_store = IdentityStore(session)
        alias_map = identity_store.list_alias_map()
        display_name_map = identity_store.list_person_display_names()
        return cls(
            evidence_rows=evidence_rows,
            claim_rows=claim_rows,
            alias_map=alias_map,
            display_name_map=display_name_map,
            claim_store=ClaimStore(session),
            graph_store=GraphStore(session),
            session_memory_store=SessionMemoryStore(session),
        )

    @classmethod
    def from_session_for_person(
        cls,
        *,
        session: Session,
        name: str,
        min_confidence: float | None = None,
        claim_type: str | None = None,
    ) -> PersonCardService:
        identity_store = IdentityStore(session)
        alias_map = identity_store.list_alias_map()
        display_name_map = identity_store.list_person_display_names()
        person_key = resolve_person_key(name, alias_map=alias_map)

        claim_store = ClaimStore(session)
        graph_store = GraphStore(session)
        session_memory_store = SessionMemoryStore(session)
        evidence_rows: list[Any] = []
        claim_rows: list[Any] = []
        if person_key is not None:
            evidence_rows = EvidenceStore(session).list_for_person(person_key=person_key)
            claim_rows = claim_store.list_for_person_recall(
                person_key=person_key,
                evidence_ids={str(row.id) for row in evidence_rows},
            )

        if min_confidence is not None:
            claim_rows = [
                row
                for row in claim_rows
                if float(getattr(row, "confidence", 0) or 0) >= min_confidence
            ]
        if claim_type is not None:
            claim_rows = [
                row for row in claim_rows if str(getattr(row, "claim_type", "") or "") == claim_type
            ]

        return cls(
            evidence_rows=evidence_rows,
            claim_rows=claim_rows,
            alias_map=alias_map,
            display_name_map=display_name_map,
            claim_store=claim_store,
            graph_store=graph_store,
            session_memory_store=session_memory_store,
        )

    def build_person_card(
        self,
        *,
        name: str,
        limit_evidence: int = 50,
        limit_claims: int = 50,
        show_scores: bool = False,
        include_category_suggestions: bool = False,
        include_session: bool = False,
        include_working: bool = True,
        include_long_term: bool = True,
        track_access: bool = False,
        session_id: str | None = None,
        user_id: str | None = None,
        limit_session_memories: int = 10,
        include_timeline: bool = False,
        timeline_granularity: str = "day",
        timeline_bucket_limit: int = 10,
        include_memory_audit: bool = False,
        now_iso: str | None = None,
        level_budgets: dict[str, float] | None = None,
        limit_neighbor_claims: int = 0,
    ) -> PersonCard:
        # --- Cache check (skip for side-effecting or diagnostic queries) ---
        use_cache = not track_access and not include_memory_audit and not show_scores
        cache_key_str = _cache_key(
            name,
            max_claims=limit_claims,
            include_session=include_session,
            limit_neighbor_claims=limit_neighbor_claims,
            include_timeline=include_timeline,
            timeline_granularity=timeline_granularity,
            min_confidence=None,
            claim_type=None,
        )
        if use_cache:
            cached = get_cached_person_card(cache_key_str)
            if cached is not None:
                return cached

        selection = self.select_person_recall_rows(
            name=name,
            include_session=include_session,
            include_working=include_working,
            include_long_term=include_long_term,
        )
        person_key = selection.person_key
        aliases = selection.aliases
        reranker = RuleBasedReranker.from_env()
        allowed_levels = {
            level
            for level, enabled in (
                ("session", include_session),
                ("working", include_working),
                ("long_term", include_long_term),
            )
            if enabled
        }
        matched_evidence_rows = selection.matched_evidence_rows
        visible_evidence_rows = selection.visible_evidence_rows
        visible_evidence_ids = {row.id for row in visible_evidence_rows}
        matched_evidence = [evidence_payload(row) for row in visible_evidence_rows]
        matched_evidence.sort(key=lambda x: x.get("captured_at") or "", reverse=True)
        relevant_claim_rows = selection.relevant_claim_rows
        active_claim_rows = selection.active_claim_rows
        person_active_claim_rows = selection.person_active_claim_rows
        claim_rows_by_id = {row.id: row for row in active_claim_rows}

        # Person-keyed claims for main card display, count, audit, answer contract.
        matched_claims = [claim_payload(row) for row in person_active_claim_rows]
        matched_claims = reranker.rerank(query=name, candidates=matched_claims)
        matched_claims.sort(key=claim_sort_key, reverse=True)

        if level_budgets:
            visible_claims = budget_select_by_level(matched_claims, limit_claims, level_budgets)
        else:
            visible_claims = matched_claims[:limit_claims]
        visible_claims = self._memory_tracking.record_recall_accesses(
            visible_claims,
            claim_rows_by_id,
            track_access=track_access,
            allowed_levels=allowed_levels,
            now_iso=now_iso,
        )
        memory_audit = self._memory_tracking.build_memory_audit(
            claims=visible_claims,
            claim_rows_by_id=claim_rows_by_id,
            include_memory_audit=include_memory_audit,
            now_iso=now_iso,
        )
        active_claim_rows = _filter_by_allowed_levels(active_claim_rows, allowed_levels)
        person_active_claim_rows = _filter_by_allowed_levels(
            person_active_claim_rows, allowed_levels
        )

        # Fallback: when person-keyed claims are empty after filtering,
        # use evidence-linked claims for card display.
        card_claim_rows = (
            person_active_claim_rows if person_active_claim_rows else active_claim_rows
        )
        if not person_active_claim_rows and active_claim_rows:
            fallback_claims = [claim_payload(row) for row in active_claim_rows]
            fallback_claims = reranker.rerank(query=name, candidates=fallback_claims)
            fallback_claims.sort(key=claim_sort_key, reverse=True)
            visible_claims = fallback_claims[:limit_claims]

        # 1-hop neighbor expansion: append claims from graph neighbors
        # with a separate budget to avoid crowding out person's own claims.
        if limit_neighbor_claims > 0 and self._graph_store and person_active_claim_rows:
            visible_claims = self._expand_neighbor_claims(
                visible_claims=visible_claims,
                person_claim_rows=person_active_claim_rows,
                claim_rows_by_id=claim_rows_by_id,
                reranker=reranker,
                query=name,
                limit=limit_neighbor_claims,
            )

        # Suggestions and timeline include all active claims (including
        # topic/project evidence-overlap) for richer category coverage.
        all_active_claims = [claim_payload(row) for row in active_claim_rows]
        session_memory_selection = self._memory_tracking.load_session_memories(
            include_session=include_session,
            session_id=session_id,
            user_id=user_id,
            limit=limit_session_memories,
            now_iso=now_iso,
        )
        session_memories = session_memory_selection.visible_memories
        session_memory_count = session_memory_selection.total_count

        answer_contract = RecallCardBuilder.build_answer_contract(
            relevant_claim_rows=relevant_claim_rows,
            active_claim_rows=person_active_claim_rows,
            matched_evidence_rows=matched_evidence_rows,
            visible_evidence_ids=visible_evidence_ids,
            graph_store=self._graph_store,
            fallback_active_claim_rows=active_claim_rows,
        )
        category_suggestions = build_category_suggestions(
            claims=all_active_claims,
            visible_evidence_ids=visible_evidence_ids,
            include_category_suggestions=include_category_suggestions,
        )
        timeline = build_timeline(
            evidence_rows=visible_evidence_rows,
            claims=all_active_claims,
            session_memories=session_memory_selection.timeline_memories,
            include_timeline=include_timeline,
            granularity=timeline_granularity,
            bucket_limit=timeline_bucket_limit,
        )

        if not show_scores:
            visible_claims = [strip_rerank_fields(claim) for claim in visible_claims]

        display_name = self._display_name_map.get(person_key) or name
        card = PersonCard(
            person_key=person_key,
            display_name=display_name,
            aliases=aliases,
            evidence_count=len(matched_evidence),
            claim_count=len(card_claim_rows),
            evidences=matched_evidence[:limit_evidence],
            claims=visible_claims,
            answer_contract=answer_contract,
            category_suggestions=category_suggestions,
            session_memory_count=session_memory_count,
            session_memories=session_memories,
            timeline_bucket_count=len(timeline),
            timeline=timeline,
            memory_audit=memory_audit,
        )

        # --- Store in cache ---
        if use_cache:
            put_person_card_cache(cache_key_str, card)

        return card

    def select_person_recall_rows(
        self,
        *,
        name: str,
        include_session: bool = False,
        include_working: bool = True,
        include_long_term: bool = True,
    ) -> PersonRecallSelection:
        person_key = resolve_person_key(name, alias_map=self._alias_map)
        if person_key is None:
            raise NotFoundError(
                f"person not found in aliases map: name={name}\n\n"
                f"To fix this:\n"
                "1. Import aliases into DB with:\n"
                "   openeternal identity import-aliases --path <aliases.json>\n"
                "2. Or use direct person_key format: --name person:mother\n\n"
                "Expected alias in person_alias table or a direct person_key like 'person:mother'"
            )

        retriever = MultiLevelRetriever(
            include_session=include_session,
            include_working=include_working,
            include_long_term=include_long_term,
        )
        matched_evidence_rows = [
            row for row in self._evidence_rows if row_mentions_person(row, person_key)
        ]
        matched_evidence_ids = {row.id for row in matched_evidence_rows}
        evidence_metadata_by_id = {row.id: row.metadata_dict() for row in matched_evidence_rows}
        visible_evidence_rows = [
            row for row in matched_evidence_rows if not bool(getattr(row, "is_deleted", False))
        ]
        relevant_claim_rows = [
            row
            for row in self._claim_rows
            if claim_is_relevant(
                row,
                person_key=person_key,
                matched_evidence_ids=matched_evidence_ids,
                evidence_metadata_by_id=evidence_metadata_by_id,
            )
        ]
        active_claim_rows = [
            row for row in relevant_claim_rows if is_active_claim_state(getattr(row, "state", None))
        ]
        active_claim_rows = retriever.filter_by_level(active_claim_rows)
        person_active_claim_rows = [
            row
            for row in active_claim_rows
            if is_person_entity_key(getattr(row, "entity_key", None))
        ]
        return PersonRecallSelection(
            person_key=person_key,
            aliases=self._alias_map.get(person_key, []),
            matched_evidence_rows=matched_evidence_rows,
            visible_evidence_rows=visible_evidence_rows,
            relevant_claim_rows=relevant_claim_rows,
            active_claim_rows=active_claim_rows,
            person_active_claim_rows=person_active_claim_rows,
        )

    def _expand_neighbor_claims(
        self,
        *,
        visible_claims: list[dict[str, Any]],
        person_claim_rows: list[Any],
        claim_rows_by_id: dict[str, Any],
        reranker: RuleBasedReranker,
        query: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        """Append 1-hop graph neighbor claims to the visible claim list.

        Neighbor claims are tagged with ``_source: "neighbor"`` to distinguish
        them from person's own claims.
        """
        if not self._graph_store or not self._claim_store:
            return visible_claims

        person_claim_ids = {row.id for row in person_claim_rows}
        existing_ids = person_claim_ids | {c.get("id") for c in visible_claims}

        # Collect 1-hop neighbor claim IDs from all person claims in one query.
        # Cap candidate pool globally to avoid O(N) graph traversal on
        # dense graphs while still exploring all person claims fairly.
        max_candidates = max(limit * 3, 30)
        relations = self._graph_store.get_neighbors_batch(
            person_claim_ids,
            direction="both",
        )
        neighbor_ids: set[str] = set()
        for rel in relations:
            for nid in (rel.source_claim_id, rel.target_claim_id):
                if nid not in existing_ids and nid not in neighbor_ids:
                    neighbor_ids.add(nid)
            if len(neighbor_ids) >= max_candidates:
                break

        if not neighbor_ids:
            return visible_claims

        # Batch-fetch all neighbor claim rows in one query, then filter to active state.
        all_neighbor_rows = self._claim_store.get_by_ids(sorted(neighbor_ids))
        neighbor_rows = [
            row for row in all_neighbor_rows if is_active_claim_state(getattr(row, "state", None))
        ]

        if not neighbor_rows:
            return visible_claims

        # Build payloads tagged as neighbor, rerank, truncate.
        neighbor_payloads = []
        for row in neighbor_rows:
            payload = claim_payload(row)
            payload["_source"] = "neighbor"
            neighbor_payloads.append(payload)

        neighbor_payloads = reranker.rerank(query=query, candidates=neighbor_payloads)
        neighbor_payloads.sort(key=claim_sort_key, reverse=True)
        return visible_claims + neighbor_payloads[:limit]

    def build_period_summary(
        self,
        *,
        name: str,
        since: str | None = None,
        until: str | None = None,
        limit_claims: int = 200,
    ) -> dict[str, Any]:
        """Build an evidence-backed period summary for a person.

        Returns a dict with aggregated timeline data, claim highlights,
        and source references. The summary is read-only and does not
        modify any stored state.
        """
        card = self.build_person_card(
            name=name,
            limit_claims=limit_claims,
            include_timeline=True,
            timeline_granularity="month",
            timeline_bucket_limit=50,
            track_access=False,
        )

        timeline = card.timeline
        if since:
            timeline = [b for b in timeline if (b.get("bucket") or "") >= since[:7]]
        if until:
            timeline = [b for b in timeline if (b.get("bucket") or "") <= until[:7]]

        all_evidence_ids: list[str] = []
        all_claim_ids: list[str] = []
        all_highlights: list[str] = []
        for bucket in timeline:
            all_evidence_ids.extend(bucket.get("evidence_ids", []))
            all_claim_ids.extend(bucket.get("claim_ids", []))
            for h in bucket.get("claim_highlights", []):
                if h not in all_highlights:
                    all_highlights.append(h)

        first_captured = None
        last_captured = None
        for bucket in timeline:
            fc = bucket.get("first_captured_at")
            lc = bucket.get("last_captured_at")
            if fc and (first_captured is None or fc < first_captured):
                first_captured = fc
            if lc and (last_captured is None or lc > last_captured):
                last_captured = lc

        claim_id_set = set(all_claim_ids)
        causal_result = self._build_causal_links(claim_id_set)
        preference_result = self._build_preference_evolution(
            claim_rows=self._claim_rows,
            claim_id_set=claim_id_set,
        )
        unresolved_conflicts = self._build_unresolved_conflicts(
            claim_rows=self._claim_rows,
        )

        return {
            "person_name": card.display_name,
            "person_key": card.person_key,
            "period_start": first_captured,
            "period_end": last_captured,
            "bucket_count": len(timeline),
            "evidence_count": len(set(all_evidence_ids)),
            "claim_count": len(set(all_claim_ids)),
            "claim_highlights": all_highlights[:10],
            "evidence_ids": sorted(set(all_evidence_ids)),
            "claim_ids": sorted(set(all_claim_ids)),
            "causal_links": causal_result["links"],
            "causal_chains": causal_result["chains"],
            "root_cause_claims": causal_result["root_cause_claims"],
            "preference_evolution": preference_result["entries"],
            "preference_trends": preference_result["trends"],
            "unresolved_conflicts": unresolved_conflicts,
            "timeline": timeline,
            "answer_contract": card.answer_contract.to_dict(),
        }

    def _build_causal_links(self, claim_id_set: set[str]) -> dict[str, Any]:
        if not self._graph_store or not claim_id_set:
            return {"links": [], "chains": [], "root_cause_claims": []}
        links: list[dict[str, Any]] = []
        implies_adj: dict[str, list[str]] = {cid: [] for cid in claim_id_set}

        # Single batch query instead of 2 * |claim_id_set| individual queries
        all_relations = self._graph_store.get_neighbors_batch(claim_id_set, direction="both")
        for rel in all_relations:
            if rel.relation_type not in ("IMPLIES", "CONTRADICTS"):
                continue
            src = str(rel.source_claim_id)
            tgt = str(rel.target_claim_id)
            rtype = str(rel.relation_type)
            if src in claim_id_set and tgt in claim_id_set:
                links.append(
                    {
                        "source_claim_id": src,
                        "target_claim_id": tgt,
                        "relation_type": rtype,
                        "confidence": float(rel.confidence or 0),
                        "evidence_ids": parse_json_list(str(rel.evidence_ids or "[]")),
                    }
                )
                if rtype == "IMPLIES" and tgt not in implies_adj.get(src, []):
                    implies_adj.setdefault(src, []).append(tgt)

        chains = self._group_causal_chains(implies_adj, claim_id_set)
        root_cause_claims = self._identify_root_causes(implies_adj, claim_id_set)
        return {"links": links, "chains": chains, "root_cause_claims": root_cause_claims}

    @staticmethod
    def _group_causal_chains(
        implies_adj: dict[str, list[str]], claim_id_set: set[str]
    ) -> list[list[str]]:
        visited: set[str] = set()
        chains: list[list[str]] = []
        for cid in sorted(claim_id_set):
            if cid in visited:
                continue
            component: list[str] = []
            queue = [cid]
            while queue:
                node = queue.pop(0)
                if node in visited:
                    continue
                visited.add(node)
                component.append(node)
                for neighbor in implies_adj.get(node, []):
                    if neighbor not in visited:
                        queue.append(neighbor)
                for src, targets in implies_adj.items():
                    if node in targets and src not in visited:
                        queue.append(src)
            if len(component) >= 2:
                chains.append(sorted(component))
        return chains

    @staticmethod
    def _identify_root_causes(
        implies_adj: dict[str, list[str]], claim_id_set: set[str]
    ) -> list[str]:
        all_targets: set[str] = set()
        for targets in implies_adj.values():
            all_targets.update(targets)
        # Root cause: claim that implies others but is never implied by others
        root_causes: list[str] = []
        for cid in sorted(claim_id_set):
            has_outgoing = bool(implies_adj.get(cid))
            has_incoming = cid in all_targets
            if has_outgoing and not has_incoming:
                root_causes.append(cid)
        return root_causes

    @staticmethod
    def _build_preference_evolution(
        *,
        claim_rows: list[Any],
        claim_id_set: set[str],
    ) -> dict[str, Any]:
        prefs = [
            c
            for c in claim_rows
            if get_attr(c, "claim_type") == "preference" and get_attr(c, "id") in claim_id_set
        ]
        prefs.sort(key=lambda c: get_attr(c, "created_at") or "")
        entries = [
            {
                "claim_id": get_attr(c, "id"),
                "content": get_attr(c, "content") or "",
                "confidence": float(get_attr(c, "confidence") or 0),
                "created_at": get_attr(c, "created_at") or "",
                "evidence_ids": parse_json_list(get_attr(c, "evidence_ids") or "[]"),
            }
            for c in prefs
        ]
        trends = PersonCardService._compute_preference_trends(entries)
        return {"entries": entries, "trends": trends}

    @staticmethod
    def _compute_preference_trends(
        entries: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if len(entries) < 2:
            return []
        from collections import defaultdict

        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in entries:
            words = e["content"].split()[:2]
            if not words:
                continue
            key = " ".join(words).lower()
            groups[key].append(e)

        trends: list[dict[str, Any]] = []
        for topic_key, group in groups.items():
            if len(group) < 2:
                # Single occurrence → emerging
                trends.append(
                    {
                        "topic": topic_key,
                        "trend_type": "emerging",
                        "claim_ids": [group[0]["claim_id"]],
                        "confidence_delta": 0.0,
                        "occurrence_count": 1,
                    }
                )
                continue
            first = group[0]
            last = group[-1]
            conf_delta = round(last["confidence"] - first["confidence"], 3)
            if conf_delta > 0.1:
                trend_type = "reinforced"
            elif conf_delta < -0.1:
                trend_type = "shifted"
            else:
                trend_type = "stable"
            trends.append(
                {
                    "topic": topic_key,
                    "trend_type": trend_type,
                    "first_claim_id": first["claim_id"],
                    "last_claim_id": last["claim_id"],
                    "confidence_delta": conf_delta,
                    "occurrence_count": len(group),
                }
            )
        return trends

    @staticmethod
    def _build_unresolved_conflicts(
        *,
        claim_rows: list[Any],
    ) -> list[dict[str, Any]]:
        flagged = [c for c in claim_rows if get_attr(c, "state") == "flagged"]
        return [
            {
                "claim_id": get_attr(c, "id"),
                "content": get_attr(c, "content") or "",
                "confidence": float(get_attr(c, "confidence") or 0),
                "created_at": get_attr(c, "created_at") or "",
                "evidence_ids": parse_json_list(get_attr(c, "evidence_ids") or "[]"),
            }
            for c in flagged
        ]

    def build_overview(
        self,
        *,
        since: str | None = None,
        until: str | None = None,
        limit_claims: int = 200,
        now_iso: str | None = None,
    ) -> dict[str, Any]:
        """Build a cross-person, cross-topic period overview.

        Returns organized claims grouped by person and topic with
        answer contract. Read-only — does not modify stored state.
        """
        from collections import defaultdict

        if not self._claim_store:
            return {
                "period_start": since,
                "period_end": until,
                "person_count": 0,
                "claim_count": 0,
                "person_activity": [],
                "top_topics": [],
                "key_events": [],
                "answer_contract": {"mode": "refused", "reason_codes": ["no_backend"]},
            }

        claim_rows = self._claim_store.search(
            state="active",
            since=since,
            until=until,
            limit=limit_claims,
        )

        person_claims: dict[str, list[Any]] = defaultdict(list)
        topic_claims: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for row in claim_rows:
            ek = str(getattr(row, "entity_key", "") or "")
            if ek.startswith("person:"):
                person_claims[ek].append(row)
            elif ek.startswith(("topic:", "user.project.", "user.preference.")):
                topic_claims[ek].append(claim_payload(row))

        person_activity = []
        for pk, rows in sorted(person_claims.items(), key=lambda x: (-len(x[1]), x[0])):
            display_name = self._display_name_map.get(pk) or pk
            payloads = [claim_payload(r) for r in rows]
            highlights = [p.get("content", "") for p in payloads[:5] if p.get("content")]
            person_activity.append(
                {
                    "person_key": pk,
                    "display_name": display_name,
                    "claim_count": len(rows),
                    "claim_ids": [p.get("id", "") for p in payloads],
                    "claim_highlights": highlights,
                }
            )

        top_topics = []
        for ek, rows in sorted(topic_claims.items(), key=lambda x: (-len(x[1]), x[0])):
            topic = ek.split(".", 1)[-1] if ek.startswith("topic:") else ek
            highlights = [r.get("content", "") for r in rows[:3] if r.get("content")]
            top_topics.append(
                {
                    "topic_key": ek,
                    "topic": topic,
                    "claim_count": len(rows),
                    "claim_ids": [r.get("id", "") for r in rows],
                    "claim_highlights": highlights,
                }
            )

        all_payloads = [claim_payload(r) for r in claim_rows]
        key_events = []
        event_payloads = sorted(
            [p for p in all_payloads if p.get("claim_type") == "event"],
            key=lambda x: str(x.get("created_at") or ""),
            reverse=True,
        )
        for p in event_payloads[:5]:
            person_key = str(p.get("entity_key", "") or "")
            person_ek = person_key if person_key.startswith("person:") else None
            key_events.append(
                {
                    "claim_id": p.get("id"),
                    "content": p.get("content", ""),
                    "created_at": p.get("created_at"),
                    "person_key": person_ek,
                }
            )

        evidence_ids: set[str] = set()
        for row in claim_rows:
            for eid in row.evidence_ids_list():
                evidence_ids.add(eid)

        # Claim type distribution
        type_counts: dict[str, int] = {}
        for row in claim_rows:
            ct = str(getattr(row, "claim_type", "unknown") or "unknown")
            type_counts[ct] = type_counts.get(ct, 0) + 1

        # Confidence distribution
        high_conf = 0
        med_conf = 0
        low_conf = 0
        for row in claim_rows:
            conf = float(getattr(row, "confidence", 0.5) or 0.5)
            if conf >= 0.7:
                high_conf += 1
            elif conf >= 0.4:
                med_conf += 1
            else:
                low_conf += 1

        mode = "grounded"
        if not claim_rows:
            mode = "refused" if since and until else "speculative"

        period_start = since
        period_end = until
        for row in claim_rows:
            ca = str(getattr(row, "created_at", "") or "")
            if ca:
                if period_start is None or ca < period_start:
                    period_start = ca
                if period_end is None or ca > period_end:
                    period_end = ca

        # Daily activity trend
        daily_counts: dict[str, int] = {}
        for row in claim_rows:
            ca = str(getattr(row, "created_at", "") or "")
            day = ca[:10] if len(ca) >= 10 else "unknown"
            daily_counts[day] = daily_counts.get(day, 0) + 1
        daily_trend = sorted(daily_counts.items())

        return {
            "period_start": period_start,
            "period_end": period_end,
            "person_count": len(person_activity),
            "claim_count": len(claim_rows),
            "evidence_count": len(evidence_ids),
            "claim_type_distribution": type_counts,
            "confidence_distribution": {
                "high": high_conf,
                "medium": med_conf,
                "low": low_conf,
            },
            "daily_trend": daily_trend,
            "person_activity": person_activity,
            "top_topics": top_topics,
            "key_events": key_events,
            "answer_contract": {
                "mode": mode,
                "reason_codes": [],
                "conflict_detected": False,
            },
        }

    def build_topic_recall(
        self,
        *,
        topic: str,
        limit_claims: int = 50,
    ) -> dict[str, Any]:
        """Build a topic/project recall view.

        Returns claims grouped by matching entity_key namespaces
        (topic:*, user.project.*, user.preference.*). Read-only.
        """
        if not self._claim_store or not topic.strip():
            return {
                "topic": topic,
                "claim_count": 0,
                "claims": [],
                "evidence_ids": [],
                "evidence_count": 0,
                "answer_contract": {
                    "mode": "refused",
                    "reason_codes": ["no_backend" if not self._claim_store else "empty_query"],
                    "conflict_detected": False,
                },
            }

        topic_lower = topic.strip().lower()
        prefixes = ["topic:", "user.project.", "user.preference."]
        # Single query with OR conditions instead of 3 separate queries
        all_rows = self._claim_store.search(
            entity_key_prefixes=prefixes,
            state="active",
            limit=limit_claims * 3,
        )
        matching: list[Any] = []
        for row in all_rows:
            ek = str(getattr(row, "entity_key", "") or "").lower()
            if topic_lower in ek:
                matching.append(row)

        seen: set[str] = set()
        unique: list[Any] = []
        for row in matching:
            rid = str(getattr(row, "id", "") or "")
            if rid not in seen:
                seen.add(rid)
                unique.append(row)

        unique = unique[:limit_claims]
        payloads = [claim_payload(r) for r in unique]

        evidence_ids: set[str] = set()
        for row in unique:
            for eid in row.evidence_ids_list():
                evidence_ids.add(eid)

        mode = "grounded" if payloads else "refused"

        return {
            "topic": topic,
            "claim_count": len(payloads),
            "claims": payloads,
            "evidence_ids": sorted(evidence_ids),
            "evidence_count": len(evidence_ids),
            "answer_contract": {
                "mode": mode,
                "reason_codes": [],
                "conflict_detected": False,
            },
        }
