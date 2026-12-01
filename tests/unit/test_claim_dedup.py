"""Tests for claim dedup functionality."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.commands.claim import claim_app
from openeternal.infrastructure.db.claim_store import (
    ClaimStore,
    _content_tokens,
    _jaccard_similarity,
)
from openeternal.infrastructure.db.models import ClaimORM

runner = CliRunner()


def _make_claim(
    *,
    id: str,
    entity_key: str = "person:alice",
    content: str = "test content",
    confidence: float = 0.9,
    evidence_ids: list[str] | None = None,
    state: str = "active",
) -> ClaimORM:
    return ClaimORM(
        id=id,
        claim_type="person_attribute",
        entity_key=entity_key,
        content=content,
        confidence=confidence,
        evidence_ids=json.dumps(evidence_ids or ["ev-001"]),
        state=state,
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
    )


class TestJaccardSimilarity:
    def test_identical_sets(self) -> None:
        assert _jaccard_similarity({"a", "b"}, {"a", "b"}) == 1.0

    def test_disjoint_sets(self) -> None:
        assert _jaccard_similarity({"a", "b"}, {"c", "d"}) == 0.0

    def test_partial_overlap(self) -> None:
        assert _jaccard_similarity({"a", "b", "c"}, {"b", "c", "d"}) == 0.5

    def test_empty_sets(self) -> None:
        assert _jaccard_similarity(set(), set()) == 0.0

    def test_one_empty(self) -> None:
        assert _jaccard_similarity({"a"}, set()) == 0.0


class TestContentTokens:
    def test_basic_tokenization(self) -> None:
        tokens = _content_tokens("Alice likes tea")
        assert tokens == {"alice", "likes", "tea"}

    def test_normalizes_whitespace(self) -> None:
        tokens = _content_tokens("  Alice   likes  tea  ")
        assert tokens == {"alice", "likes", "tea"}

    def test_case_insensitive(self) -> None:
        tokens = _content_tokens("ALICE Likes TEA")
        assert tokens == {"alice", "likes", "tea"}


def _insert_orm_claims(session: object, claims: list[ClaimORM]) -> None:
    """Insert ClaimORM objects directly (bypasses dataclass conversion)."""
    session.add_all(claims)  # type: ignore[union-attr]
    session.commit()  # type: ignore[union-attr]


class TestFindSimilarClaims:
    def test_finds_similar_claims(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path}/test.db")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea", evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", content="Alice likes tea", evidence_ids=["ev-2"]),
                _make_claim(id="cl-3", content="Bob hates coffee", entity_key="person:bob"),
            ],
        )

        groups = store.find_similar_claims(entity_key="person:alice")
        assert len(groups) == 1
        assert len(groups[0]) == 2
        ids = {str(c.id) for c in groups[0]}
        assert ids == {"cl-1", "cl-2"}

        session.close()

    def test_no_similar_claims(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path}/test.db")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea"),
                _make_claim(id="cl-2", content="Alice hates coffee"),
            ],
        )

        groups = store.find_similar_claims(entity_key="person:alice", threshold=0.8)
        assert len(groups) == 0

        session.close()

    def test_respects_threshold(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path}/test.db")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea very much"),
                _make_claim(id="cl-2", content="Alice likes tea"),
            ],
        )

        # High threshold - should not match
        groups = store.find_similar_claims(entity_key="person:alice", threshold=0.9)
        assert len(groups) == 0

        # Lower threshold - should match
        groups = store.find_similar_claims(entity_key="person:alice", threshold=0.5)
        assert len(groups) == 1

        session.close()


class TestMergeDuplicateClaims:
    def test_merges_evidence_ids(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path}/test.db")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", confidence=0.9, evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", confidence=0.8, evidence_ids=["ev-2"]),
            ],
        )

        claims = [store.get_by_id("cl-1"), store.get_by_id("cl-2")]
        result = store.merge_duplicate_claims(claims, dry_run=False)

        assert result["primary_id"] == "cl-1"  # higher confidence
        assert result["merged_ids"] == ["cl-2"]
        assert result["evidence_count"] == 2

        # Verify primary has merged evidence
        primary = store.get_by_id("cl-1")
        evidence = json.loads(str(primary.evidence_ids))
        assert "ev-1" in evidence
        assert "ev-2" in evidence

        # Verify merged claim is superseded
        merged = store.get_by_id("cl-2")
        assert merged.state == "superseded"
        assert str(merged.superseded_by) == "cl-1"

        session.close()

    def test_dry_run_does_not_modify(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path}/test.db")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", confidence=0.9, evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", confidence=0.8, evidence_ids=["ev-2"]),
            ],
        )

        claims = [store.get_by_id("cl-1"), store.get_by_id("cl-2")]
        result = store.merge_duplicate_claims(claims, dry_run=True)

        assert result["primary_id"] == "cl-1"
        assert result["merged_ids"] == ["cl-2"]

        # Verify nothing changed
        cl2 = store.get_by_id("cl-2")
        assert cl2.state == "active"
        assert cl2.superseded_by is None

        session.close()


class TestDedupCLI:
    def test_dry_run_output(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea", evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", content="Alice likes tea", evidence_ids=["ev-2"]),
            ],
        )
        session.close()

        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "person:alice", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "DRY-RUN" in result.output
        assert "cl-1" in result.output
        assert "cl-2" in result.output
        assert "would merge 1 claims" in result.output

    def test_no_duplicates(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea"),
                _make_claim(id="cl-2", content="Alice hates coffee"),
            ],
        )
        session.close()

        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "person:alice", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "No duplicate claims found" in result.output


class TestDedupCLIExtended:
    def test_execute_mode_merges_claims(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", confidence=0.9, content="Alice likes tea", evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", confidence=0.8, content="Alice likes tea", evidence_ids=["ev-2"]),
            ],
        )
        session.close()

        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "person:alice", "--execute", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "EXECUTED" in result.output
        assert "merged 1 claims" in result.output

        # Verify DB state changed
        from sqlalchemy import create_engine as ce
        from sqlalchemy.orm import sessionmaker as sm

        engine2 = ce(f"sqlite:///{db_path}")
        session2 = sm(bind=engine2)()
        store = ClaimStore(session2)
        primary = store.get_by_id("cl-1")
        merged = store.get_by_id("cl-2")
        assert primary is not None
        assert merged is not None
        assert merged.state == "superseded"
        assert str(merged.superseded_by) == "cl-1"
        evidence = json.loads(str(primary.evidence_ids))
        assert "ev-1" in evidence
        assert "ev-2" in evidence
        session2.close()

    def test_threshold_flag_controls_matching(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea very much"),
                _make_claim(id="cl-2", content="Alice likes tea"),
            ],
        )
        session.close()

        # High threshold — no match
        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "person:alice", "--threshold", "0.9", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "No duplicate claims found" in result.output

        # Low threshold — matches
        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "person:alice", "--threshold", "0.5", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "DRY-RUN" in result.output
        assert "would merge 1 claims" in result.output

    def test_name_auto_prepends_person_prefix(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        _insert_orm_claims(
            session,
            [
                _make_claim(id="cl-1", content="Alice likes tea", evidence_ids=["ev-1"]),
                _make_claim(id="cl-2", content="Alice likes tea", evidence_ids=["ev-2"]),
            ],
        )
        session.close()

        # Pass name without "person:" prefix
        result = runner.invoke(
            claim_app,
            ["dedup", "--name", "alice", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "DRY-RUN" in result.output
        assert "would merge 1 claims" in result.output
