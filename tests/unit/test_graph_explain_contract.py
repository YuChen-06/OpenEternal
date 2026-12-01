"""Contract tests for GraphStore.explain_neighbors() and explain_conflicts().

Tests the explanation output structure, direction filtering, relation_type
filtering, and conflict-only filtering — the read-side explanation surface
used by MCP graph_explain and graph_explain_conflicts.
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


class TestExplainNeighbors:
    def test_output_structure_has_required_fields(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2")

        results = store.explain_neighbors("c1")

        assert len(results) == 1
        entry = results[0]
        assert "relation" in entry
        assert "direction" in entry
        assert "source_claim" in entry
        assert "target_claim" in entry
        assert "explanation" in entry
        assert "support_mode" in entry
        assert "support_note" in entry
        assert "distance" in entry

    def test_outgoing_direction_label(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2")

        results = store.explain_neighbors("c1", direction="out")

        assert len(results) == 1
        assert results[0]["direction"] == "out"

    def test_incoming_direction_label(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c2", target="c1")

        results = store.explain_neighbors("c1", direction="in")

        assert len(results) == 1
        assert results[0]["direction"] == "in"

    def test_filters_by_relation_type(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="RELATED_TO")
        _add_relation(store, relation_id="r2", source="c1", target="c3", rel_type="IMPLIES")

        results = store.explain_neighbors("c1", relation_type="IMPLIES")

        assert len(results) == 1
        assert results[0]["relation"]["relation_type"] == "IMPLIES"

    def test_support_mode_is_speculative(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2")

        results = store.explain_neighbors("c1")

        assert results[0]["support_mode"] == "speculative"
        assert "inferred context" in results[0]["support_note"].lower()


class TestExplainConflicts:
    def test_returns_only_contradicts_relations(self, db_session, store):
        _seed_claims(db_session, "c1", "c2", "c3")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="CONTRADICTS")
        _add_relation(store, relation_id="r2", source="c1", target="c3", rel_type="RELATED_TO")

        results = store.explain_conflicts("c1")

        assert len(results) == 1
        assert results[0]["relation"]["relation_type"] == "CONTRADICTS"

    def test_returns_empty_when_no_conflicts(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="RELATED_TO")

        results = store.explain_conflicts("c1")

        assert results == []

    def test_output_structure_matches_explain_neighbors(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add_relation(store, relation_id="r1", source="c1", target="c2", rel_type="CONTRADICTS")

        results = store.explain_conflicts("c1")

        assert len(results) == 1
        entry = results[0]
        assert "relation" in entry
        assert "direction" in entry
        assert "source_claim" in entry
        assert "target_claim" in entry


class TestSummarizeConflictExplanations:
    def _make_explanation(
        self,
        *,
        relation_id: str,
        source_id: str,
        target_id: str,
        confidence: float = 0.6,
        distance: int = 1,
    ) -> dict:
        return {
            "relation": {
                "id": relation_id,
                "relation_type": "CONTRADICTS",
                "confidence": confidence,
            },
            "source_claim": {"id": source_id, "content": f"claim {source_id}"},
            "target_claim": {"id": target_id, "content": f"claim {target_id}"},
            "direction": "out",
            "distance": distance,
            "support_mode": "speculative",
            "support_note": "",
        }

    def test_single_counterparty(self, store):
        explanations = [
            self._make_explanation(
                relation_id="r1", source_id="c1", target_id="c2", confidence=0.7
            ),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert len(result) == 1
        assert result[0]["counterparty_claim_id"] == "c2"
        assert result[0]["conflict_count"] == 1
        assert result[0]["max_confidence"] == 0.7
        assert result[0]["distance"] == 1
        assert result[0]["relation_ids"] == ["r1"]

    def test_groups_by_counterparty(self, store):
        """Two relations to the same counterparty should be grouped."""
        explanations = [
            self._make_explanation(
                relation_id="r1", source_id="c1", target_id="c2", confidence=0.5
            ),
            self._make_explanation(
                relation_id="r2", source_id="c1", target_id="c2", confidence=0.8
            ),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert len(result) == 1
        assert result[0]["conflict_count"] == 2
        assert result[0]["max_confidence"] == 0.8
        assert result[0]["relation_ids"] == ["r1", "r2"]

    def test_distance_takes_minimum(self, store):
        explanations = [
            self._make_explanation(relation_id="r1", source_id="c1", target_id="c2", distance=3),
            self._make_explanation(relation_id="r2", source_id="c1", target_id="c2", distance=1),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert result[0]["distance"] == 1

    def test_multiple_counterparties(self, store):
        explanations = [
            self._make_explanation(
                relation_id="r1", source_id="c1", target_id="c2", confidence=0.7
            ),
            self._make_explanation(
                relation_id="r2", source_id="c1", target_id="c3", confidence=0.5
            ),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert len(result) == 2
        ids = {r["counterparty_claim_id"] for r in result}
        assert ids == {"c2", "c3"}

    def test_sorting_by_distance_then_confidence(self, store):
        """Should sort by distance ASC, then max_confidence DESC."""
        explanations = [
            self._make_explanation(
                relation_id="r1",
                source_id="c1",
                target_id="c2",
                distance=2,
                confidence=0.9,
            ),
            self._make_explanation(
                relation_id="r2",
                source_id="c1",
                target_id="c3",
                distance=1,
                confidence=0.5,
            ),
            self._make_explanation(
                relation_id="r3",
                source_id="c1",
                target_id="c4",
                distance=1,
                confidence=0.8,
            ),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert len(result) == 3
        # Distance 1 items first, sorted by confidence DESC
        assert result[0]["counterparty_claim_id"] == "c4"
        assert result[0]["distance"] == 1
        assert result[0]["max_confidence"] == 0.8
        assert result[1]["counterparty_claim_id"] == "c3"
        assert result[1]["distance"] == 1
        assert result[1]["max_confidence"] == 0.5
        # Distance 2 item last
        assert result[2]["counterparty_claim_id"] == "c2"
        assert result[2]["distance"] == 2

    def test_empty_explanations(self, store):
        result = store.summarize_conflict_explanations("c1", [])
        assert result == []

    def test_summary_text(self, store):
        explanations = [
            self._make_explanation(
                relation_id="r1", source_id="c1", target_id="c2", confidence=0.7
            ),
            self._make_explanation(
                relation_id="r2", source_id="c1", target_id="c2", confidence=0.5
            ),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert "c1" in result[0]["summary"]
        assert "c2" in result[0]["summary"]
        assert "2" in result[0]["summary"]

    def test_relation_ids_sorted(self, store):
        explanations = [
            self._make_explanation(relation_id="r-c", source_id="c1", target_id="c2"),
            self._make_explanation(relation_id="r-a", source_id="c1", target_id="c2"),
            self._make_explanation(relation_id="r-b", source_id="c1", target_id="c2"),
        ]
        result = store.summarize_conflict_explanations("c1", explanations)

        assert result[0]["relation_ids"] == ["r-a", "r-b", "r-c"]
