from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.migrations import CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM

runner = CliRunner()


def _apply_claim_relations_explicit_migration(db_path: str) -> None:
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )


def _seed_claims(db_path: str, *claim_ids: str) -> None:
    session = open_session(db_path)
    try:
        for claim_id in claim_ids:
            session.merge(
                ClaimORM(
                    id=claim_id,
                    claim_type="preference",
                    entity_key=f"person:{claim_id}",
                    content=f"seed {claim_id}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


def _seed_relation(
    db_path: str,
    *,
    relation_id: str,
    source_claim_id: str,
    target_claim_id: str,
    relation_type: str,
    confidence: float = 0.5,
    created_at: str = "2026-04-02T00:00:00Z",
) -> None:
    session = open_session(db_path)
    try:
        session.merge(
            ClaimRelationORM(
                id=relation_id,
                source_claim_id=source_claim_id,
                target_claim_id=target_claim_id,
                relation_type=relation_type,
                confidence=confidence,
                evidence_ids="[]",
                inferred_by="test",
                created_at=created_at,
                updated_at=created_at,
            )
        )
        session.commit()
    finally:
        session.close()


def test_graph_add_cli_returns_truthful_upsert_audit(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b")

    create_result = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-b",
            "--relation",
            "RELATED_TO",
            "--confidence",
            "0.4",
            "--evidence",
            "ev-001, ev-002",
            "--db",
            str(db_path),
        ],
    )
    assert create_result.exit_code == 0
    create_payload = json.loads(create_result.stdout)
    assert create_payload["created"] is True
    assert create_payload["updated"] is False
    assert create_payload["relation"]["confidence"] == 0.4
    assert create_payload["relation"]["evidence_ids"] == ["ev-001", "ev-002"]

    update_result = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-b",
            "--relation",
            "RELATED_TO",
            "--confidence",
            "0.9",
            "--evidence",
            "ev-003",
            "--db",
            str(db_path),
        ],
    )
    assert update_result.exit_code == 0
    update_payload = json.loads(update_result.stdout)
    assert update_payload["id"] == create_payload["id"]
    assert update_payload["created"] is False
    assert update_payload["updated"] is True
    assert update_payload["relation"]["id"] == create_payload["id"]
    assert update_payload["relation"]["confidence"] == 0.9
    assert update_payload["relation"]["evidence_ids"] == ["ev-001", "ev-002", "ev-003"]

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].id == create_payload["id"]
        assert relations[0].confidence == 0.9
        assert json.loads(relations[0].evidence_ids) == ["ev-001", "ev-002", "ev-003"]
    finally:
        session.close()


