"""Service layer — unified entry point for CLI / MCP / Web.

Encapsulates session lifecycle, store creation, and core operations.
Each interface layer (CLI typer, MCP tool, FastAPI route) calls
ServiceContext methods instead of duplicating session+store boilerplate.

Usage::

    with ServiceContext() as ctx:
        card = ctx.recall_person("alice")
        results = ctx.search_evidence("meeting")
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from loguru import logger
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.connection import SessionScope, open_session_scope
from openeternal.interfaces.errors import (
    ConflictError,
    NotFoundError,
    PermissionError,
    ServiceError,
    ValidationError,
)

if TYPE_CHECKING:
    from openeternal.core.evidence.model import Evidence
    from openeternal.infrastructure.db.claim_store import ClaimStore
    from openeternal.infrastructure.db.evidence_store import EvidenceStore
    from openeternal.infrastructure.db.graph_store import GraphStore
    from openeternal.infrastructure.db.identity_store import IdentityStore

# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass
class ServiceResult:
    """Unified return envelope for service operations."""

    success: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        if self.success:
            return {"success": True, **(self.data or {})}
        return {"success": False, "error": self.error, "error_code": self.error_code}


def _ok(data: dict[str, Any] | None = None) -> ServiceResult:
    return ServiceResult(success=True, data=data)


def _err(message: str, code: str = "service_error") -> ServiceResult:
    return ServiceResult(success=False, error=message, error_code=code)


def _handle(exc: Exception) -> ServiceResult:
    """Convert a known ServiceError or unexpected exception into ServiceResult."""
    if isinstance(exc, ServiceError):
        return _err(exc.message, exc.code)
    logger.opt(exception=exc).error("Unhandled service error")
    return _err(str(exc), "internal_error")


# ---------------------------------------------------------------------------
# ServiceContext
# ---------------------------------------------------------------------------


class ServiceContext:
    """Context manager for service operations.

    Wraps session lifecycle and exposes lazy-loaded stores + core operations.
    Raises ServiceError subclasses on failure (interface layers translate).
    """

    def __init__(
        self,
        db_path: str | None = None,
        *,
        readonly: bool = False,
    ) -> None:
        self._db_path = db_path
        self._readonly = readonly
        self._scope: SessionScope | None = None
        self._session: Session | None = None
        self._evidence_store: EvidenceStore | None = None
        self._claim_store: ClaimStore | None = None
        self._graph_store: GraphStore | None = None
        self._identity_store: IdentityStore | None = None

    # -- lifecycle -----------------------------------------------------------

    def __enter__(self) -> ServiceContext:
        self._scope = open_session_scope(self._db_path, readonly=self._readonly)
        self._session = self._scope.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        if self._scope is not None:
            self._scope.__exit__(exc_type, exc_val, exc_tb)
            self._scope = None
            self._session = None

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("ServiceContext not entered — use `with ServiceContext() as ctx:`")
        return self._session

    # -- lazy stores ---------------------------------------------------------

    @property
    def evidence_store(self) -> EvidenceStore:
        if self._evidence_store is None:
            from openeternal.infrastructure.db.evidence_store import EvidenceStore

            self._evidence_store = EvidenceStore(self.session)
        return self._evidence_store

    @property
    def claim_store(self) -> ClaimStore:
        if self._claim_store is None:
            from openeternal.infrastructure.db.claim_store import ClaimStore

            self._claim_store = ClaimStore(self.session)
        return self._claim_store

    @property
    def graph_store(self) -> GraphStore:
        if self._graph_store is None:
            from openeternal.infrastructure.db.graph_store import GraphStore

            self._graph_store = GraphStore(self.session)
        return self._graph_store

    @property
    def identity_store(self) -> IdentityStore:
        if self._identity_store is None:
            from openeternal.infrastructure.db.identity_store import IdentityStore

            self._identity_store = IdentityStore(self.session)
        return self._identity_store

    # -- core operations (mirror MCP 11 tools) -------------------------------

    def ingest_file(self, file_path: str, source_type: str = "file") -> ServiceResult:
        """Import a file into the Evidence store."""
        from openeternal.core.evidence.factory import new_evidence
        from openeternal.utils.time import utc_now_iso

        path = Path(file_path).resolve()
        if not path.exists():
            raise NotFoundError(f"File not found: {file_path}")
        if not path.is_file():
            raise ValidationError(f"Path is not a regular file: {file_path}")

        try:
            content = path.read_text(encoding="utf-8")
        except Exception as exc:
            raise ServiceError(f"Failed to read file: {exc}") from exc

        now = utc_now_iso()
        evidence = new_evidence(
            content=content,
            source=f"cli:{source_type}:{file_path}",
            captured_at=now,
            ingested_at=now,
            type=source_type,
            metadata_json={"original_path": file_path},
        )
        return self.ingest_evidence(evidence)

    def ingest_evidence(self, evidence: Evidence) -> ServiceResult:
        """Store evidence already loaded by the caller."""
        self.evidence_store.upsert_many([evidence])
        return _ok({"evidence_id": evidence.id, "source": evidence.source})

    def ingest_text(
        self,
        text: str,
        source_type: str = "text",
        metadata: dict[str, Any] | None = None,
    ) -> ServiceResult:
        """Add text content as evidence."""
        from openeternal.core.evidence.factory import new_evidence
        from openeternal.utils.time import utc_now_iso

        if not text.strip():
            raise ValidationError("Text content cannot be empty")

        now = utc_now_iso()
        evidence = new_evidence(
            content=text,
            source=f"web:{source_type}:{now}",
            captured_at=now,
            ingested_at=now,
            type=source_type,
            metadata_json=metadata or {"source": "web_ui"},
        )
        self.evidence_store.upsert_many([evidence])
        return _ok({"evidence_id": evidence.id, "source": evidence.source})

    def recall_person(
        self,
        person_name: str,
        *,
        max_claims: int = 20,
        session_id: str | None = None,
        user_id: str | None = None,
        include_session: bool = False,
        max_session_memories: int = 10,
        include_memory_audit: bool = False,
        track_access: bool = False,
        limit_neighbor_claims: int = 0,
        include_timeline: bool = False,
        timeline_granularity: str = "day",
        timeline_bucket_limit: int = 10,
        include_category_suggestions: bool = False,
        graph_depth: int = 1,
        min_confidence: float | None = None,
        claim_type: str | None = None,
    ) -> ServiceResult:
        """Query a person's memory card."""
        from openeternal.core.recall.person_card import PersonCardService

        service = PersonCardService.from_session_for_person(
            session=self.session,
            name=person_name,
            min_confidence=min_confidence,
            claim_type=claim_type,
        )
        card = service.build_person_card(
            name=person_name,
            limit_claims=max_claims,
            session_id=session_id,
            user_id=user_id,
            include_session=include_session,
            limit_session_memories=max_session_memories,
            include_memory_audit=include_memory_audit,
            track_access=track_access,
            limit_neighbor_claims=limit_neighbor_claims,
            include_timeline=include_timeline,
            timeline_granularity=timeline_granularity,
            timeline_bucket_limit=timeline_bucket_limit,
            include_category_suggestions=include_category_suggestions,
        )
        payload: dict[str, Any] = {
            "display_name": card.display_name,
            "person_key": card.person_key,
            "aliases": card.aliases,
            "evidence_count": card.evidence_count,
            "claim_count": card.claim_count,
            "answer_contract": card.answer_contract.to_dict(),
            "session_memory_count": card.session_memory_count,
            "session_memories": card.session_memories,
            "claims": card.claims,
            "evidences": card.evidences,
        }
        if card.memory_audit is not None:
            payload["memory_audit"] = card.memory_audit
        if card.timeline:
            payload["timeline"] = card.timeline
        if card.category_suggestions:
            payload["category_suggestions"] = card.category_suggestions
        return _ok(payload)

    def list_claims(
        self,
        *,
        entity_key: str | None = None,
        claim_type: str | None = None,
        memory_level: str | None = None,
        state: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ServiceResult:
        """List claims with optional filters."""
        total_count = self.claim_store.count_claims(
            entity_key=entity_key,
            claim_type=claim_type,
            memory_level=memory_level,
            state=state or "active",
        )
        claims = self.claim_store.search(
            entity_key=entity_key,
            claim_type=claim_type,
            memory_level=memory_level,
            state=state or "active",
            limit=limit + 1,
            offset=offset,
        )
        has_more = len(claims) > limit
        page = claims[:limit]
        return _ok(
            {
                "count": len(page),
                "total_count": total_count,
                "has_more": has_more,
                "offset": offset,
                "claims": [
                    {
                        "id": c.id,
                        "claim_type": c.claim_type,
                        "entity_key": c.entity_key,
                        "content": c.content,
                        "confidence": c.confidence,
                        "state": c.state,
                        "memory_level": getattr(c, "memory_level", "working"),
                        "evidence_ids": c.evidence_ids_list(),
                        "created_at": c.created_at,
                    }
                    for c in page
                ],
            }
        )

    def list_entity_keys(
        self,
        *,
        prefix: str | None = None,
        limit: int = 20,
    ) -> ServiceResult:
        """List distinct entity_keys with claim counts."""
        entities = self.claim_store.list_entity_keys(prefix=prefix, limit=limit)
        return _ok(
            {
                "entities": entities,
                "count": len(entities),
            }
        )

    def add_claim(
        self,
        claim_type: str,
        entity_key: str,
        content: str,
        evidence_id: str,
        confidence: float = 0.9,
    ) -> ServiceResult:
        """Manually create a claim (passes safety gate)."""
        from openeternal.core.memory import Claim, ClaimState
        from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate
        from openeternal.core.security.trust_context import TrustContext
        from openeternal.utils.ids import uuid7_str
        from openeternal.utils.time import utc_now_iso

        if not 0.0 <= confidence <= 1.0:
            raise ValidationError("confidence must be in [0.0, 1.0]")

        ev = self.evidence_store.get_by_id(evidence_id)
        if ev is None:
            raise NotFoundError(f"Evidence not found: {evidence_id}")

        now = utc_now_iso()
        claim = Claim(
            id=uuid7_str(),
            claim_type=claim_type,
            entity_key=entity_key,
            content=content,
            confidence=confidence,
            evidence_ids=(evidence_id,),
            state=ClaimState.ACTIVE,
            created_at=now,
            metadata_json={"source": "manual"},
        )

        from openeternal.core.evidence.model import Evidence as EvidenceDomain

        gate = MemorySafetyGate(trust_context=TrustContext.mcp())
        gate_result = gate.check_claim(claim, cast("list[EvidenceDomain]", [ev]))
        if gate_result.decision == GateDecision.BLOCK:
            raise PermissionError(f"Safety gate blocked: {'; '.join(gate_result.reasons)}")

        self.claim_store.insert(claim)
        return _ok(
            {
                "claim_id": claim.id,
                "claim_type": claim.claim_type,
                "entity_key": claim.entity_key,
                "content": claim.content,
                "confidence": claim.confidence,
                "evidence_ids": claim.evidence_ids,
            }
        )

    def search_evidence(
        self,
        query: str,
        *,
        source_type: str | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> ServiceResult:
        """Search evidence by keyword."""
        total = self.evidence_store.count_search(
            query=query,
            source_type=source_type,
        )
        results = self.evidence_store.search(
            query=query,
            source_type=source_type,
            limit=limit + 1,
            offset=offset,
        )
        has_more = len(results) > limit
        page = results[:limit]
        return _ok(
            {
                "total": total,
                "count": len(page),
                "has_more": has_more,
                "offset": offset,
                "query": query,
                "evidence": [
                    {
                        "id": e.id,
                        "content": e.content[:200] + "..." if len(e.content) > 200 else e.content,
                        "source": e.source,
                        "type": e.type,
                        "captured_at": e.captured_at,
                    }
                    for e in page
                ],
            }
        )

    def list_evidence(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        cursor: str | None = None,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> ServiceResult:
        """List evidence with pagination and optional filters."""
        total = self.evidence_store.count_evidence(
            source_type=source_type,
            since=since,
            until=until,
        )
        evidence = self.evidence_store.list_evidence(
            limit=limit,
            offset=offset,
            cursor=cursor,
            source_type=source_type,
            since=since,
            until=until,
        )
        return _ok(
            {
                "total": total,
                "count": len(evidence),
                "offset": offset,
                "has_more": offset + len(evidence) < total,
                "next_cursor": evidence[-1].id if evidence else None,
                "evidence": [
                    {
                        "id": e.id,
                        "content": e.content[:200] + "..." if len(e.content) > 200 else e.content,
                        "source": e.source,
                        "type": e.type,
                        "captured_at": e.captured_at,
                        "ingested_at": e.ingested_at,
                        "is_deleted": bool(e.is_deleted),
                        "deleted_at": e.deleted_at,
                    }
                    for e in evidence
                ],
            }
        )

    def get_evidence_detail(self, evidence_id: str) -> ServiceResult:
        """Get full detail of a single evidence record."""
        evidence = self.evidence_store.get_by_id(evidence_id)
        if evidence is None:
            raise NotFoundError(f"Evidence not found: {evidence_id}")
        return _ok(
            {
                "evidence": {
                    "id": evidence.id,
                    "content": evidence.content,
                    "source": evidence.source,
                    "type": evidence.type,
                    "captured_at": evidence.captured_at,
                    "ingested_at": evidence.ingested_at,
                    "is_deleted": bool(evidence.is_deleted),
                    "deleted_at": evidence.deleted_at,
                    "metadata": evidence.metadata_dict(),
                },
            }
        )

    def delete_evidence(self, evidence_id: str) -> ServiceResult:
        """Soft-delete an evidence record."""
        result = self.evidence_store.set_deleted(
            evidence_id=evidence_id,
            deleted=True,
        )
        if result is None:
            raise NotFoundError(f"Evidence not found: {evidence_id}")
        return _ok(
            {
                "evidence_id": result.evidence_id,
                "is_deleted": result.is_deleted,
                "deleted_at": result.deleted_at,
                "changed": result.changed,
            }
        )

    def batch_delete_evidence(self, evidence_ids: list[str]) -> ServiceResult:
        """Batch soft-delete evidence records."""
        if not evidence_ids:
            raise ValidationError("evidence_ids must not be empty")
        count = self.evidence_store.batch_set_deleted(
            evidence_ids=evidence_ids,
            deleted=True,
        )
        return _ok(
            {
                "deleted_count": count,
                "requested_count": len(evidence_ids),
            }
        )

    def batch_update_claim_state(
        self, claim_ids: list[str], new_state: str
    ) -> ServiceResult:
        """Batch update claim states."""
        if not claim_ids:
            raise ValidationError("claim_ids must not be empty")
        count = self.claim_store.batch_update_state(claim_ids, new_state)
        return _ok(
            {
                "updated_count": count,
                "requested_count": len(claim_ids),
                "new_state": new_state,
            }
        )

    def batch_delete_claims(self, claim_ids: list[str]) -> ServiceResult:
        """Batch soft-delete claims (state -> incorrect)."""
        if not claim_ids:
            raise ValidationError("claim_ids must not be empty")
        count = self.claim_store.batch_delete(claim_ids)
        return _ok(
            {
                "deleted_count": count,
                "requested_count": len(claim_ids),
            }
        )

    def tag_person(
        self,
        evidence_id: str,
        person_key: str,
        *,
        remove: bool = False,
    ) -> ServiceResult:
        """Tag or untag an evidence record with a person key."""
        result = self.evidence_store.update_people(
            evidence_id=evidence_id,
            person_key=person_key,
            remove=remove,
        )
        if result is None:
            raise NotFoundError(f"Evidence not found: {evidence_id}")
        return _ok(
            {
                "evidence_id": result.evidence_id,
                "person_key": person_key,
                "remove": remove,
                "changed": result.changed,
                "people": result.people,
            }
        )

    _VALID_FEEDBACK_SIGNALS = {"useful", "wrong", "outdated"}

    def recall_feedback(
        self,
        claim_id: str,
        signal: str,
    ) -> ServiceResult:
        """Record user feedback on a claim to improve recall quality.

        Args:
            claim_id: target claim id
            signal: one of "useful", "wrong", "outdated"

        Returns:
            ServiceResult with claim_id, signal, and state_changed.
        """
        if signal not in self._VALID_FEEDBACK_SIGNALS:
            raise ValidationError(
                f"Invalid signal '{signal}'. Must be one of: "
                f"{', '.join(sorted(self._VALID_FEEDBACK_SIGNALS))}"
            )

        metadata = self.claim_store.update_feedback(claim_id, signal)
        if metadata is None:
            raise NotFoundError(f"Claim not found: {claim_id}")

        state_changed = False
        if signal == "wrong":
            self.claim_store.update_state(claim_id, "flagged")
            state_changed = True

        return _ok(
            {
                "claim_id": claim_id,
                "signal": signal,
                "state_changed": state_changed,
            }
        )

    def graph_neighbors(
        self,
        claim_id: str,
        *,
        depth: int = 1,
        relation_type: str | None = None,
        direction: str = "both",
    ) -> ServiceResult:
        """Query claim graph neighbors."""
        if depth < 1:
            raise ValidationError("depth must be >= 1")
        if direction not in ("out", "in", "both"):
            raise ValidationError(f"Invalid direction '{direction}'. Must be one of: out, in, both")

        store = self.graph_store
        relations = store.get_neighbors(
            claim_id,
            direction=direction,
            relation_type=relation_type,
            depth=depth,
        )
        conflicts = []
        if relation_type is None or relation_type == "CONTRADICTS":
            conflicts = store.detect_conflicts(claim_id, depth=depth)

        return _ok(
            {
                "claim_id": claim_id,
                "depth": depth,
                "relation_count": len(relations),
                "conflict_count": len(conflicts),
                "relations": [
                    {
                        "id": r.id,
                        "source": r.source_claim_id,
                        "target": r.target_claim_id,
                        "type": r.relation_type,
                        "confidence": r.confidence,
                    }
                    for r in relations
                ],
                "conflicts": [{"relation_id": c.id, "confidence": c.confidence} for c in conflicts],
            }
        )

    def graph_explain(
        self,
        claim_id: str,
        *,
        depth: int = 1,
        relation_type: str | None = None,
    ) -> ServiceResult:
        """Explain a claim's graph relations."""
        if depth < 1:
            raise ValidationError("depth must be >= 1")

        explanations = self.graph_store.explain_neighbors(
            claim_id,
            relation_type=relation_type,
            direction="both",
            depth=depth,
        )
        return _ok(
            {
                "claim_id": claim_id,
                "depth": depth,
                "relation_type": relation_type,
                "explanation_count": len(explanations),
                "explanations": explanations,
            }
        )

    def graph_explain_conflicts(
        self,
        claim_id: str,
        *,
        depth: int = 1,
    ) -> ServiceResult:
        """Explain conflicts around a claim."""
        if depth < 1:
            raise ValidationError("depth must be >= 1")

        store = self.graph_store
        explanations = store.explain_conflicts(claim_id, depth=depth)
        groups = store.summarize_conflict_explanations(claim_id, explanations)
        return _ok(
            {
                "claim_id": claim_id,
                "depth": depth,
                "conflict_count": len(explanations),
                "conflict_group_count": len(groups),
                "conflict_groups": groups,
                "conflicts": explanations,
            }
        )

    def graph_paths(
        self,
        source_claim_id: str,
        target_claim_id: str,
        *,
        depth: int = 3,
        max_paths: int = 5,
    ) -> ServiceResult:
        """Find paths between two claims in the graph."""
        if depth < 1:
            raise ValidationError("depth must be >= 1")
        if max_paths < 1:
            raise ValidationError("max_paths must be >= 1")

        paths = self.graph_store.explain_paths(
            source_claim_id,
            target_claim_id,
            max_depth=depth,
            max_paths=max_paths,
        )
        return _ok(
            {
                "source_claim_id": source_claim_id,
                "target_claim_id": target_claim_id,
                "depth": depth,
                "max_paths": max_paths,
                "path_count": len(paths),
                "paths": paths,
            }
        )

    def add_relation(
        self,
        source_claim_id: str,
        target_claim_id: str,
        relation_type: str,
        confidence: float = 0.5,
        evidence_ids: str | None = None,
    ) -> ServiceResult:
        """Create a graph relation between two claims."""
        from openeternal.infrastructure.db.graph_store import ClaimRelationWriteRejected
        from openeternal.utils.ids import generate_relation_id
        from openeternal.utils.time import utc_now_iso

        if not 0.0 <= confidence <= 1.0:
            raise ValidationError("confidence must be in [0.0, 1.0]")
        valid_types = {"IMPLIES", "CONTRADICTS", "RELATED_TO"}
        if relation_type not in valid_types:
            raise ValidationError(f"relation_type must be one of {valid_types}")

        store = self.graph_store
        now = utc_now_iso()
        parsed = (
            [eid.strip() for eid in evidence_ids.split(",") if eid.strip()] if evidence_ids else []
        )
        result = store.add_relation(
            relation_id=generate_relation_id(),
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=relation_type,
            confidence=confidence,
            evidence_ids=parsed,
            inferred_by="user",
            created_at=now,
            updated_at=now,
        )
        if isinstance(result, ClaimRelationWriteRejected):
            raise ConflictError(result.reason)

        return _ok(
            {
                "id": result.relation.id,
                "created": result.created,
                "updated": result.updated,
                "relation": result.relation.to_dict(),
            }
        )
