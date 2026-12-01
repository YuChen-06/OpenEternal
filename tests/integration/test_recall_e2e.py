"""End-to-end recall integration tests.

Seeds a real SQLite DB with evidence, claims, and aliases,
then invokes `recall person --format json` and verifies the
full output structure.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM

runner = CliRunner()


def _import_aliases(session, tmp_path: Path, mapping: dict[str, list[str]]) -> None:
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    IdentityStore(session).import_aliases(path=alias_path)


@pytest.fixture
def seeded_db(tmp_path: Path) -> Path:
    """Seed a DB with evidence, claims, and person aliases."""
    db_path = tmp_path / "recall-e2e.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:alice": ["Alice", "alice"]})

        # Evidence
        for i, content in enumerate(
            ["Alice likes coffee", "Alice works at Google", "Alice lives in NYC"], start=1
        ):
            session.add(
                EvidenceORM(
                    id=f"ev-{i:03d}",
                    content=content,
                    source=f"test://ev-{i:03d}",
                    captured_at=f"2026-05-{i:02d}T00:00:00Z",
                    ingested_at=f"2026-05-{i:02d}T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:alice"]}',
                    is_deleted=0,
                )
            )

        # Claims
        claims = [
            ("cl-001", "person_attribute", "person:alice", "Alice likes coffee", 0.95, '["ev-001"]'),
            ("cl-002", "person_attribute", "person:alice", "Alice works at Google", 0.90, '["ev-002"]'),
            ("cl-003", "person_attribute", "person:alice", "Alice lives in NYC", 0.85, '["ev-003"]'),
        ]
        for cid, ctype, ekey, content, conf, eids in claims:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type=ctype,
                    entity_key=ekey,
                    content=content,
                    confidence=conf,
                    evidence_ids=eids,
                    state="active",
                    created_at="2026-05-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()
    return db_path


def test_recall_person_json_structure(seeded_db: Path) -> None:
    """Verify recall person --format json returns expected top-level keys."""
    result = runner.invoke(
        app, ["recall", "person", "--name", "Alice", "--db", str(seeded_db), "--format", "json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    # Top-level keys
    assert payload["person_key"] == "person:alice"
    assert payload["display_name"] == "Alice"
    assert "aliases" in payload
    assert payload["claim_count"] >= 1
    assert payload["evidence_count"] >= 1

    # Claims structure
    assert isinstance(payload["claims"], list)
    for claim in payload["claims"]:
        assert "id" in claim
        assert "content" in claim
        assert "confidence" in claim
        assert "state" in claim

    # Answer contract
    assert "answer_contract" in payload
    ac = payload["answer_contract"]
    assert ac["mode"] in ("grounded", "speculative", "refused")


def test_recall_person_claims_match_seeded(seeded_db: Path) -> None:
    """Verify seeded claims appear in recall output."""
    result = runner.invoke(
        app, ["recall", "person", "--name", "Alice", "--db", str(seeded_db), "--format", "json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    claim_ids = {c["id"] for c in payload["claims"]}
    assert "cl-001" in claim_ids
    assert "cl-002" in claim_ids
    assert "cl-003" in claim_ids


def test_recall_person_answer_contract_grounded(seeded_db: Path) -> None:
    """Verify grounded answer contract when claims exist."""
    result = runner.invoke(
        app, ["recall", "person", "--name", "Alice", "--db", str(seeded_db), "--format", "json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    ac = payload["answer_contract"]
    assert ac["mode"] == "grounded"
    assert len(ac["grounded_claim_ids"]) >= 1
    assert ac["conflict_detected"] is False


def test_recall_person_with_timeline(seeded_db: Path) -> None:
    """Verify --timeline flag produces timeline buckets."""
    result = runner.invoke(
        app,
        [
            "recall", "person", "--name", "Alice",
            "--db", str(seeded_db), "--format", "json", "--timeline",
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert "timeline" in payload
    assert isinstance(payload["timeline"], list)


def test_recall_person_with_suggest_categories(seeded_db: Path) -> None:
    """Verify --suggest-categories flag produces category suggestions."""
    result = runner.invoke(
        app,
        [
            "recall", "person", "--name", "Alice",
            "--db", str(seeded_db), "--format", "json", "--suggest-categories",
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert "category_suggestions" in payload
    assert isinstance(payload["category_suggestions"], list)


def test_recall_person_markdown_format(seeded_db: Path) -> None:
    """Verify --format markdown with --graph produces non-empty text."""
    result = runner.invoke(
        app,
        [
            "recall", "person", "--name", "Alice",
            "--db", str(seeded_db), "--format", "markdown", "--graph",
        ],
    )
    assert result.exit_code == 0
    assert len(result.stdout.strip()) > 0


def test_recall_person_nonexistent(tmp_path: Path) -> None:
    """Verify recall person for non-existent person returns appropriate response."""
    db_path = tmp_path / "empty.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app, ["recall", "person", "--name", "Nobody", "--db", str(db_path), "--format", "json"]
    )
    # Should either succeed with empty claims or exit with error
    if result.exit_code == 0:
        payload = json.loads(result.stdout)
        assert payload["claim_count"] == 0