def test_graph_link_alias_supports_future_plan_flags(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-c")

    result = runner.invoke(
        app,
        [
            "graph",
            "link",
            "--from-claim-id",
            "claim-a",
            "--to-claim-id",
            "claim-c",
            "--relation",
            "IMPLIES",
            "--confidence",
            "0.8",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["created"] is True
    assert payload["relation"]["source_claim_id"] == "claim-a"
    assert payload["relation"]["target_claim_id"] == "claim-c"
    assert payload["relation"]["relation_type"] == "IMPLIES"


def test_graph_add_cli_rejects_missing_claim_endpoint(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a")

    result = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-missing",
            "--relation",
            "RELATED_TO",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["error"] == "failed to add relation"
    assert payload["reason"] == "missing_claim_endpoint"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert relations == []
    finally:
        session.close()


def test_graph_add_cli_surfaces_write_error_reason(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b")

    def _raise_write_error(*args, **kwargs):
        raise RuntimeError("simulated graph write failure")

    monkeypatch.setattr(
        "openeternal.cli.commands.graph.GraphStore.add_relation",
        _raise_write_error,
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-b",
            "--relation",
            "RELATED_TO",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["error"] == "failed to add relation"
    assert payload["reason"] == "write_error"
    assert payload["message"] == "simulated graph write failure"


def test_graph_add_cli_remains_idempotent_after_explicit_relation_migration(tmp_path) -> None:
    db_path = tmp_path / "graph-migrated.db"
    _seed_claims(str(db_path), "claim-a", "claim-b")
    _apply_claim_relations_explicit_migration(str(db_path))

    first = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-b",
            "--relation",
            "RELATED_TO",
            "--confidence",
            "0.4",
            "--evidence",
            "ev-001",
            "--db",
            str(db_path),
        ],
    )
    assert first.exit_code == 0
    first_payload = json.loads(first.stdout)
    assert first_payload["created"] is True

    second = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-b",
            "--relation",
            "RELATED_TO",
            "--confidence",
            "0.8",
            "--evidence",
            "ev-002",
            "--db",
            str(db_path),
        ],
    )
    assert second.exit_code == 0
    second_payload = json.loads(second.stdout)
    assert second_payload["created"] is False
    assert second_payload["updated"] is True
    assert second_payload["relation"]["id"] == first_payload["relation"]["id"]
    assert second_payload["relation"]["confidence"] == 0.8
    assert second_payload["relation"]["evidence_ids"] == ["ev-001", "ev-002"]


def test_graph_neighbors_cli_supports_depth(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    _seed_relation(
        str(db_path),
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        created_at="2026-04-02T00:00:00Z",
    )
    _seed_relation(
        str(db_path),
        relation_id="rel-002",
        source_claim_id="claim-b",
        target_claim_id="claim-c",
        relation_type="RELATED_TO",
        created_at="2026-04-02T00:01:00Z",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "neighbors",
            "--claim-id",
            "claim-a",
            "--direction",
            "out",
            "--depth",
            "2",
            "--json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["direction"] == "out"
    assert payload["depth"] == 2
    assert payload["count"] == 2
    assert [relation["id"] for relation in payload["relations"]] == ["rel-001", "rel-002"]


def test_graph_conflicts_cli_supports_depth(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    _seed_relation(
        str(db_path),
        relation_id="rel-101",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="CONTRADICTS",
        created_at="2026-04-02T00:00:00Z",
    )
    _seed_relation(
        str(db_path),
        relation_id="rel-102",
        source_claim_id="claim-b",
        target_claim_id="claim-c",
        relation_type="CONTRADICTS",
        created_at="2026-04-02T00:01:00Z",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "conflicts",
            "--claim-id",
            "claim-a",
            "--depth",
            "2",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["depth"] == 2
    assert payload["conflict_count"] == 2
    assert [relation["id"] for relation in payload["conflicts"]] == ["rel-101", "rel-102"]


def test_graph_neighbors_missing_db_does_not_create_database(tmp_path) -> None:
    db_path = tmp_path / "missing-graph.db"

    result = runner.invoke(
        app,
        [
            "graph",
            "neighbors",
            "--claim-id",
            "claim-a",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "database not found" in result.output
    assert db_path.exists() is False


def test_graph_explain_cli_returns_relation_explanations(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b")
    session = open_session(str(db_path))
    try:
        claim_a = session.query(ClaimORM).filter(ClaimORM.id == "claim-a").one()
        claim_b = session.query(ClaimORM).filter(ClaimORM.id == "claim-b").one()
        claim_a.content = "Alice likes coffee after work"
        claim_b.content = "Alice buys coffee beans every weekend"
        claim_a.entity_key = "person:alice"
        claim_b.entity_key = "person:alice"
        session.commit()
    finally:
        session.close()
    _seed_relation(
        str(db_path),
        relation_id="rel-201",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "explain",
            "--claim-id",
            "claim-a",
            "--depth",
            "1",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["count"] == 1
    assert payload["explanations"][0]["direction"] == "out"
    assert "Alice likes coffee after work" in payload["explanations"][0]["explanation"]
    assert payload["explanations"][0]["source_claim"]["id"] == "claim-a"
    assert payload["explanations"][0]["support_mode"] == "speculative"
    assert "grounded fact" in payload["explanations"][0]["support_note"]


def test_graph_explain_conflicts_cli_returns_conflict_explanations(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b")
    session = open_session(str(db_path))
    try:
        claim_a = session.query(ClaimORM).filter(ClaimORM.id == "claim-a").one()
        claim_b = session.query(ClaimORM).filter(ClaimORM.id == "claim-b").one()
        claim_a.content = "Alice drinks coffee every morning"
        claim_b.content = "Alice does not drink coffee every morning"
        claim_a.entity_key = "person:alice"
        claim_b.entity_key = "person:alice"
        session.commit()
    finally:
        session.close()
    _seed_relation(
        str(db_path),
        relation_id="rel-202",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="CONTRADICTS",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "explain-conflicts",
            "--claim-id",
            "claim-a",
            "--depth",
            "1",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["conflict_count"] == 1
    assert payload["conflict_group_count"] == 1
    assert payload["conflict_groups"][0]["counterparty_claim_id"] == "claim-b"
    assert "negation mismatch" in payload["conflicts"][0]["explanation"]
    assert payload["conflicts"][0]["support_mode"] == "speculative"


def test_graph_paths_cli_returns_path_explanations(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    session = open_session(str(db_path))
    try:
        claim_a = session.query(ClaimORM).filter(ClaimORM.id == "claim-a").one()
        claim_b = session.query(ClaimORM).filter(ClaimORM.id == "claim-b").one()
        claim_c = session.query(ClaimORM).filter(ClaimORM.id == "claim-c").one()
        claim_a.content = "Alice likes coffee"
        claim_b.content = "Alice buys coffee beans"
        claim_c.content = "Alice works remotely"
        for claim in (claim_a, claim_b, claim_c):
            claim.entity_key = "person:alice"
        session.commit()
    finally:
        session.close()
    _seed_relation(
        str(db_path),
        relation_id="rel-301",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
    )
    _seed_relation(
        str(db_path),
        relation_id="rel-302",
        source_claim_id="claim-b",
        target_claim_id="claim-c",
        relation_type="IMPLIES",
        created_at="2026-04-02T00:01:00Z",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "paths",
            "--from-claim-id",
            "claim-a",
            "--to-claim-id",
            "claim-c",
            "--depth",
            "3",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["path_count"] == 1
    assert payload["paths"][0]["rank"] == 1
    assert payload["paths"][0]["hop_count"] == 2
    assert payload["paths"][0]["node_path"] == ["claim-a", "claim-b", "claim-c"]
    assert payload["paths"][0]["relation_path"] == ["RELATED_TO", "IMPLIES"]
    assert payload["paths"][0]["steps"][0]["relation"]["id"] == "rel-301"
    assert payload["paths"][0]["support_mode"] == "speculative"
    assert payload["paths"][0]["steps"][0]["support_mode"] == "speculative"


@pytest.mark.parametrize(
    ("args", "expected_fragment"),
    [
        (
            [
                "graph",
                "link",
                "--source",
                "claim-a",
                "--target",
                "claim-b",
                "--relation",
                "INVALID",
                "--db",
                "graph.db",
            ],
            "--relation",
        ),
        (
            [
                "graph",
                "neighbors",
                "--claim-id",
                "claim-a",
                "--direction",
                "sideways",
                "--db",
                "graph.db",
            ],
            "--direction",
        ),
        (
            [
                "graph",
                "link",
                "--source",
                "claim-a",
                "--target",
                "claim-b",
                "--relation",
                "RELATED_TO",
                "--confidence",
                "1.5",
                "--db",
                "graph.db",
            ],
            "--confidence",
        ),
    ],
)
def test_graph_cli_rejects_invalid_parameters(args: list[str], expected_fragment: str) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    assert expected_fragment in result.output


# ---------------------------------------------------------------------------
# graph audit
# ---------------------------------------------------------------------------


def test_graph_audit_empty(tmp_path: object) -> None:
    """graph audit on empty DB shows zero total."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "audit.db")
    prepare_database(db_path)
    result = runner.invoke(app, ["graph", "audit", "--db", db_path])
    assert result.exit_code == 0
    assert "Total relations: 0" in result.output


def test_graph_audit_with_relations(tmp_path: object) -> None:
    """graph audit shows relation statistics."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "audit.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-1",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="IMPLIES",
        confidence=0.8,
    )
    result = runner.invoke(app, ["graph", "audit", "--db", db_path])
    assert result.exit_code == 0
    assert "Total relations: 1" in result.output
    assert "IMPLIES: 1" in result.output


def test_graph_audit_json_output(tmp_path: object) -> None:
    """graph audit --json outputs structured JSON."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "audit.db")
    prepare_database(db_path)
    result = runner.invoke(app, ["graph", "audit", "--json", "--db", db_path])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "total" in data
    assert "by_type" in data
    assert data["total"] == 0


def test_graph_explain_json_output(tmp_path: object) -> None:
    """graph explain outputs structured JSON by default."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "explain-json.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="IMPLIES",
        confidence=0.8,
    )

    result = runner.invoke(
        app,
        ["graph", "explain", "--claim-id", "claim-a", "--db", db_path],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "explanations" in data
    assert data["count"] >= 1


def test_graph_paths_json_output(tmp_path: object) -> None:
    """graph paths outputs structured JSON by default."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "paths-json.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="IMPLIES",
        confidence=0.8,
    )

    result = runner.invoke(
        app,
        ["graph", "paths", "--source", "claim-a", "--target", "claim-b", "--db", db_path],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "paths" in data
    assert data["path_count"] >= 1


def test_graph_neighbors_json_output(tmp_path: object) -> None:
    """graph neighbors outputs structured JSON by default."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "neighbors-json.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.7,
    )

    result = runner.invoke(
        app,
        ["graph", "neighbors", "--claim-id", "claim-a", "--json", "--db", db_path],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "relations" in data
    assert data["count"] >= 1


def test_graph_stats_cli_basic(tmp_path: object) -> None:
    """graph stats shows overall graph statistics."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "stats.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b", "claim-c")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.7,
    )
    _seed_relation(
        db_path,
        relation_id="rel-002",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="IMPLIES",
        confidence=0.8,
    )

    result = runner.invoke(app, ["graph", "stats", "--db", db_path])
    assert result.exit_code == 0
    assert "Active claims: 3" in result.output
    assert "Total relations: 2" in result.output
    assert "coverage" in result.output


def test_graph_stats_cli_json(tmp_path: object) -> None:
    """graph stats --json outputs valid JSON with expected fields."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "stats-json.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.7,
    )

    result = runner.invoke(app, ["graph", "stats", "--json", "--db", db_path])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["total_active_claims"] == 2
    assert data["total_relations"] == 1
    assert data["claims_with_relations"] == 2
    assert data["coverage_pct"] == 100.0
    assert isinstance(data["top_connected_claims"], list)


def test_graph_stats_cli_empty_graph(tmp_path: object) -> None:
    """graph stats on empty graph shows zero stats."""
    from pathlib import Path

    db_path = str(Path(str(tmp_path)) / "stats-empty.db")
    prepare_database(db_path)

    result = runner.invoke(app, ["graph", "stats", "--json", "--db", db_path])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["total_active_claims"] == 0
    assert data["total_relations"] == 0
    assert data["coverage_pct"] == 0.0


def test_graph_neighbors_direction_in(tmp_path) -> None:
    """graph neighbors --direction in returns incoming relations."""
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    _seed_relation(
        str(db_path),
        relation_id="rel-in-001",
        source_claim_id="claim-b",
        target_claim_id="claim-a",
        relation_type="RELATED_TO",
    )
    _seed_relation(
        str(db_path),
        relation_id="rel-in-002",
        source_claim_id="claim-c",
        target_claim_id="claim-a",
        relation_type="IMPLIES",
    )

    result = runner.invoke(
        app,
        [
            "graph",
            "neighbors",
            "--claim-id",
            "claim-a",
            "--direction",
            "in",
            "--json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["direction"] == "in"
    assert payload["count"] == 2
    ids = [r["id"] for r in payload["relations"]]
    assert "rel-in-001" in ids
    assert "rel-in-002" in ids


def test_graph_paths_no_path_exists(tmp_path) -> None:
    """graph paths with no connecting path returns empty paths list."""
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    session = open_session(str(db_path))
    try:
        for cid in ("claim-a", "claim-b", "claim-c"):
            claim = session.query(ClaimORM).filter(ClaimORM.id == cid).one()
            claim.entity_key = "person:alice"
        session.commit()
    finally:
        session.close()
    # No relations seeded — claims are disconnected

    result = runner.invoke(
        app,
        [
            "graph",
            "paths",
            "--from-claim-id",
            "claim-a",
            "--to-claim-id",
            "claim-c",
            "--depth",
            "3",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["path_count"] == 0
    assert payload["paths"] == []


def test_graph_add_self_referential_relation(tmp_path) -> None:
    """graph add with source == target should succeed (self-loop)."""
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a")

    result = runner.invoke(
        app,
        [
            "graph",
            "add",
            "--source",
            "claim-a",
            "--target",
            "claim-a",
            "--relation",
            "RELATED_TO",
            "--confidence",
            "0.5",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["created"] is True
    assert payload["relation"]["source_claim_id"] == "claim-a"
    assert payload["relation"]["target_claim_id"] == "claim-a"


def test_graph_prune_dry_run(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                ClaimRelationORM(
                    id="r-high",
                    source_claim_id="claim-a",
                    target_claim_id="claim-b",
                    relation_type="RELATED_TO",
                    confidence=0.9,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-04-01T00:00:00Z",
                    updated_at="2026-04-01T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="r-low",
                    source_claim_id="claim-a",
                    target_claim_id="claim-c",
                    relation_type="RELATED_TO",
                    confidence=0.5,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-04-01T00:00:01Z",
                    updated_at="2026-04-01T00:00:01Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["graph", "prune", "--min-confidence", "0.65", "--db", str(db_path), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["pruned_count"] == 1
    assert payload["remaining_count"] == 1  # would remain after pruning (2 total - 1 pruned)
    assert payload["dry_run"] is True


def test_graph_prune_execute(tmp_path) -> None:
    db_path = tmp_path / "graph.db"
    _seed_claims(str(db_path), "claim-a", "claim-b", "claim-c")
    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                ClaimRelationORM(
                    id="r-high",
                    source_claim_id="claim-a",
                    target_claim_id="claim-b",
                    relation_type="RELATED_TO",
                    confidence=0.9,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-04-01T00:00:00Z",
                    updated_at="2026-04-01T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="r-low",
                    source_claim_id="claim-a",
                    target_claim_id="claim-c",
                    relation_type="RELATED_TO",
                    confidence=0.5,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at="2026-04-01T00:00:01Z",
                    updated_at="2026-04-01T00:00:01Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["graph", "prune", "--min-confidence", "0.65", "--execute", "--db", str(db_path), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["pruned_count"] == 1
    assert payload["remaining_count"] == 1
    assert payload["dry_run"] is False


def test_graph_neighbors_no_json_plain_text(tmp_path) -> None:
    """graph neighbors --no-json outputs plain text."""
    db_path = str(tmp_path / "neighbors-plain.db")
    prepare_database(db_path)
    _apply_claim_relations_explicit_migration(db_path)
    _seed_claims(db_path, "claim-a", "claim-b")
    _seed_relation(
        db_path,
        relation_id="rel-001",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.7,
    )

    result = runner.invoke(
        app,
        ["graph", "neighbors", "--claim-id", "claim-a", "--db", db_path, "--no-json"],
    )
    assert result.exit_code == 0
    assert "Neighbors of claim-a" in result.output
    assert "RELATED_TO" in result.output
    assert "claim-a -> claim-b" in result.output


def test_graph_app_help_text() -> None:
    """graph --help shows top-level help text."""
    result = runner.invoke(app, ["graph", "--help"])
    assert result.exit_code == 0
    assert "Claim graph operations" in result.output
