"""End-to-end graph integration tests.

Seeds claims and relations into a real SQLite DB, then invokes
graph CLI commands and verifies the output.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.graph_store import GraphStore
from openeternal.infrastructure.db.models import ClaimORM
from openeternal.utils.ids import generate_relation_id
from openeternal.utils.time import utc_now_iso

runner = CliRunner()


@pytest.fixture
def graph_db(tmp_path: Path) -> Path:
    """Seed a DB with claims and graph relations."""
    db_path = tmp_path / "graph-e2e.db"
    session = open_session(str(db_path))
    try:
        # Seed claims
        claims = [
            ("cl-001", "person_attribute", "person:alice", "Alice likes coffee every morning", 0.95),
            ("cl-002", "person_attribute", "person:alice", "Alice works at Google every day", 0.90),
            ("cl-003", "person_attribute", "person:bob", "Bob likes coffee every morning", 0.85),
            ("cl-004", "person_attribute", "person:alice", "Alice dislikes tea", 0.80),
        ]
        for cid, ctype, ekey, content, conf in claims:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type=ctype,
                    entity_key=ekey,
                    content=content,
                    confidence=conf,
                    evidence_ids="[]",
                    state="active",
                    created_at="2026-05-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()

        # Seed relations
        store = GraphStore(session)
        now = utc_now_iso()
        store.add_relation(
            relation_id=generate_relation_id(),
            source_claim_id="cl-001",
            target_claim_id="cl-003",
            relation_type="RELATED_TO",
            confidence=0.75,
            evidence_ids=[],
            inferred_by="system",
            created_at=now,
            updated_at=now,
        )
        store.add_relation(
            relation_id=generate_relation_id(),
            source_claim_id="cl-001",
            target_claim_id="cl-002",
            relation_type="RELATED_TO",
            confidence=0.80,
            evidence_ids=[],
            inferred_by="system",
            created_at=now,
            updated_at=now,
        )
        store.add_relation(
            relation_id=generate_relation_id(),
            source_claim_id="cl-004",
            target_claim_id="cl-001",
            relation_type="CONTRADICTS",
            confidence=0.70,
            evidence_ids=[],
            inferred_by="system",
            created_at=now,
            updated_at=now,
        )
        session.commit()
    finally:
        session.close()
    return db_path


def test_graph_neighbors_returns_relations(graph_db: Path) -> None:
    """Verify graph neighbors returns seeded relations."""
    result = runner.invoke(
        app, ["graph", "neighbors", "--claim-id", "cl-001", "--json", "--db", str(graph_db)]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["claim_id"] == "cl-001"
    assert payload["count"] >= 2
    relation_types = {r["relation_type"] for r in payload["relations"]}
    assert "RELATED_TO" in relation_types


def test_graph_neighbors_filter_by_relation(graph_db: Path) -> None:
    """Verify graph neighbors --relation filters correctly."""
    result = runner.invoke(
        app,
        [
            "graph", "neighbors", "--claim-id", "cl-001",
            "--relation", "RELATED_TO", "--json", "--db", str(graph_db),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    for rel in payload["relations"]:
        assert rel["relation_type"] == "RELATED_TO"


def test_graph_conflicts_detects_contradicts(graph_db: Path) -> None:
    """Verify graph conflicts detects CONTRADICTS relations."""
    result = runner.invoke(
        app, ["graph", "conflicts", "--claim-id", "cl-001", "--db", str(graph_db)]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["conflict_count"] >= 1


def test_graph_explain_returns_explanations(graph_db: Path) -> None:
    """Verify graph explain returns relation explanations."""
    result = runner.invoke(
        app, ["graph", "explain", "--claim-id", "cl-001", "--db", str(graph_db)]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["count"] >= 1
    assert isinstance(payload["explanations"], list)


def test_graph_stats_returns_overview(graph_db: Path) -> None:
    """Verify graph stats returns overview statistics."""
    result = runner.invoke(
        app, ["graph", "stats", "--db", str(graph_db), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert "total_active_claims" in payload
    assert "total_relations" in payload
    assert payload["total_active_claims"] >= 4
    assert payload["total_relations"] >= 3


def test_graph_audit_returns_quality_stats(graph_db: Path) -> None:
    """Verify graph audit returns relation quality statistics."""
    result = runner.invoke(
        app, ["graph", "audit", "--db", str(graph_db), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert "total" in payload
    assert payload["total"] >= 3
    assert "by_type" in payload
