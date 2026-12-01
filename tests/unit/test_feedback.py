"""Feedback 闭环单元测试"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.core.memory.multi_level import MemoryLevelManager, MemoryLevelPolicy
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM

runner = CliRunner()


def _setup_db(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        session.add(
            EvidenceORM(
                id="ev-001",
                content="test evidence",
                type="text",
                source="test://ev-001",
                captured_at="2024-01-01T00:00:00Z",
                metadata_json="{}",
            )
        )
        session.add(
            ClaimORM(
                id="cl-001",
                entity_key="person:test",
                claim_type="fact",
                content="test claim",
                confidence=0.9,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
                access_count=0,
            )
        )
        session.commit()
    finally:
        session.close()


class TestUpdateFeedback:
    def test_update_feedback_useful(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        session = open_session(str(db_path))
        try:
            store = ClaimStore(session)
            metadata = store.update_feedback("cl-001", "useful")
            assert metadata is not None
            assert metadata["feedback"]["signal"] == "useful"
            assert "at" in metadata["feedback"]
        finally:
            session.close()

    def test_update_feedback_wrong(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        session = open_session(str(db_path))
        try:
            store = ClaimStore(session)
            metadata = store.update_feedback("cl-001", "wrong")
            assert metadata is not None
            assert metadata["feedback"]["signal"] == "wrong"
        finally:
            session.close()

    def test_update_feedback_overwrites_previous(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        session = open_session(str(db_path))
        try:
            store = ClaimStore(session)
            store.update_feedback("cl-001", "useful")
            metadata = store.update_feedback("cl-001", "wrong")
            assert metadata is not None
            assert metadata["feedback"]["signal"] == "wrong"
        finally:
            session.close()

    def test_update_feedback_not_found(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        session = open_session(str(db_path))
        try:
            store = ClaimStore(session)
            result = store.update_feedback("nonexistent", "useful")
            assert result is None
        finally:
            session.close()


class TestFeedbackPromotion:
    def test_feedback_useful_lowers_threshold(self) -> None:
        policy = MemoryLevelPolicy(promote_after_accesses=3)
        manager = MemoryLevelManager(policy=policy)
        claim = type(
            "FakeClaim",
            (),
            {
                "id": "c1",
                "memory_level": "working",
                "state": "active",
                "confidence": 0.9,
                "access_count": 1,
                "created_at": "2024-01-01T00:00:00Z",
                "last_accessed_at": None,
                "expires_at": None,
                "metadata_json": json.dumps(
                    {"feedback": {"signal": "useful", "at": "2024-01-02T00:00:00Z"}}
                ),
            },
        )()
        basis = manager.evaluate_promotion_basis(claim, days_since_created=1)
        assert basis is not None
        assert basis.matched_on == "access_count"
        assert basis.access_count == 1

    def test_feedback_wrong_blocks_promotion(self) -> None:
        policy = MemoryLevelPolicy(promote_after_accesses=3)
        manager = MemoryLevelManager(policy=policy)
        claim = type(
            "FakeClaim",
            (),
            {
                "id": "c1",
                "memory_level": "working",
                "state": "active",
                "confidence": 0.9,
                "access_count": 10,
                "created_at": "2024-01-01T00:00:00Z",
                "last_accessed_at": None,
                "expires_at": None,
                "metadata_json": json.dumps(
                    {"feedback": {"signal": "wrong", "at": "2024-01-02T00:00:00Z"}}
                ),
            },
        )()
        basis = manager.evaluate_promotion_basis(claim, days_since_created=30)
        assert basis is None

    def test_no_feedback_uses_default_threshold(self) -> None:
        policy = MemoryLevelPolicy(promote_after_accesses=3)
        manager = MemoryLevelManager(policy=policy)
        claim = type(
            "FakeClaim",
            (),
            {
                "id": "c1",
                "memory_level": "working",
                "state": "active",
                "confidence": 0.9,
                "access_count": 1,
                "created_at": "2024-01-01T00:00:00Z",
                "last_accessed_at": None,
                "expires_at": None,
                "metadata_json": None,
            },
        )()
        basis = manager.evaluate_promotion_basis(claim, days_since_created=1)
        assert basis is None  # access_count=1 < 3, age=1 < 3


class TestRecallFeedbackCLI:
    def test_recall_feedback_useful(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        result = runner.invoke(
            app,
            [
                "recall",
                "feedback",
                "--claim-id",
                "cl-001",
                "--signal",
                "useful",
                "--db",
                str(db_path),
            ],
        )
        assert result.exit_code == 0, result.stderr
        data = json.loads(result.output)
        assert data["claim_id"] == "cl-001"
        assert data["signal"] == "useful"
        assert data["state_changed"] is False

    def test_recall_feedback_wrong_flags_claim(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        result = runner.invoke(
            app,
            [
                "recall",
                "feedback",
                "--claim-id",
                "cl-001",
                "--signal",
                "wrong",
                "--db",
                str(db_path),
            ],
        )
        assert result.exit_code == 0, result.stderr
        data = json.loads(result.output)
        assert data["signal"] == "wrong"
        assert data["state_changed"] is True

        # Verify claim state was changed to flagged
        session = open_session(str(db_path))
        try:
            claim = session.get(ClaimORM, "cl-001")
            assert claim is not None
            assert claim.state == "flagged"
        finally:
            session.close()

    def test_recall_feedback_invalid_signal(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        result = runner.invoke(
            app,
            [
                "recall",
                "feedback",
                "--claim-id",
                "cl-001",
                "--signal",
                "invalid",
                "--db",
                str(db_path),
            ],
        )
        assert result.exit_code == 1
        assert "invalid signal" in result.output.lower() or "invalid signal" in (result.stderr or "").lower()

    def test_recall_feedback_claim_not_found(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        _setup_db(db_path)
        result = runner.invoke(
            app,
            [
                "recall",
                "feedback",
                "--claim-id",
                "nonexistent",
                "--signal",
                "useful",
                "--db",
                str(db_path),
            ],
        )
        assert result.exit_code == 1
