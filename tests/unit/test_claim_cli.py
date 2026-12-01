from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import ClaimORM, PersonORM

runner = CliRunner()


def _seed_claim(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="claim-001",
                claim_type="preference",
                entity_key="person:test",
                content="seed claim",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()


def test_claim_list_reads_existing_db(tmp_path: Path) -> None:
    db_path = tmp_path / "claim.db"
    _seed_claim(db_path)

    result = runner.invoke(app, ["claim", "list", "--db", str(db_path), "--json"])

    assert result.exit_code == 0
    payload = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert len(payload) == 1
    assert payload[0]["id"] == "claim-001"


def test_claim_list_missing_db_does_not_create_database(tmp_path: Path) -> None:
    db_path = tmp_path / "missing-claim.db"

    result = runner.invoke(app, ["claim", "list", "--db", str(db_path), "--json"])

    assert result.exit_code != 0
    assert "database not found" in result.output
    assert db_path.exists() is False


def _seed_evidence(db_path: Path) -> None:
    from openeternal.core.evidence.factory import new_evidence
    from openeternal.infrastructure.db.evidence_store import EvidenceStore

    session = open_session(str(db_path))
    try:
        store = EvidenceStore(session)
        ev = new_evidence(
            content="Alice likes coffee",
            source="test://ev-001",
            captured_at="2026-05-07T00:00:00Z",
            ingested_at="2026-05-07T00:00:00Z",
            type="text",
            metadata_json={},
        )
        ev = ev.__class__(
            id="ev-001",
            content=ev.content,
            source=ev.source,
            captured_at=ev.captured_at,
            ingested_at=ev.ingested_at,
            type=ev.type,
            metadata_json=ev.metadata_json,
            is_deleted=ev.is_deleted,
            deleted_at=ev.deleted_at,
        )
        store.upsert_many([ev])
        session.commit()
    finally:
        session.close()


def test_claim_add_success(tmp_path: Path) -> None:
    db_path = tmp_path / "add.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "claim",
            "add",
            "--db",
            str(db_path),
            "--type",
            "preference",
            "--entity-key",
            "person:alice",
            "--content",
            "Alice likes coffee",
            "--evidence-id",
            "ev-001",
            "--confidence",
            "0.85",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Created claim" in result.output
    assert "person:alice" in result.output
    assert "0.85" in result.output


def test_claim_add_evidence_not_found(tmp_path: Path) -> None:
    db_path = tmp_path / "add-missing.db"
    # Create DB with no evidence
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        [
            "claim",
            "add",
            "--db",
            str(db_path),
            "--type",
            "fact",
            "--entity-key",
            "user.location",
            "--content",
            "Lives in Beijing",
            "--evidence-id",
            "nonexistent",
        ],
    )
    assert result.exit_code != 0
    assert "Evidence not found" in result.output


def test_claim_add_persists(tmp_path: Path) -> None:
    db_path = tmp_path / "add-persist.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "claim",
            "add",
            "--db",
            str(db_path),
            "--type",
            "identity",
            "--entity-key",
            "person:bob",
            "--content",
            "Bob is a teacher",
            "--evidence-id",
            "ev-001",
        ],
    )
    assert result.exit_code == 0, result.output

    # Verify persisted
    session = open_session(str(db_path))
    try:
        claims = session.query(ClaimORM).filter_by(entity_key="person:bob").all()
        assert len(claims) == 1
        assert claims[0].content == "Bob is a teacher"
        assert claims[0].claim_type == "identity"
    finally:
        session.close()


