"""Contract tests for GraphStore.get_neighbor_traversals().

Tests the distance-annotated traversal semantics — direction filtering,
relation_type filtering, multi-hop depth, and error rejection paths.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.infrastructure.db.graph_store import GraphStore
from openeternal.infrastructure.db.models import Base, ClaimORM


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    sess = session_factory()
    yield sess
    sess.close()


@pytest.fixture
def store(db_session):
    return GraphStore(db_session)


def _seed_claims(db_session, *claim_ids: str) -> None:
    for cid in claim_ids:
        db_session.merge(
            ClaimORM(
                id=cid,
                claim_type="fact",
                entity_key=f"person:{cid}",
                content=f"claim {cid}",
                confidence=0.9,
                evidence_ids='["ev-1"]',
                state="active",
                created_at="2026-01-01T00:00:00Z",
                memory_level="working",
            )
        )
    db_session.commit()


def _add_relation(
    store: GraphStore,
    *,
    relation_id: str,
    source: str,
    target: str,
    rel_type: str = "RELATED_TO",
    confidence: float = 0.6,
):
    return store.add_relation(
        relation_id=relation_id,
        source_claim_id=source,
        target_claim_id=target,
        relation_type=rel_type,
        confidence=confidence,
        evidence_ids=["ev-1"],
        inferred_by="system",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )


class TestDirectionFilter:
    def test_outgoing_returns_only_source_relations(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2")
        _add_relation(store, relation_id="r2", source="c3", target="c1")

        results = store.get_neighbor_traversals("c1", direction="out")

        assert len(results) == 1
        assert results[0].relation.source_claim_id == "c1"
        assert results[0].relation.target_claim_id == "c2"
        assert results[0].distance == 1

    def test_incoming_returns_only_target_relations(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2")
        _add_relation(store, relation_id="r2", source="c3", target="c1")

        results = store.get_neighbor_traversals("c1", direction="in")

        assert len(results) == 1
        assert results[0].relation.source_claim_id == "c3"
        assert results[0].relation.target_claim_id == "c1"
        assert results[0].distance == 1

    def test_both_returns_incoming_and_outgoing(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2")
        _add_relation(store, relation_id="r2", source="c3", target="c1")

        results = store.get_neighbor_traversals("c1", direction="both")

        assert len(results) == 2
        relation_pairs = {(r.relation.source_claim_id, r.relation.target_claim_id) for r in results}
        assert ("c1", "c2") in relation_pairs
        assert ("c3", "c1") in relation_pairs


class TestRelationTypeFilter:
    def test_filters_by_relation_type(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="RELATED_TO")
        _add_relation(store, relation_id="r2", source="c1", target="c3", rel_type="IMPLIES")

        results = store.get_neighbor_traversals("c1", relation_type="IMPLIES")

        assert len(results) == 1
        assert results[0].relation.relation_type == "IMPLIES"
        assert results[0].relation.target_claim_id == "c3"

    def test_returns_empty_when_no_matching_type(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="RELATED_TO")

        results = store.get_neighbor_traversals("c1", relation_type="CONTRADICTS")

        assert results == []


class TestDepthTraversal:
    def test_depth_2_traverses_two_hops(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2")
        _add_relation(store, relation_id="r2", source="c2", target="c3")

        results = store.get_neighbor_traversals("c1", direction="out", depth=2)

        assert len(results) == 2
        distances = {r.relation.target_claim_id: r.distance for r in results}
        assert distances["c2"] == 1
        assert distances["c3"] == 2

    def test_depth_1_only_returns_immediate_neighbors(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2")
        _add_relation(store, relation_id="r2", source="c2", target="c3")

        results = store.get_neighbor_traversals("c1", direction="out", depth=1)

        assert len(results) == 1
        assert results[0].relation.target_claim_id == "c2"
        assert results[0].distance == 1


class TestRejectionPaths:
    def test_depth_less_than_1_raises(self, db_session, store):
        _seed_claims(db_session, "c1")

        with pytest.raises(ValueError, match="depth must be >= 1"):
            store.get_neighbor_traversals("c1", depth=0)

    def test_empty_graph_returns_empty(self, db_session, store):
        _seed_claims(db_session, "c1")

        results = store.get_neighbor_traversals("c1")

        assert results == []
