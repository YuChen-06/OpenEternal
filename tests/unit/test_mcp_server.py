"""Unit tests for MCP Server

测试 OpenEternal MCP Server 的全部 11 个工具:
- eternal_ingest_file
- eternal_recall_person
- eternal_claim_list
- eternal_evidence_search
- eternal_graph_neighbors
- eternal_graph_explain
- eternal_graph_explain_conflicts
- eternal_graph_paths
- eternal_tag_person
- eternal_claim_add
- eternal_graph_add_relation
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import (
    Base,
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    SessionMemoryORM,
)

# Import server functions directly
from openeternal.interfaces.mcp import server as mcp_server


@pytest.fixture
def db_session():
    """In-memory SQLite session for tests"""
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    sess = session_factory()
    yield sess
    sess.close()


@pytest.fixture
def mock_get_sqlite_session(db_session: Session):
    """Mock ServiceContext to use test session instead of real database."""
    from openeternal.infrastructure.db.claim_store import ClaimStore
    from openeternal.infrastructure.db.evidence_store import EvidenceStore
    from openeternal.infrastructure.db.graph_store import GraphStore
    from openeternal.interfaces.service import ServiceResult, _ok

    class _MockCtx:
        """ServiceContext mock backed by an in-memory session.

        Implements all service methods that MCP tools delegate to via _run_service().
        """

        def __init__(self, *args, **kwargs):
            self._session = db_session
            self._ev_store = EvidenceStore(db_session)
            self._claim_store = ClaimStore(db_session)
            self._graph_store = GraphStore(db_session)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ingest_file(self, file_path: str, source_type: str = "file") -> ServiceResult:
            from openeternal.core.evidence.factory import new_evidence
            from openeternal.utils.time import utc_now_iso

            path = Path(file_path)
            if not path.exists():
                from openeternal.interfaces.errors import NotFoundError
                raise NotFoundError(f"File not found: {file_path}")
            content = path.read_text(encoding="utf-8")
            now = utc_now_iso()
            ev = new_evidence(
                content=content,
                source=f"mcp:{source_type}:{file_path}",
                captured_at=now,
                ingested_at=now,
                type=source_type,
                metadata_json={"original_path": file_path},
            )
            self._ev_store.upsert_many([ev])
            return _ok({"evidence_id": ev.id, "source": ev.source})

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
        ) -> ServiceResult:
            from openeternal.core.recall.person_card import PersonCardService

            service = PersonCardService.from_session_for_person(
                session=self._session, name=person_name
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
            )
            payload = {
                "person_name": card.display_name,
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
            return _ok(payload)

        def list_claims(self, **kwargs) -> ServiceResult:
            claims = self._claim_store.search(**kwargs)
            return _ok({
                "count": len(claims),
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
                    for c in claims
                ],
            })

        def add_claim(
            self,
            claim_type: str,
            entity_key: str,
            content: str,
            evidence_id: str,
            confidence: float = 0.9,
        ) -> ServiceResult:
            from openeternal.core.memory import Claim, ClaimState
            from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate
            from openeternal.core.security.trust_context import TrustContext
            from openeternal.interfaces.errors import (
                NotFoundError,
                PermissionError,
                ValidationError,
            )
            from openeternal.utils.ids import uuid7_str
            from openeternal.utils.time import utc_now_iso

            if not 0.0 <= confidence <= 1.0:
                raise ValidationError("confidence must be in [0.0, 1.0]")
            ev = self._ev_store.get_by_id(evidence_id)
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
                metadata_json={"source": "mcp:manual"},
            )
            gate = MemorySafetyGate(trust_context=TrustContext.mcp())
            gate_result = gate.check_claim(claim, [ev])
            if gate_result.decision == GateDecision.BLOCK:
                raise PermissionError(
                    f"Safety gate blocked: {'; '.join(gate_result.reasons)}"
                )
            self._claim_store.insert(claim)
            return _ok({
                "claim_id": claim.id,
                "claim_type": claim.claim_type,
                "entity_key": claim.entity_key,
                "content": claim.content,
                "confidence": claim.confidence,
                "evidence_ids": claim.evidence_ids,
            })

        def search_evidence(self, query: str, **kwargs) -> ServiceResult:
            results = self._ev_store.search(query=query, **kwargs)
            return _ok({
                "count": len(results),
                "query": query,
                "evidence": [
                    {
                        "id": e.id,
                        "content": e.content[:200] + "..." if len(e.content) > 200 else e.content,
                        "source": e.source,
                        "type": e.type,
                        "captured_at": e.captured_at,
                    }
                    for e in results
                ],
            })

        def tag_person(self, evidence_id: str, person_key: str, *, remove: bool = False) -> ServiceResult:
            from openeternal.interfaces.errors import NotFoundError

            result = self._ev_store.update_people(
                evidence_id=evidence_id, person_key=person_key, remove=remove
            )
            if result is None:
                raise NotFoundError(f"Evidence not found: {evidence_id}")
            return _ok({
                "evidence_id": result.evidence_id,
                "person_key": person_key,
                "remove": remove,
                "changed": result.changed,
                "people": result.people,
            })

        def graph_neighbors(self, claim_id: str, **kwargs) -> ServiceResult:
            from openeternal.interfaces.errors import ValidationError

            depth = kwargs.get("depth", 1)
            if depth < 1:
                raise ValidationError("depth must be >= 1")
            store = self._graph_store
            relations = store.get_neighbors(claim_id, direction="both", **kwargs)
            conflicts = []
            rt = kwargs.get("relation_type")
            if rt is None or rt == "CONTRADICTS":
                conflicts = store.detect_conflicts(claim_id, depth=depth)
            return _ok({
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
                "conflicts": [
                    {"relation_id": c.id, "confidence": c.confidence}
                    for c in conflicts
                ],
            })

        def graph_explain(self, claim_id: str, **kwargs) -> ServiceResult:
            from openeternal.interfaces.errors import ValidationError

            depth = kwargs.get("depth", 1)
            if depth < 1:
                raise ValidationError("depth must be >= 1")
            explanations = self._graph_store.explain_neighbors(
                claim_id, direction="both", **kwargs
            )
            return _ok({
                "claim_id": claim_id,
                "depth": depth,
                "relation_type": kwargs.get("relation_type"),
                "explanation_count": len(explanations),
                "explanations": explanations,
            })

        def graph_explain_conflicts(self, claim_id: str, *, depth: int = 1) -> ServiceResult:
            from openeternal.interfaces.errors import ValidationError

            if depth < 1:
                raise ValidationError("depth must be >= 1")
            store = self._graph_store
            explanations = store.explain_conflicts(claim_id, depth=depth)
            groups = store.summarize_conflict_explanations(claim_id, explanations)
            return _ok({
                "claim_id": claim_id,
                "depth": depth,
                "conflict_count": len(explanations),
                "conflict_group_count": len(groups),
                "conflict_groups": groups,
                "conflicts": explanations,
            })

        def graph_paths(
            self,
            source_claim_id: str,
            target_claim_id: str,
            *,
            depth: int = 3,
            max_paths: int = 5,
        ) -> ServiceResult:
            from openeternal.interfaces.errors import ValidationError

            if depth < 1:
                raise ValidationError("depth must be >= 1")
            if max_paths < 1:
                raise ValidationError("max_paths must be >= 1")
            paths = self._graph_store.explain_paths(
                source_claim_id, target_claim_id, max_depth=depth, max_paths=max_paths
            )
            return _ok({
                "source_claim_id": source_claim_id,
                "target_claim_id": target_claim_id,
                "depth": depth,
                "max_paths": max_paths,
                "path_count": len(paths),
                "paths": paths,
            })

        def add_relation(
            self,
            source_claim_id: str,
            target_claim_id: str,
            relation_type: str,
            confidence: float = 0.5,
            evidence_ids: str | None = None,
        ) -> ServiceResult:
            from openeternal.infrastructure.db.graph_store import ClaimRelationWriteRejected
            from openeternal.interfaces.errors import ConflictError, ValidationError
            from openeternal.utils.ids import generate_relation_id
            from openeternal.utils.time import utc_now_iso

            if not 0.0 <= confidence <= 1.0:
                raise ValidationError("confidence must be in [0.0, 1.0]")
            valid_types = {"IMPLIES", "CONTRADICTS", "RELATED_TO"}
            if relation_type not in valid_types:
                raise ValidationError(f"relation_type must be one of {valid_types}")
            store = self._graph_store
            now = utc_now_iso()
            parsed = (
                [eid.strip() for eid in evidence_ids.split(",") if eid.strip()]
                if evidence_ids
                else []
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
            return _ok({
                "id": result.relation.id,
                "created": result.created,
                "updated": result.updated,
                "relation": result.relation.to_dict(),
            })

    with patch.object(mcp_server, "ServiceContext", _MockCtx):
        yield


@pytest.fixture
def sample_evidence(db_session: Session) -> EvidenceORM:
    """创建示例 Evidence"""
    evidence = EvidenceORM(
        id="ev-001",
        content="Test evidence content about John",
        source="test:file.txt",
        captured_at="2026-03-19T10:00:00Z",
        ingested_at="2026-03-19T10:00:00Z",
        type="text",
        metadata_json='{"people": ["person:john"]}',
        is_deleted=0,
    )
    db_session.add(evidence)
    db_session.commit()
    return evidence


@pytest.fixture
def sample_claim(db_session: Session, sample_evidence: EvidenceORM) -> ClaimORM:
    """创建示例 Claim"""
    claim = ClaimORM(
        id="claim-001",
        claim_type="person_attribute",
        entity_key="person:john",
        content="John is a software engineer",
        confidence=0.9,
        evidence_ids=json.dumps([sample_evidence.id]),
        state="active",
        created_at="2026-03-19T10:00:00Z",
        superseded_by=None,
        metadata_json="{}",
        memory_level="working",
    )
    db_session.add(claim)
    db_session.commit()
    return claim


class TestEternalIngestFile:
    """Test eternal_ingest_file tool"""

    def test_ingest_file_success(self, mock_get_sqlite_session, db_session: Session) -> None:
        """Test ingesting a valid file"""
        # Create temp file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write("Test content for ingestion")
            temp_path = f.name

        old = os.environ.get("OPENETERNAL_MCP_ALLOWED_ROOTS")
        try:
            # Allow access to the temp directory
            os.environ["OPENETERNAL_MCP_ALLOWED_ROOTS"] = str(Path(temp_path).parent)
            result = mcp_server.eternal_ingest_file(file_path=temp_path, source_type="test")

            assert result["success"] is True
            assert "evidence_id" in result
            assert result["source"].startswith("mcp:test:")

            # Verify in database
            evidence = db_session.query(EvidenceORM).first()
            assert evidence is not None
            assert evidence.content == "Test content for ingestion"
        finally:
            Path(temp_path).unlink()
            if old is None:
                os.environ.pop("OPENETERNAL_MCP_ALLOWED_ROOTS", None)
            else:
                os.environ["OPENETERNAL_MCP_ALLOWED_ROOTS"] = old

    def test_ingest_file_not_found(self, mock_get_sqlite_session) -> None:
        """Test ingesting a non-existent file"""
        result = mcp_server.eternal_ingest_file(
            file_path="/nonexistent/path/file.txt", source_type="test"
        )

        assert result["success"] is False
        assert "error" in result
        # Security check runs first — path is either outside roots or not found
        assert result["error_code"] in ("permission_denied", "not_found")


class TestEternalClaimList:
    """Test eternal_claim_list tool"""

    def test_claim_list_all(self, mock_get_sqlite_session, sample_claim: ClaimORM) -> None:
        """Test listing all claims"""
        result = mcp_server.eternal_claim_list()

        assert result["success"] is True
        assert result["count"] == 1
        assert len(result["claims"]) == 1
        assert result["claims"][0]["id"] == "claim-001"

    def test_claim_list_filter_by_entity(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        """Test filtering claims by entity_key"""
        result = mcp_server.eternal_claim_list(entity_key="person:john")

        assert result["success"] is True
        assert result["count"] == 1
        assert result["claims"][0]["entity_key"] == "person:john"

    def test_claim_list_filter_by_type(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        """Test filtering claims by claim_type"""
        result = mcp_server.eternal_claim_list(claim_type="person_attribute")

        assert result["success"] is True
        assert result["count"] == 1
        assert result["claims"][0]["claim_type"] == "person_attribute"

    def test_claim_list_empty(self, mock_get_sqlite_session) -> None:
        """Test listing claims when none exist"""
        result = mcp_server.eternal_claim_list()

        assert result["success"] is True
        assert result["count"] == 0
        assert result["claims"] == []


class TestEternalEvidenceSearch:
    """Test eternal_evidence_search tool"""

    def test_evidence_search_by_content(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM
    ) -> None:
        """Test searching evidence by content keyword"""
        result = mcp_server.eternal_evidence_search(query="John")

        assert result["success"] is True
        assert result["count"] == 1
        assert len(result["evidence"]) == 1
        assert "John" in result["evidence"][0]["content"]

    def test_evidence_search_by_type(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM
    ) -> None:
        """Test searching evidence with type filter"""
        result = mcp_server.eternal_evidence_search(query="Test", source_type="text")

        assert result["success"] is True
        assert result["count"] == 1

    def test_evidence_search_no_match(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM
    ) -> None:
        """Test searching with no matching results"""
        result = mcp_server.eternal_evidence_search(query="nonexistent-keyword")

        assert result["success"] is True
        assert result["count"] == 0
        assert result["evidence"] == []


class TestEternalGraphNeighbors:
    """Test eternal_graph_neighbors tool"""

    def test_graph_neighbors_empty(self, mock_get_sqlite_session, sample_claim: ClaimORM) -> None:
        """Test getting neighbors when no relations exist"""
        result = mcp_server.eternal_graph_neighbors(claim_id="claim-001")

        assert result["success"] is True
        assert result["claim_id"] == "claim-001"
        assert result["relation_count"] == 0
        assert result["conflict_count"] == 0

    def test_graph_neighbors_with_relations(
        self, mock_get_sqlite_session, db_session: Session, sample_claim: ClaimORM
    ) -> None:
        """Test getting neighbors with existing relations"""
        # Create another claim and relation
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="person_attribute",
            entity_key="person:john",
            content="John works at Google",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:00:00Z",
        )
        db_session.add(claim2)

        # Create relation
        relation = ClaimRelationORM(
            id="rel-001",
            source_claim_id="claim-001",
            target_claim_id="claim-002",
            relation_type="RELATED_TO",
            confidence=0.9,
            evidence_ids="[]",
            inferred_by="system",
            created_at="2026-03-19T10:00:00Z",
            updated_at="2026-03-19T10:00:00Z",
        )
        db_session.add(relation)
        db_session.commit()

        result = mcp_server.eternal_graph_neighbors(claim_id="claim-001")

        assert result["success"] is True
        assert result["relation_count"] == 1
        assert len(result["relations"]) == 1
        assert result["relations"][0]["type"] == "RELATED_TO"

    def test_graph_neighbors_respects_depth(
        self, mock_get_sqlite_session, db_session: Session, sample_claim: ClaimORM
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="person_attribute",
            entity_key="person:jane",
            content="Jane knows Bob",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:00:00Z",
        )
        claim3 = ClaimORM(
            id="claim-003",
            claim_type="person_attribute",
            entity_key="person:bob",
            content="Bob works remotely",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:01:00Z",
        )
        db_session.add_all([claim2, claim3])
        db_session.add_all(
            [
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.9,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-03-19T10:00:00Z",
                    updated_at="2026-03-19T10:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-002",
                    target_claim_id="claim-003",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-03-19T10:01:00Z",
                    updated_at="2026-03-19T10:01:00Z",
                ),
            ]
        )
        db_session.commit()

        shallow = mcp_server.eternal_graph_neighbors(claim_id="claim-001", depth=1)
        assert shallow["relation_count"] == 1

        deep = mcp_server.eternal_graph_neighbors(claim_id="claim-001", depth=2)
        assert deep["success"] is True
        assert deep["relation_count"] == 2
        assert [relation["id"] for relation in deep["relations"]] == ["rel-001", "rel-002"]

    def test_graph_neighbors_rejects_non_positive_depth(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_neighbors(claim_id="claim-001", depth=0)

        assert result["success"] is False
        assert "depth" in result["error"]

    def test_graph_explain_returns_explanations(
        self, mock_get_sqlite_session, db_session: Session, sample_claim: ClaimORM
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="person_attribute",
            entity_key="person:john",
            content="John buys coffee beans every weekend",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:00:00Z",
        )
        sample_claim.content = "John likes coffee after work"
        db_session.add(claim2)
        db_session.add(
            ClaimRelationORM(
                id="rel-010",
                source_claim_id="claim-001",
                target_claim_id="claim-002",
                relation_type="RELATED_TO",
                confidence=0.9,
                evidence_ids="[]",
                inferred_by="system",
                created_at="2026-03-19T10:00:00Z",
                updated_at="2026-03-19T10:00:00Z",
            )
        )
        db_session.commit()

        result = mcp_server.eternal_graph_explain(claim_id="claim-001", depth=1)

        assert result["success"] is True
        assert result["explanation_count"] == 1
        assert result["explanations"][0]["direction"] == "out"
        assert "John likes coffee after work" in result["explanations"][0]["explanation"]
        assert result["explanations"][0]["support_mode"] == "speculative"

    def test_graph_explain_conflicts_returns_explanations(
        self, mock_get_sqlite_session, db_session: Session, sample_claim: ClaimORM
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="person_attribute",
            entity_key="person:john",
            content="John does not like coffee after work",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:00:00Z",
        )
        sample_claim.content = "John likes coffee after work"
        db_session.add(claim2)
        db_session.add(
            ClaimRelationORM(
                id="rel-011",
                source_claim_id="claim-001",
                target_claim_id="claim-002",
                relation_type="CONTRADICTS",
                confidence=0.9,
                evidence_ids="[]",
                inferred_by="system",
                created_at="2026-03-19T10:00:00Z",
                updated_at="2026-03-19T10:00:00Z",
            )
        )
        db_session.commit()

        result = mcp_server.eternal_graph_explain_conflicts(claim_id="claim-001", depth=1)

        assert result["success"] is True
        assert result["conflict_count"] == 1
        assert result["conflict_group_count"] == 1
        assert result["conflict_groups"][0]["counterparty_claim_id"] == "claim-002"
        assert "negation mismatch" in result["conflicts"][0]["explanation"]
        assert result["conflicts"][0]["support_mode"] == "speculative"

    def test_graph_explain_rejects_non_positive_depth(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_explain(claim_id="claim-001", depth=0)

        assert result["success"] is False
        assert result["error"] == "depth must be >= 1"

    def test_graph_paths_returns_path_explanations(
        self, mock_get_sqlite_session, db_session: Session, sample_claim: ClaimORM
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="person_attribute",
            entity_key="person:john",
            content="John buys coffee beans every weekend",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:00:00Z",
        )
        claim3 = ClaimORM(
            id="claim-003",
            claim_type="person_attribute",
            entity_key="person:john",
            content="John works remotely",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-03-19T10:01:00Z",
        )
        sample_claim.content = "John likes coffee after work"
        db_session.add_all([claim2, claim3])
        db_session.add_all(
            [
                ClaimRelationORM(
                    id="rel-020",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.9,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-03-19T10:00:00Z",
                    updated_at="2026-03-19T10:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-021",
                    source_claim_id="claim-002",
                    target_claim_id="claim-003",
                    relation_type="IMPLIES",
                    confidence=0.8,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-03-19T10:01:00Z",
                    updated_at="2026-03-19T10:01:00Z",
                ),
            ]
        )
        db_session.commit()

        result = mcp_server.eternal_graph_paths(
            source_claim_id="claim-001",
            target_claim_id="claim-003",
            depth=3,
        )

        assert result["success"] is True
        assert result["path_count"] == 1
        assert result["paths"][0]["rank"] == 1
        assert result["paths"][0]["hop_count"] == 2
        assert result["paths"][0]["node_path"] == ["claim-001", "claim-002", "claim-003"]
        assert result["paths"][0]["relation_path"] == ["RELATED_TO", "IMPLIES"]
        assert result["paths"][0]["support_mode"] == "speculative"
        assert result["paths"][0]["steps"][0]["support_mode"] == "speculative"


class TestEternalRecallPerson:
    """Test eternal_recall_person tool"""

    def test_recall_person_with_alias(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        """Test recalling a person with alias mapping"""
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John", "约翰"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)

            result = mcp_server.eternal_recall_person(person_name="John", max_claims=10)

            assert result["success"] is True
            assert result["person_name"] == "John"
            assert result["person_key"] == "person:john"
            assert result["aliases"] == ["John", "约翰"]
            assert result["evidence_count"] >= 1
            assert result["claim_count"] >= 1
            assert result["answer_contract"] == {
                "mode": "grounded",
                "reason_codes": [],
                "grounded_claim_ids": ["claim-001"],
                "grounded_evidence_ids": ["ev-001"],
                "speculative_claim_ids": [],
                "speculative_notes": [],
                "conflict_detected": False,
                "conflict_receipt": None,
            }
            assert "memory_audit" not in result
            assert "memory_audit" not in result["claims"][0]
            # Default track_access=False → no auto-promotion, memory_level unchanged
            assert result["claims"][0]["memory_level"] == "working"
            assert result["claims"][0]["access_count"] == 0
        finally:
            alias_path.unlink()

    def test_recall_person_not_found(
        self,
        mock_get_sqlite_session,
    ) -> None:
        """Test recalling a person not in alias map"""
        result = mcp_server.eternal_recall_person(person_name="UnknownPerson", max_claims=10)

        assert result["success"] is False
        assert "person not found in aliases map" in result["error"]

    def test_recall_person_with_session_context(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)
            db_session.add(
                SessionMemoryORM(
                    id="session-memory-001",
                    session_id="sess-001",
                    user_id="user:default",
                    content="John is traveling this afternoon",
                    memory_type="context",
                    created_at="2026-04-02T00:00:00Z",
                    expires_at="2099-04-03T00:00:00Z",
                )
            )
            db_session.commit()

            result = mcp_server.eternal_recall_person(
                person_name="John",
                max_claims=10,
                session_id="sess-001",
                user_id="user:default",
                include_session=True,
                max_session_memories=5,
            )

            assert result["success"] is True
            assert result["session_memory_count"] == 1
            assert result["session_memories"][0]["content"] == "John is traveling this afternoon"
        finally:
            alias_path.unlink()

    def test_recall_person_returns_speculative_answer_contract_for_flagged_support_only(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        sample_claim.state = "flagged"
        db_session.commit()

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)

            result = mcp_server.eternal_recall_person(person_name="John", max_claims=10)

            assert result["success"] is True
            assert result["claim_count"] == 0
            assert result["claims"] == []
            assert result["answer_contract"] == {
                "mode": "speculative",
                "reason_codes": ["flagged_support_only"],
                "grounded_claim_ids": [],
                "grounded_evidence_ids": [],
                "speculative_claim_ids": ["claim-001"],
                "speculative_notes": ["当前只有 flagged claim 支撑该结果，不能作为可靠事实陈述。"],
                "conflict_detected": False,
                "conflict_receipt": None,
            }
        finally:
            alias_path.unlink()

    def test_recall_person_can_return_opt_in_memory_audit_read_only(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        sample_claim.memory_level = "working"
        sample_claim.access_count = 5
        sample_claim.created_at = "2026-03-01T00:00:00Z"
        sample_claim.last_accessed_at = "2026-03-01T00:00:00Z"
        db_session.commit()

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)

            result = mcp_server.eternal_recall_person(
                person_name="John",
                max_claims=10,
                include_memory_audit=True,
                track_access=False,
            )

            assert result["success"] is True
            assert result["memory_audit"] == {
                "scope": "visible_claims_only",
                "visible_claim_count": 1,
                "level_counts": {"session": 0, "working": 1, "long_term": 0},
                "promote_eligible_count": 1,
                "demote_eligible_count": 1,
                "mixed_eligibility_count": 1,
                "auto_promoted_claim_count": 0,
            }
            assert result["claims"][0]["access_count"] == 5
            assert result["claims"][0]["last_accessed_at"] == "2026-03-01T00:00:00Z"
            claim_audit = result["claims"][0]["memory_audit"]
            assert claim_audit["eligible_actions"] == ["promote", "demote"]
            promote_action = claim_audit["actions"]["promote"]
            assert promote_action["eligible"] is True
            assert promote_action["suggested_next_level"] == "long_term"
            assert promote_action["decision_basis"]["matched_on"] == "access_count"
            assert promote_action["decision_basis"]["access_count"] == 5
            assert promote_action["decision_basis"]["promote_after_accesses"] == 3
            assert promote_action["decision_basis"]["promote_after_days"] == 3
            assert promote_action["decision_basis"]["confidence"] == 0.9
            assert promote_action["decision_basis"]["min_confidence_for_promote"] == 0.55
            assert promote_action["decision_basis"]["days_since_created"] >= 7
            demote_action = claim_audit["actions"]["demote"]
            assert demote_action["eligible"] is True
            assert demote_action["suggested_next_level"] == "session"
            assert demote_action["decision_basis"]["matched_on"] == "stale_days"
            assert demote_action["decision_basis"]["demote_after_days_no_access"] == 30
            assert demote_action["decision_basis"]["last_seen_at"] == "2026-03-01T00:00:00Z"
            assert demote_action["decision_basis"]["days_since_accessed"] >= 30
        finally:
            alias_path.unlink()

    def test_recall_person_memory_audit_opt_in_keeps_zero_visible_claim_summary(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        sample_claim.state = "flagged"
        db_session.commit()

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)

            result = mcp_server.eternal_recall_person(
                person_name="John",
                max_claims=10,
                include_memory_audit=True,
                track_access=False,
            )

            assert result["success"] is True
            assert result["claims"] == []
            assert result["memory_audit"] == {
                "scope": "visible_claims_only",
                "visible_claim_count": 0,
                "level_counts": {"session": 0, "working": 0, "long_term": 0},
                "promote_eligible_count": 0,
                "demote_eligible_count": 0,
                "mixed_eligibility_count": 0,
                "auto_promoted_claim_count": 0,
            }
        finally:
            alias_path.unlink()

    def test_recall_person_avoids_iter_all_full_scan(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)
            with (
                patch.object(
                    EvidenceStore,
                    "iter_all",
                    side_effect=AssertionError("iter_all should not be used in MCP recall"),
                ),
                patch.object(
                    ClaimStore,
                    "iter_all",
                    side_effect=AssertionError("iter_all should not be used in MCP recall"),
                ),
            ):
                result = mcp_server.eternal_recall_person(person_name="John", max_claims=10)

            assert result["success"] is True
            assert result["person_key"] == "person:john"
            assert result["claims"][0]["id"] == "claim-001"
            assert result["answer_contract"]["mode"] == "grounded"
        finally:
            alias_path.unlink()

    def test_recall_person_readonly_default(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        """Default track_access=False means recall is read-only."""
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)
            sample_claim.access_count = 5
            sample_claim.last_accessed_at = "2026-01-01T00:00:00Z"
            db_session.commit()

            result = mcp_server.eternal_recall_person(person_name="John", max_claims=10)

            assert result["success"] is True
            # access_count and last_accessed_at unchanged (read-only)
            assert result["claims"][0]["access_count"] == 5
            assert result["claims"][0]["last_accessed_at"] == "2026-01-01T00:00:00Z"
        finally:
            alias_path.unlink()

    def test_recall_person_track_access_updates(
        self,
        mock_get_sqlite_session,
        db_session: Session,
        sample_evidence: EvidenceORM,
        sample_claim: ClaimORM,
    ) -> None:
        """Explicit track_access=True updates access stats."""
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump({"person:john": ["John"]}, f, ensure_ascii=False)
            alias_path = Path(f.name)

        try:
            IdentityStore(db_session).import_aliases(path=alias_path)
            sample_claim.access_count = 0
            sample_claim.last_accessed_at = None
            db_session.commit()

            result = mcp_server.eternal_recall_person(
                person_name="John",
                max_claims=10,
                track_access=True,
            )

            assert result["success"] is True
            # access_count incremented (track_access=True)
            assert result["claims"][0]["access_count"] >= 1
            assert result["claims"][0]["last_accessed_at"] is not None
        finally:
            alias_path.unlink()


class TestMCPServerDatabaseErrorContract:
    """Verify tools return structured errors when database is missing."""

    def test_claim_list_returns_error_when_db_missing(self) -> None:
        class _BrokenCtx:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                raise FileNotFoundError("database not found")
            def __exit__(self, *a):
                pass

        with patch.object(mcp_server, "ServiceContext", _BrokenCtx):
            result = mcp_server.eternal_claim_list()

        assert result["success"] is False
        assert "database not found" in result["error"]

    def test_evidence_search_returns_error_when_db_missing(self) -> None:
        class _BrokenCtx:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                raise FileNotFoundError("database not found")
            def __exit__(self, *a):
                pass

        with patch.object(mcp_server, "ServiceContext", _BrokenCtx):
            result = mcp_server.eternal_evidence_search(query="test")

        assert result["success"] is False
        assert "database not found" in result["error"]

    def test_recall_person_returns_error_when_db_missing(self) -> None:
        class _BrokenCtx:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                raise FileNotFoundError("database not found")
            def __exit__(self, *a):
                pass

        with patch.object(mcp_server, "ServiceContext", _BrokenCtx):
            result = mcp_server.eternal_recall_person(person_name="John")

        assert result["success"] is False
        assert "database not found" in result["error"]


class TestMCPErrorHardening:
    """Test error_code field and unexpected exception handling."""

    def test_error_code_on_missing_db(self) -> None:
        class _BrokenCtx:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                raise FileNotFoundError("no db")
            def __exit__(self, *a):
                pass

        with patch.object(mcp_server, "ServiceContext", _BrokenCtx):
            result = mcp_server.eternal_claim_list()

        assert result["success"] is False
        assert result["error_code"] == "missing_resource"

    def test_error_code_on_invalid_depth(self, mock_get_sqlite_session: None) -> None:
        result = mcp_server.eternal_graph_neighbors(claim_id="x", depth=0)

        assert result["success"] is False
        assert result["error_code"] == "validation_error"

    def test_unexpected_db_error_returns_structured_error(self, mock_get_sqlite_session) -> None:
        from openeternal.infrastructure.db import claim_store

        with patch.object(
            claim_store.ClaimStore,
            "search",
            side_effect=RuntimeError("disk error"),
        ):
            result = mcp_server.eternal_claim_list()

        assert result["success"] is False
        assert result["error_code"] == "internal_error"
        assert "disk error" in result["error"]

    def test_unexpected_error_in_graph_explain(self, mock_get_sqlite_session) -> None:
        from openeternal.infrastructure.db import graph_store

        with patch.object(
            graph_store.GraphStore,
            "explain_neighbors",
            side_effect=RuntimeError("unexpected"),
        ):
            result = mcp_server.eternal_graph_explain(claim_id="x")

        assert result["success"] is False
        assert result["error_code"] == "internal_error"
        assert "unexpected" in result["error"]

    def test_unexpected_error_in_evidence_search(self, mock_get_sqlite_session) -> None:
        from openeternal.infrastructure.db import evidence_store

        with patch.object(
            evidence_store.EvidenceStore,
            "search",
            side_effect=RuntimeError("corrupt"),
        ):
            result = mcp_server.eternal_evidence_search(query="test")

        assert result["success"] is False
        assert result["error_code"] == "internal_error"
        assert "corrupt" in result["error"]


class TestMCPParameterContract:
    """Tests for MCP tool parameter-specific behavior contracts."""

    def test_claim_list_memory_level_filter(
        self, mock_get_sqlite_session, db_session: Session
    ) -> None:
        db_session.add(
            ClaimORM(
                id="claim-working",
                claim_type="fact",
                entity_key="person:self",
                content="working claim",
                confidence=0.9,
                evidence_ids='["ev-1"]',
                state="active",
                created_at="2026-01-01T00:00:00Z",
                memory_level="working",
            )
        )
        db_session.add(
            ClaimORM(
                id="claim-long-term",
                claim_type="fact",
                entity_key="person:self",
                content="long term claim",
                confidence=0.9,
                evidence_ids='["ev-1"]',
                state="active",
                created_at="2026-01-01T00:01:00Z",
                memory_level="long_term",
            )
        )
        db_session.commit()

        result = mcp_server.eternal_claim_list(memory_level="long_term")

        assert result["success"] is True
        assert result["count"] == 1
        assert result["claims"][0]["id"] == "claim-long-term"

    def test_claim_list_limit(self, mock_get_sqlite_session, db_session: Session) -> None:
        for i in range(5):
            db_session.add(
                ClaimORM(
                    id=f"claim-{i}",
                    claim_type="fact",
                    entity_key="person:self",
                    content=f"claim {i}",
                    confidence=0.9,
                    evidence_ids='["ev-1"]',
                    state="active",
                    created_at=f"2026-01-01T00:0{i}:00Z",
                    memory_level="working",
                )
            )
        db_session.commit()

        result = mcp_server.eternal_claim_list(limit=2)

        assert result["success"] is True
        assert result["count"] == 2
        assert len(result["claims"]) == 2

    def test_evidence_search_limit(self, mock_get_sqlite_session, db_session: Session) -> None:
        for i in range(5):
            db_session.add(
                EvidenceORM(
                    id=f"ev-{i}",
                    content=f"test evidence {i} about coffee",
                    source=f"test:file-{i}.txt",
                    captured_at="2026-01-01T00:00:00Z",
                    ingested_at="2026-01-01T00:00:00Z",
                    type="text",
                    metadata_json="{}",
                    is_deleted=0,
                )
            )
        db_session.commit()

        result = mcp_server.eternal_evidence_search(query="coffee", limit=2)

        assert result["success"] is True
        assert result["count"] <= 2
        assert len(result["evidence"]) <= 2

    def test_graph_explain_conflicts_rejects_depth_lt_1(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_explain_conflicts(claim_id="claim-001", depth=0)

        assert result["success"] is False
        assert "depth" in result["error"]

    def test_graph_paths_rejects_depth_lt_1(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_paths(
            source_claim_id="claim-001",
            target_claim_id="claim-001",
            depth=0,
        )

        assert result["success"] is False
        assert "depth" in result["error"]

    def test_graph_paths_rejects_max_paths_lt_1(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_paths(
            source_claim_id="claim-001",
            target_claim_id="claim-001",
            max_paths=0,
        )

        assert result["success"] is False
        assert "max_paths" in result["error"]

    def test_ingest_file_read_error(self, mock_get_sqlite_session, tmp_path: Path) -> None:
        result = mcp_server.eternal_ingest_file(file_path=str(tmp_path / "nonexistent.txt"))

        assert result["success"] is False
        # Security check may block first if tmp_path not in allowed roots
        assert result["error_code"] in ("permission_denied", "not_found")


class TestEternalTagPerson:
    """Test eternal_tag_person tool"""

    def test_tag_person_success(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM
    ) -> None:
        result = mcp_server.eternal_tag_person(
            evidence_id="ev-001",
            person_key="person:alice",
        )
        assert result["success"] is True
        assert result["evidence_id"] == "ev-001"
        assert result["person_key"] == "person:alice"
        assert result["remove"] is False

    def test_tag_person_remove(self, mock_get_sqlite_session, sample_evidence: EvidenceORM) -> None:
        # First add
        mcp_server.eternal_tag_person(
            evidence_id="ev-001",
            person_key="person:alice",
        )
        # Then remove
        result = mcp_server.eternal_tag_person(
            evidence_id="ev-001",
            person_key="person:alice",
            remove=True,
        )
        assert result["success"] is True
        assert result["remove"] is True

    def test_tag_person_evidence_not_found(self, mock_get_sqlite_session) -> None:
        result = mcp_server.eternal_tag_person(
            evidence_id="nonexistent",
            person_key="person:alice",
        )
        assert result["success"] is False
        assert result["error_code"] == "not_found"


class TestEternalClaimAdd:
    """Test eternal_claim_add tool"""

    def test_claim_add_success(self, mock_get_sqlite_session, sample_evidence: EvidenceORM) -> None:
        result = mcp_server.eternal_claim_add(
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee",
            evidence_id="ev-001",
            confidence=0.9,
        )
        assert result["success"] is True
        assert result["claim_type"] == "preference"
        assert result["entity_key"] == "person:alice"
        assert result["content"] == "Alice likes coffee"
        assert result["confidence"] == 0.9
        assert result["evidence_ids"] == ("ev-001",)

    def test_claim_add_evidence_not_found(self, mock_get_sqlite_session) -> None:
        result = mcp_server.eternal_claim_add(
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee",
            evidence_id="nonexistent",
        )
        assert result["success"] is False
        assert result["error_code"] == "not_found"

    def test_claim_add_invalid_confidence(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM
    ) -> None:
        result = mcp_server.eternal_claim_add(
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee",
            evidence_id="ev-001",
            confidence=1.5,
        )
        assert result["success"] is False
        assert result["error_code"] == "validation_error"

    def test_claim_add_persists(
        self, mock_get_sqlite_session, sample_evidence: EvidenceORM, db_session: Session
    ) -> None:
        result = mcp_server.eternal_claim_add(
            claim_type="fact",
            entity_key="user.location",
            content="Lives in Beijing",
            evidence_id="ev-001",
        )
        assert result["success"] is True
        # Verify persisted
        store = ClaimStore(db_session)
        claim = store.get_by_id(result["claim_id"])
        assert claim is not None
        assert claim.content == "Lives in Beijing"


class TestEternalGraphAddRelation:
    """Test eternal_graph_add_relation tool"""

    def test_add_relation_success(
        self, mock_get_sqlite_session, sample_claim: ClaimORM, db_session: Session
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="fact",
            entity_key="person:john",
            content="John works at Google",
            confidence=0.8,
            evidence_ids=json.dumps(["ev-001"]),
            state="active",
            created_at="2026-03-19T11:00:00Z",
            superseded_by=None,
            metadata_json="{}",
            memory_level="working",
        )
        db_session.add(claim2)
        db_session.commit()
        result = mcp_server.eternal_graph_add_relation(
            source_claim_id="claim-001",
            target_claim_id="claim-002",
            relation_type="RELATED_TO",
            confidence=0.7,
        )
        assert result["success"] is True
        assert "id" in result
        assert result["relation"]["relation_type"] == "RELATED_TO"

    def test_add_relation_invalid_type(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_add_relation(
            source_claim_id="claim-001",
            target_claim_id="claim-002",
            relation_type="INVALID",
        )
        assert result["success"] is False
        assert result["error_code"] == "validation_error"

    def test_add_relation_invalid_confidence(
        self, mock_get_sqlite_session, sample_claim: ClaimORM
    ) -> None:
        result = mcp_server.eternal_graph_add_relation(
            source_claim_id="claim-001",
            target_claim_id="claim-002",
            relation_type="RELATED_TO",
            confidence=2.0,
        )
        assert result["success"] is False
        assert result["error_code"] == "validation_error"

    def test_add_relation_with_evidence_ids(
        self, mock_get_sqlite_session, sample_claim: ClaimORM, db_session: Session
    ) -> None:
        claim2 = ClaimORM(
            id="claim-002",
            claim_type="fact",
            entity_key="person:john",
            content="John works at Google",
            confidence=0.8,
            evidence_ids=json.dumps(["ev-001"]),
            state="active",
            created_at="2026-03-19T11:00:00Z",
            superseded_by=None,
            metadata_json="{}",
            memory_level="working",
        )
        db_session.add(claim2)
        db_session.commit()
        result = mcp_server.eternal_graph_add_relation(
            source_claim_id="claim-001",
            target_claim_id="claim-002",
            relation_type="IMPLIES",
            confidence=0.6,
            evidence_ids="ev-001,ev-002",
        )
        assert result["success"] is True
        assert result["relation"]["relation_type"] == "IMPLIES"