def _seed_claims_with_dates(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        for cid, date in [
            ("claim-old", "2026-01-15T00:00:00Z"),
            ("claim-mid", "2026-03-15T00:00:00Z"),
            ("claim-new", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="preference",
                    entity_key="person:test",
                    content=f"Claim from {cid}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at=date,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


def test_claim_list_since_filters_claims(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-temporal.db"
    _seed_claims_with_dates(db_path)

    result = runner.invoke(
        app,
        ["claim", "list", "--db", str(db_path), "--since", "2026-02-01", "--json"],
    )

    assert result.exit_code == 0
    payload = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    ids = [p["id"] for p in payload]
    assert "claim-old" not in ids
    assert "claim-mid" in ids
    assert "claim-new" in ids


def test_claim_list_until_filters_claims(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-temporal.db"
    _seed_claims_with_dates(db_path)

    result = runner.invoke(
        app,
        ["claim", "list", "--db", str(db_path), "--until", "2026-04-30", "--json"],
    )

    assert result.exit_code == 0
    payload = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    ids = [p["id"] for p in payload]
    assert "claim-old" in ids
    assert "claim-mid" in ids
    assert "claim-new" not in ids


def test_claim_list_since_until_combined(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-temporal.db"
    _seed_claims_with_dates(db_path)

    result = runner.invoke(
        app,
        [
            "claim",
            "list",
            "--db",
            str(db_path),
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    ids = [p["id"] for p in payload]
    assert ids == ["claim-mid"]


def test_claim_export_since_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-export.db"
    _seed_claims_with_dates(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "claim",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--since",
            "2026-02-01",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert "claim-old" not in ids
    assert "claim-mid" in ids
    assert "claim-new" in ids


def test_claim_export_until_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-export.db"
    _seed_claims_with_dates(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "claim",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert "claim-old" in ids
    assert "claim-mid" in ids
    assert "claim-new" not in ids


def test_claim_export_since_until_combined(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-export.db"
    _seed_claims_with_dates(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "claim",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids == ["claim-mid"]


def test_claim_audit_no_orphans(tmp_path: Path) -> None:
    """claim audit should report no orphans when all person claims are linked."""
    db_path = tmp_path / "audit.db"
    session = open_session(str(db_path))
    try:
        session.add(
            PersonORM(id="person:alice", display_name="Alice", created_at="2026-01-01T00:00:00Z")
        )
        session.add(
            ClaimORM(
                id="claim-ok",
                claim_type="fact",
                entity_key="person:alice",
                content="Good",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["claim", "audit", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "No orphan claims" in result.output


def test_claim_audit_finds_orphans(tmp_path: Path) -> None:
    """claim audit should report orphan claims."""
    db_path = tmp_path / "audit.db"
    session = open_session(str(db_path))
    try:
        session.add(
            PersonORM(id="person:alice", display_name="Alice", created_at="2026-01-01T00:00:00Z")
        )
        session.add(
            ClaimORM(
                id="claim-linked",
                claim_type="fact",
                entity_key="person:alice",
                content="Linked",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.add(
            ClaimORM(
                id="claim-orphan",
                claim_type="fact",
                entity_key="person:ghost",
                content="Orphan",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["claim", "audit", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "1 orphan claims" in result.output
    assert "person:ghost" in result.output


def test_claim_audit_json_output(tmp_path: Path) -> None:
    """claim audit --json should output valid JSON."""
    db_path = tmp_path / "audit.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="claim-orphan",
                claim_type="fact",
                entity_key="person:ghost",
                content="Orphan",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["claim", "audit", "--db", str(db_path), "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["count"] == 1
    assert data["orphan_claims"][0]["entity_key"] == "person:ghost"


def test_claim_audit_fix_orphans_dry_run(tmp_path: Path) -> None:
    """claim audit --fix-orphans --dry-run should show fixes without writing."""
    db_path = tmp_path / "audit.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="claim-orphan",
                claim_type="fact",
                entity_key="person:ghost",
                content="Orphan",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app, ["claim", "audit", "--db", str(db_path), "--fix-orphans", "--dry-run"]
    )
    assert result.exit_code == 0
    assert "DRY-RUN" in result.output
    assert "person:ghost" in result.output


def test_claim_audit_fix_orphans_executes(tmp_path: Path) -> None:
    """claim audit --fix-orphans should create person rows."""
    db_path = tmp_path / "audit.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="claim-orphan",
                claim_type="fact",
                entity_key="person:ghost",
                content="Orphan",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["claim", "audit", "--db", str(db_path), "--fix-orphans"])
    assert result.exit_code == 0
    assert "EXECUTED" in result.output
    assert "person:ghost" in result.output

    # Verify person was created
    session = open_session(str(db_path), readonly=True)
    try:
        person = session.get(PersonORM, "person:ghost")
        assert person is not None
        assert person.display_name == "ghost"
    finally:
        session.close()


def test_claim_stats_output(tmp_path: Path) -> None:
    """claim stats should display aggregate statistics."""
    db_path = tmp_path / "stats.db"
    _seed_claim(db_path)
    result = runner.invoke(app, ["claim", "stats", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "Total claims:" in result.output
    assert "By state:" in result.output


def test_claim_stats_json_output(tmp_path: Path) -> None:
    """claim stats --json should output valid JSON."""
    db_path = tmp_path / "stats.db"
    _seed_claim(db_path)
    result = runner.invoke(app, ["claim", "stats", "--db", str(db_path), "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "total" in data
    assert data["total"] >= 1


def test_claim_search_finds_by_keyword(tmp_path: Path) -> None:
    """claim search --query should find matching claims."""
    db_path = tmp_path / "search.db"
    _seed_claim(db_path)
    result = runner.invoke(app, ["claim", "search", "--db", str(db_path), "--query", "seed"])
    assert result.exit_code == 0
    assert "claim-001" in result.output


def test_claim_search_no_match(tmp_path: Path) -> None:
    """claim search with no match should report empty."""
    db_path = tmp_path / "search.db"
    _seed_claim(db_path)
    result = runner.invoke(app, ["claim", "search", "--db", str(db_path), "--query", "nonexistent"])
    assert result.exit_code == 0
    assert "No claims found" in result.output


def test_claim_search_json_output(tmp_path: Path) -> None:
    """claim search --json should output valid JSON."""
    db_path = tmp_path / "search.db"
    _seed_claim(db_path)
    result = runner.invoke(
        app, ["claim", "search", "--db", str(db_path), "--query", "seed", "--json"]
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert len(data) >= 1
    assert data[0]["id"] == "claim-001"


def _seed_claims_with_states(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        for cid, state in [
            ("claim-active", "active"),
            ("claim-flagged", "flagged"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="preference",
                    entity_key="person:test",
                    content=f"Claim {state}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state=state,
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


def test_claim_list_state_filter(tmp_path: Path) -> None:
    db_path = tmp_path / "claim-state.db"
    _seed_claims_with_states(db_path)

    result = runner.invoke(
        app, ["claim", "list", "--db", str(db_path), "--state", "active", "--json"]
    )

    assert result.exit_code == 0
    payload = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    ids = [p["id"] for p in payload]
    assert "claim-active" in ids
    assert "claim-flagged" not in ids


def test_claim_search_empty_results_json(tmp_path: Path) -> None:
    db_path = tmp_path / "search-empty.db"
    _seed_claim(db_path)
    result = runner.invoke(
        app,
        ["claim", "search", "--db", str(db_path), "--query", "nonexistent", "--json"],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data == []


def test_claim_add_default_confidence(tmp_path: Path) -> None:
    db_path = tmp_path / "add-default.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "claim",
            "add",
            "--db",
            str(db_path),
            "--type",
            "preference",
            "--entity-key",
            "person:alice",
            "--content",
            "Alice likes tea",
            "--evidence-id",
            "ev-001",
        ],
    )
    assert result.exit_code == 0, result.output

    session = open_session(str(db_path))
    try:
        claims = (
            session.query(ClaimORM)
            .filter_by(entity_key="person:alice", content="Alice likes tea")
            .all()
        )
        assert len(claims) == 1
        assert claims[0].confidence > 0
    finally:
        session.close()


def test_claim_stats_empty_db(tmp_path: Path) -> None:
    db_path = tmp_path / "stats-empty.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(app, ["claim", "stats", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "Total claims: 0" in result.output


def test_claim_show_existing(tmp_path: Path) -> None:
    """claim show returns full details for an existing claim."""
    db_path = tmp_path / "show.db"
    _seed_claim(db_path)

    result = runner.invoke(app, ["claim", "show", "claim-001", "--db", str(db_path)])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["id"] == "claim-001"
    assert payload["claim_type"] == "preference"
    assert payload["entity_key"] == "person:test"
    assert payload["content"] == "seed claim"
    assert payload["state"] == "active"
    assert payload["confidence"] == 0.9
    assert payload["evidence_ids"] == ["ev-001"]


def test_claim_show_not_found(tmp_path: Path) -> None:
    """claim show exits 1 when claim does not exist."""
    db_path = tmp_path / "show-missing.db"
    _seed_claim(db_path)

    result = runner.invoke(app, ["claim", "show", "nonexistent", "--db", str(db_path)])

    assert result.exit_code == 1
    assert "Claim not found" in result.output


def test_claim_update_state_valid(tmp_path: Path) -> None:
    """claim update-state changes claim state."""
    db_path = tmp_path / "update-state.db"
    _seed_claim(db_path)

    result = runner.invoke(
        app, ["claim", "update-state", "claim-001", "flagged", "--db", str(db_path)]
    )

    assert result.exit_code == 0
    assert "Updated claim claim-001 state to flagged" in result.stdout

    session = open_session(str(db_path))
    try:
        claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        assert claim.state == "flagged"
    finally:
        session.close()


def test_claim_update_state_invalid(tmp_path: Path) -> None:
    """claim update-state rejects invalid state values."""
    db_path = tmp_path / "update-invalid.db"
    _seed_claim(db_path)

    result = runner.invoke(
        app, ["claim", "update-state", "claim-001", "bogus", "--db", str(db_path)]
    )

    assert result.exit_code == 1
    assert "Invalid state" in result.output


def test_claim_update_state_not_found(tmp_path: Path) -> None:
    """claim update-state exits 1 when claim does not exist."""
    db_path = tmp_path / "update-missing.db"
    _seed_claim(db_path)

    result = runner.invoke(
        app, ["claim", "update-state", "nonexistent", "flagged", "--db", str(db_path)]
    )

    assert result.exit_code == 1


def _seed_flagged_claims(db_path: Path) -> None:
    """Seed flagged claims with varying confidence levels."""
    from openeternal.infrastructure.db.connection import prepare_database

    prepare_database(db_path)
    session = open_session(str(db_path))
    try:
        # Low confidence flagged (should be auto-superseded)
        session.add(
            ClaimORM(
                id="flag-low-001",
                claim_type="event",
                entity_key="person:alice",
                content="Alice went to Paris",
                confidence=0.1,
                evidence_ids='["ev-001"]',
                state="flagged",
                created_at="2026-04-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        # Mid confidence flagged (should NOT be auto-superseded with default threshold)
        session.add(
            ClaimORM(
                id="flag-mid-001",
                claim_type="preference",
                entity_key="person:bob",
                content="Bob likes tea",
                confidence=0.35,
                evidence_ids='["ev-002"]',
                state="flagged",
                created_at="2026-04-02T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        # Active claim (should not be touched)
        session.add(
            ClaimORM(
                id="active-001",
                claim_type="preference",
                entity_key="person:carol",
                content="Carol likes coffee",
                confidence=0.9,
                evidence_ids='["ev-003"]',
                state="active",
                created_at="2026-04-03T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()


def test_review_flags_shows_summary(tmp_path: Path) -> None:
    """review-flags shows flagged claim summary."""
    db_path = tmp_path / "review-flags.db"
    _seed_flagged_claims(db_path)

    result = runner.invoke(app, ["claim", "review-flags", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "Flagged claims: 2" in result.output
    assert "confidence < 0.2" in result.output


def test_review_flags_dry_run(tmp_path: Path) -> None:
    """review-flags --dry-run does not modify database."""
    db_path = tmp_path / "review-flags-dry.db"
    _seed_flagged_claims(db_path)

    result = runner.invoke(
        app, ["claim", "review-flags", "--db", str(db_path), "--dry-run"]
    )

    assert result.exit_code == 0
    assert "dry-run" in result.output.lower()
    assert "Would supersede 1" in result.output

    # Verify no claims were actually changed
    session = open_session(str(db_path))
    try:
        claim = session.query(ClaimORM).filter_by(id="flag-low-001").one()
        assert claim.state == "flagged"
    finally:
        session.close()


def test_review_flags_cleans_up(tmp_path: Path) -> None:
    """review-flags supersedes low-confidence flagged claims."""
    db_path = tmp_path / "review-flags-clean.db"
    _seed_flagged_claims(db_path)

    result = runner.invoke(app, ["claim", "review-flags", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "Superseded 1" in result.output

    # Verify low-confidence claim was superseded
    session = open_session(str(db_path))
    try:
        low_claim = session.query(ClaimORM).filter_by(id="flag-low-001").one()
        assert low_claim.state == "superseded"
        mid_claim = session.query(ClaimORM).filter_by(id="flag-mid-001").one()
        assert mid_claim.state == "flagged"
        active_claim = session.query(ClaimORM).filter_by(id="active-001").one()
        assert active_claim.state == "active"
    finally:
        session.close()


def test_review_flags_json_output(tmp_path: Path) -> None:
    """review-flags --json outputs structured data."""
    db_path = tmp_path / "review-flags-json.db"
    _seed_flagged_claims(db_path)

    result = runner.invoke(
        app, ["claim", "review-flags", "--db", str(db_path), "--json"]
    )

    assert result.exit_code == 0
    # JSON output may have loguru lines mixed in; extract JSON block
    output = result.output
    json_start = output.find("{")
    json_end = output.rfind("}") + 1
    assert json_start >= 0
    data = json.loads(output[json_start:json_end])
    assert "summary" in data
    assert "cleanup" in data
    assert data["summary"]["total_flagged"] == 2
    assert data["cleanup"]["superseded"] == 1


def test_review_flags_no_flagged(tmp_path: Path) -> None:
    """review-flags on DB with no flagged claims."""
    db_path = tmp_path / "review-flags-empty.db"
    _seed_claim(db_path)

    result = runner.invoke(app, ["claim", "review-flags", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "Flagged claims: 0" in result.output
    assert "No flagged claims" in result.output


def _seed_flagged_claims_with_reasons(db_path: Path) -> None:
    """Seed flagged claims with different flag reasons in metadata."""
    from openeternal.infrastructure.db.connection import prepare_database

    prepare_database(db_path)
    session = open_session(str(db_path))
    try:
        import json as _json

        # PII-flagged claim
        session.add(
            ClaimORM(
                id="flag-pii-001",
                claim_type="identity",
                entity_key="person:alice",
                content="Alice email is alice@example.com",
                confidence=0.8,
                evidence_ids='["ev-001"]',
                state="flagged",
                created_at="2026-04-01T00:00:00Z",
                metadata_json=_json.dumps({
                    "safety_gate": {
                        "decision": "flag",
                        "reasons": ["PII detected: email"],
                        "reason_codes": [],
                        "flagged_patterns": [],
                        "pii_detected": True,
                    }
                }),
                memory_level="working",
            )
        )
        # Speculative identity claim
        session.add(
            ClaimORM(
                id="flag-spec-001",
                claim_type="identity",
                entity_key="person:bob",
                content="Bob is possibly a teacher",
                confidence=0.6,
                evidence_ids='["ev-002"]',
                state="flagged",
                created_at="2026-04-02T00:00:00Z",
                metadata_json=_json.dumps({
                    "safety_gate": {
                        "decision": "flag",
                        "reasons": ["Potential speculative identity inference detected"],
                        "reason_codes": [],
                        "flagged_patterns": [],
                        "pii_detected": False,
                    }
                }),
                memory_level="working",
            )
        )
        # Conflict-flagged claim
        session.add(
            ClaimORM(
                id="flag-conflict-001",
                claim_type="event",
                entity_key="person:carol",
                content="Carol went to Paris",
                confidence=0.7,
                evidence_ids='["ev-003"]',
                state="flagged",
                created_at="2026-04-03T00:00:00Z",
                metadata_json=_json.dumps({
                    "flag_reason": "contradictory_claims_need_review",
                    "conflict_with": "claim-old-001",
                }),
                memory_level="working",
            )
        )
        # Active claim (should not be touched)
        session.add(
            ClaimORM(
                id="active-001",
                claim_type="preference",
                entity_key="person:dave",
                content="Dave likes coffee",
                confidence=0.9,
                evidence_ids='["ev-004"]',
                state="active",
                created_at="2026-04-04T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()


def test_review_flags_by_reason_shows_breakdown(tmp_path: Path) -> None:
    """review-flags shows by-reason breakdown."""
    db_path = tmp_path / "review-flags-reason.db"
    _seed_flagged_claims_with_reasons(db_path)

    result = runner.invoke(app, ["claim", "review-flags", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "Flagged claims: 3" in result.output
    assert "by reason:" in result.output
    assert "pii:" in result.output
    assert "speculative_identity:" in result.output
    assert "conflict:" in result.output


def test_dismiss_reason_pii_restores_active(tmp_path: Path) -> None:
    """review-flags --dismiss-reason pii restores PII claims to active."""
    db_path = tmp_path / "dismiss-pii.db"
    _seed_flagged_claims_with_reasons(db_path)

    result = runner.invoke(
        app, ["claim", "review-flags", "--db", str(db_path), "--dismiss-reason", "pii"]
    )

    assert result.exit_code == 0
    assert "Dismissed 1 claims to active" in result.output

    # Verify PII claim restored, others unchanged
    session = open_session(str(db_path))
    try:
        pii_claim = session.query(ClaimORM).filter_by(id="flag-pii-001").one()
        assert pii_claim.state == "active"
        spec_claim = session.query(ClaimORM).filter_by(id="flag-spec-001").one()
        assert spec_claim.state == "flagged"
        conflict_claim = session.query(ClaimORM).filter_by(id="flag-conflict-001").one()
        assert conflict_claim.state == "flagged"
    finally:
        session.close()


def test_dismiss_reason_dry_run(tmp_path: Path) -> None:
    """review-flags --dismiss-reason pii --dry-run does not modify database."""
    db_path = tmp_path / "dismiss-dry.db"
    _seed_flagged_claims_with_reasons(db_path)

    result = runner.invoke(
        app,
        ["claim", "review-flags", "--db", str(db_path), "--dismiss-reason", "pii", "--dry-run"],
    )

    assert result.exit_code == 0
    assert "dry-run" in result.output.lower()
    assert "Would dismiss 1 claims" in result.output

    # Verify no claims were changed
    session = open_session(str(db_path))
    try:
        pii_claim = session.query(ClaimORM).filter_by(id="flag-pii-001").one()
        assert pii_claim.state == "flagged"
    finally:
        session.close()


def test_review_flags_json_with_reason(tmp_path: Path) -> None:
    """review-flags --json includes by_reason in summary."""
    db_path = tmp_path / "review-flags-reason-json.db"
    _seed_flagged_claims_with_reasons(db_path)

    result = runner.invoke(
        app, ["claim", "review-flags", "--db", str(db_path), "--json"]
    )

    assert result.exit_code == 0
    output = result.output
    json_start = output.find("{")
    json_end = output.rfind("}") + 1
    data = json.loads(output[json_start:json_end])
    assert "by_reason" in data["summary"]
    assert data["summary"]["by_reason"]["pii"] == 1
    assert data["summary"]["by_reason"]["speculative_identity"] == 1
    assert data["summary"]["by_reason"]["conflict"] == 1
