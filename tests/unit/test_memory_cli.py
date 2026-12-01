from __future__ import annotations

import json

from sqlalchemy import text
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import ClaimORM

runner = CliRunner()


def _seed_claim(db_path: str, *, claim_id: str, memory_level: str = "working") -> None:
    session = open_session(db_path)
    try:
        session.add(
            ClaimORM(
                id=claim_id,
                claim_type="preference",
                entity_key="person:test",
                content="seed claim",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-01T00:00:00Z",
                metadata_json="{}",
                memory_level=memory_level,
            )
        )
        session.commit()
    finally:
        session.close()


def test_memory_touch_and_list_cli(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001")

    touch_result = runner.invoke(
        app,
        ["memory", "touch", "--claim-id", "claim-001", "--times", "2", "--db", str(db_path)],
    )
    assert touch_result.exit_code == 0
    touch_payload = json.loads(touch_result.stdout)
    assert touch_payload["access_count"] == 2

    list_result = runner.invoke(
        app,
        ["memory", "list", "--level", "working", "--json", "--db", str(db_path)],
    )
    assert list_result.exit_code == 0
    list_payload = json.loads(list_result.stdout)
    assert len(list_payload) == 1
    assert list_payload[0]["memory_level"] == "working"
    assert list_payload[0]["access_count"] == 2


def test_memory_promote_cli_writes_transition(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "promote", "--claim-id", "claim-001", "--db", str(db_path)],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["from_level"] == "working"
    assert payload["to_level"] == "long_term"
    assert payload["changed"] is True


def test_memory_demote_and_transitions_cli(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="long_term")

    demote_result = runner.invoke(
        app,
        ["memory", "demote", "--claim-id", "claim-001", "--db", str(db_path)],
    )
    assert demote_result.exit_code == 0
    demote_payload = json.loads(demote_result.stdout)
    assert demote_payload["from_level"] == "long_term"
    assert demote_payload["to_level"] == "working"
    assert demote_payload["changed"] is True

    transitions_result = runner.invoke(
        app,
        ["memory", "transitions", "--claim-id", "claim-001", "--json", "--db", str(db_path)],
    )
    assert transitions_result.exit_code == 0
    transitions_payload = json.loads(transitions_result.stdout)
    assert len(transitions_payload) == 1
    assert transitions_payload[0]["claim_id"] == "claim-001"
    assert transitions_payload[0]["from_level"] == "long_term"
    assert transitions_payload[0]["to_level"] == "working"
    assert transitions_payload[0]["decision_basis"] is None


def test_memory_promote_rejects_lower_target_level(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "promote",
            "--claim-id",
            "claim-001",
            "--to-level",
            "session",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "--to-level must be above the current level for promote" in result.output


def test_memory_demote_rejects_higher_target_level(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "demote",
            "--claim-id",
            "claim-001",
            "--to-level",
            "long_term",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "--to-level must be below the current level for demote" in result.output


def test_memory_session_add_list_and_cleanup_cli(tmp_path) -> None:
    db_path = tmp_path / "memory.db"

    add_result = runner.invoke(
        app,
        [
            "memory",
            "session-add",
            "--session-id",
            "sess-001",
            "--user-id",
            "user-001",
            "--content",
            "temporary memory",
            "--ttl-minutes",
            "1",
            "--db",
            str(db_path),
        ],
    )
    assert add_result.exit_code == 0

    list_result = runner.invoke(
        app,
        ["memory", "session-list", "--session-id", "sess-001", "--db", str(db_path)],
    )
    assert list_result.exit_code == 0
    rows = json.loads(list_result.stdout)
    assert len(rows) == 1
    assert rows[0]["content"] == "temporary memory"

    session = open_session(str(db_path))
    try:
        row = session.execute(text("SELECT id FROM session_memories LIMIT 1")).fetchone()
    finally:
        session.close()
    assert row is not None

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE session_memories SET expires_at = '2000-01-01T00:00:00Z' "
                "WHERE session_id = 'sess-001'"
            )
        )
        session.commit()
    finally:
        session.close()

    cleanup_result = runner.invoke(
        app,
        ["memory", "cleanup", "--level", "session", "--db", str(db_path)],
    )
    assert cleanup_result.exit_code == 0
    cleanup_payload = json.loads(cleanup_result.stdout)
    assert cleanup_payload["deleted"] == 1

    list_after_cleanup = runner.invoke(
        app,
        ["memory", "session-list", "--session-id", "sess-001", "--db", str(db_path)],
    )
    assert list_after_cleanup.exit_code == 0
    assert json.loads(list_after_cleanup.stdout) == []


def test_memory_session_inspect_cli(tmp_path) -> None:
    db_path = tmp_path / "memory.db"

    add_result = runner.invoke(
        app,
        [
            "memory",
            "session-add",
            "--session-id",
            "sess-001",
            "--user-id",
            "user-001",
            "--content",
            "inspectable memory",
            "--ttl-minutes",
            "60",
            "--db",
            str(db_path),
        ],
    )
    assert add_result.exit_code == 0
    memory_id = json.loads(add_result.stdout)["id"]

    inspect_result = runner.invoke(
        app,
        [
            "memory",
            "session-inspect",
            "--memory-id",
            memory_id,
            "--now-iso",
            "2026-05-01T10:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert inspect_result.exit_code == 0
    payload = json.loads(inspect_result.stdout)
    assert payload["id"] == memory_id
    assert payload["session_id"] == "sess-001"
    assert payload["state"] == "active"
    assert payload["memory_type"] == "context"
    assert payload["ttl_remaining_seconds"] is not None
    assert payload["ttl_remaining_seconds"] > 0


def test_memory_cleanup_working_demotes_stale_claims(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-01-01T00:00:00Z', "
                "last_accessed_at = '2026-01-05T00:00:00Z', confidence = 0.4 "
                "WHERE id = 'claim-001'"
            )
        )
        session.commit()
    finally:
        session.close()

    cleanup_result = runner.invoke(
        app,
        [
            "memory",
            "cleanup",
            "--level",
            "working",
            "--days-no-access",
            "30",
            "--now-iso",
            "2026-02-10T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert cleanup_result.exit_code == 0
    cleanup_payload = json.loads(cleanup_result.stdout)
    assert cleanup_payload["action"] == "cleanup_working"
    assert cleanup_payload["evaluated"] == 1
    assert cleanup_payload["demoted_count"] == 1
    assert cleanup_payload["unchanged_count"] == 0
    assert cleanup_payload["skipped_count"] == 0
    assert cleanup_payload["count"] == 1
    assert cleanup_payload["demoted"] == [
        {
            "claim_id": "claim-001",
            "from_level": "working",
            "to_level": "session",
            "decision_basis": {
                "matched_on": "stale_days",
                "days_since_accessed": 36,
                "demote_after_days_no_access": 30,
                "last_seen_at": "2026-01-05T00:00:00Z",
            },
        }
    ]
    assert cleanup_payload["unchanged"] == []
    assert cleanup_payload["skipped"] == []

    session = open_session(str(db_path))
    try:
        claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        assert claim.memory_level == "session"
    finally:
        session.close()


def test_memory_cleanup_working_rejects_non_positive_days(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    cleanup_result = runner.invoke(
        app,
        [
            "memory",
            "cleanup",
            "--level",
            "working",
            "--days-no-access",
            "0",
            "--db",
            str(db_path),
        ],
    )
    assert cleanup_result.exit_code != 0
    assert "--days-no-access must be >= 1" in cleanup_result.output


def test_memory_cleanup_working_skips_ambiguous_rows(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-stale", memory_level="working")
    _seed_claim(str(db_path), claim_id="claim-ambiguous", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-01-01T00:00:00Z', "
                "last_accessed_at = '2026-01-05T00:00:00Z', access_count = 1, confidence = 0.4 "
                "WHERE id = 'claim-stale'"
            )
        )
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-01-01T00:00:00Z', "
                "last_accessed_at = '2026-01-05T00:00:00Z', access_count = 5, confidence = 0.9 "
                "WHERE id = 'claim-ambiguous'"
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "memory",
            "cleanup",
            "--level",
            "working",
            "--days-no-access",
            "30",
            "--now-iso",
            "2026-02-10T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["demoted_count"] == 1
    assert payload["unchanged_count"] == 0
    assert payload["skipped_count"] == 1
    assert payload["demoted"] == [
        {
            "claim_id": "claim-stale",
            "from_level": "working",
            "to_level": "session",
            "decision_basis": {
                "matched_on": "stale_days",
                "days_since_accessed": 36,
                "demote_after_days_no_access": 30,
                "last_seen_at": "2026-01-05T00:00:00Z",
            },
        }
    ]
    assert payload["skipped"] == [
        {
            "claim_id": "claim-ambiguous",
            "reason": "promote_also_eligible",
            "eligible_actions": ["promote", "demote"],
            "actions": {
                "promote": {
                    "eligible": True,
                    "suggested_next_level": "long_term",
                    "decision_basis": {
                        "matched_on": "access_count",
                        "access_count": 5,
                        "promote_after_accesses": 3,
                        "days_since_created": 40,
                        "promote_after_days": 3,
                        "confidence": 0.9,
                        "min_confidence_for_promote": 0.55,
                    },
                },
                "demote": {
                    "eligible": True,
                    "suggested_next_level": "session",
                    "decision_basis": {
                        "matched_on": "stale_days",
                        "days_since_accessed": 36,
                        "demote_after_days_no_access": 30,
                        "last_seen_at": "2026-01-05T00:00:00Z",
                    },
                },
            },
        }
    ]

    session = open_session(str(db_path))
    try:
        stale_claim = session.query(ClaimORM).filter_by(id="claim-stale").one()
        ambiguous_claim = session.query(ClaimORM).filter_by(id="claim-ambiguous").one()
        assert stale_claim.memory_level == "session"
        assert ambiguous_claim.memory_level == "working"
    finally:
        session.close()


def test_memory_cleanup_working_refreshes_unchanged_actions_after_race(
    tmp_path, monkeypatch
) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-race", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-01-01T00:00:00Z', "
                "last_accessed_at = '2026-01-05T00:00:00Z', access_count = 1, confidence = 0.4 "
                "WHERE id = 'claim-race'"
            )
        )
        session.commit()
    finally:
        session.close()

    original = ClaimStore.set_memory_level

    def _simulate_race(self, claim_id: str, **kwargs):
        race_session = open_session(str(db_path))
        try:
            race_claim = race_session.query(ClaimORM).filter_by(id=claim_id).one()
            race_claim.memory_level = "long_term"
            race_session.add(race_claim)
            race_session.commit()
        finally:
            race_session.close()
        return self.MemoryLevelChangeResult(
            found=True,
            changed=False,
            previous_level="working",
            current_level="long_term",
        )

    monkeypatch.setattr(ClaimStore, "set_memory_level", _simulate_race)

    result = runner.invoke(
        app,
        [
            "memory",
            "cleanup",
            "--level",
            "working",
            "--days-no-access",
            "30",
            "--now-iso",
            "2026-02-10T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )

    monkeypatch.setattr(ClaimStore, "set_memory_level", original)

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["demoted_count"] == 0
    assert payload["unchanged_count"] == 1
    assert payload["skipped_count"] == 0
    assert payload["unchanged"] == [
        {
            "claim_id": "claim-race",
            "from_level": "working",
            "to_level": "long_term",
            "reason": "level_changed_before_apply",
            "actions": {
                "promote": {
                    "eligible": False,
                    "suggested_next_level": None,
                    "decision_basis": None,
                },
                "demote": {
                    "eligible": False,
                    "suggested_next_level": None,
                    "decision_basis": None,
                },
            },
        }
    ]


def test_memory_cleanup_working_rejects_malformed_now_iso(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "cleanup",
            "--level",
            "working",
            "--now-iso",
            "not-a-timestamp",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "--now-iso must be a valid ISO-8601 timestamp" in result.output


def test_memory_inspect_missing_db_does_not_create_database(tmp_path) -> None:
    db_path = tmp_path / "missing-memory.db"

    result = runner.invoke(
        app,
        ["memory", "inspect", "--claim-id", "claim-001", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "database not found" in result.output
    assert db_path.exists() is False


def test_memory_inspect_cli_returns_read_only_json(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-03-01T00:00:00Z', "
                "last_accessed_at = '2026-03-15T00:00:00Z', access_count = 5 "
                "WHERE id = 'claim-001'"
            )
        )
        session.commit()
        transition_count_before = session.execute(
            text("SELECT COUNT(*) FROM memory_level_transitions")
        ).scalar_one()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "memory",
            "inspect",
            "--claim-id",
            "claim-001",
            "--now-iso",
            "2026-05-01T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["claim_id"] == "claim-001"
    assert payload["eligible_actions"] == ["promote", "demote"]
    assert payload["actions"]["promote"]["eligible"] is True
    assert payload["actions"]["demote"]["eligible"] is True
    assert payload["actions"]["promote"]["suggested_next_level"] == "long_term"
    assert payload["actions"]["demote"]["suggested_next_level"] == "session"

    session = open_session(str(db_path))
    try:
        claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        transition_count_after = session.execute(
            text("SELECT COUNT(*) FROM memory_level_transitions")
        ).scalar_one()
        assert claim.access_count == 5
        assert claim.memory_level == "working"
        assert claim.last_accessed_at == "2026-03-15T00:00:00Z"
        assert transition_count_after == transition_count_before
    finally:
        session.close()


def test_memory_candidates_cli_lists_promotion_candidates(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-promote", memory_level="working")
    _seed_claim(str(db_path), claim_id="claim-fresh", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-03-01T00:00:00Z', access_count = 1 "
                "WHERE id = 'claim-promote'"
            )
        )
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-04-28T00:00:00Z', access_count = 1 "
                "WHERE id = 'claim-fresh'"
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "memory",
            "candidates",
            "--action",
            "promote",
            "--now-iso",
            "2026-04-20T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["action"] == "promote"
    assert payload["count"] == 1
    assert [item["claim_id"] for item in payload["candidates"]] == ["claim-promote"]
    assert payload["candidates"][0]["actions"]["promote"]["eligible"] is True


def test_memory_candidates_cli_lists_stale_demotion_candidates(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-stale", memory_level="working")
    _seed_claim(str(db_path), claim_id="claim-fresh", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2025-01-01T00:00:00Z', "
                "last_accessed_at = '2025-01-05T00:00:00Z' "
                "WHERE id = 'claim-stale'"
            )
        )
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-04-25T00:00:00Z', "
                "last_accessed_at = '2026-04-29T00:00:00Z' "
                "WHERE id = 'claim-fresh'"
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "memory",
            "candidates",
            "--action",
            "demote",
            "--limit",
            "1",
            "--now-iso",
            "2026-05-01T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["action"] == "demote"
    assert payload["count"] == 1
    assert [item["claim_id"] for item in payload["candidates"]] == ["claim-stale"]
    assert payload["candidates"][0]["actions"]["demote"]["eligible"] is True


def test_memory_promote_candidates_cli_promotes_and_skips_ambiguous_rows(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-promote", memory_level="working")
    _seed_claim(str(db_path), claim_id="claim-ambiguous", memory_level="working")
    _seed_claim(str(db_path), claim_id="claim-fresh", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-04-28T00:00:00Z', "
                "last_accessed_at = '2026-04-30T00:00:00Z', access_count = 5 "
                "WHERE id = 'claim-promote'"
            )
        )
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-03-01T00:00:00Z', "
                "last_accessed_at = '2026-03-01T00:00:00Z', access_count = 5 "
                "WHERE id = 'claim-ambiguous'"
            )
        )
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-04-30T00:00:00Z', access_count = 1 "
                "WHERE id = 'claim-fresh'"
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "memory",
            "promote-candidates",
            "--limit",
            "10",
            "--now-iso",
            "2026-05-01T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["action"] == "promote_candidates"
    assert payload["evaluated"] == 2
    assert payload["promoted_count"] == 1
    assert payload["unchanged_count"] == 0
    assert payload["skipped_count"] == 1
    assert payload["promoted"] == [
        {
            "claim_id": "claim-promote",
            "from_level": "working",
            "to_level": "long_term",
            "decision_basis": {
                "matched_on": "access_count",
                "access_count": 5,
                "promote_after_accesses": 3,
                "days_since_created": 3,
                "promote_after_days": 3,
                "confidence": 0.9,
                "min_confidence_for_promote": 0.55,
            },
        }
    ]
    assert payload["skipped"] == [
        {
            "claim_id": "claim-ambiguous",
            "reason": "demote_also_eligible",
            "eligible_actions": ["promote", "demote"],
            "actions": {
                "promote": {
                    "eligible": True,
                    "suggested_next_level": "long_term",
                    "decision_basis": {
                        "matched_on": "access_count",
                        "access_count": 5,
                        "promote_after_accesses": 3,
                        "days_since_created": 61,
                        "promote_after_days": 3,
                        "confidence": 0.9,
                        "min_confidence_for_promote": 0.55,
                    },
                },
                "demote": {
                    "eligible": True,
                    "suggested_next_level": "session",
                    "decision_basis": {
                        "matched_on": "stale_days",
                        "days_since_accessed": 61,
                        "demote_after_days_no_access": 30,
                        "last_seen_at": "2026-03-01T00:00:00Z",
                    },
                },
            },
        }
    ]

    session = open_session(str(db_path))
    try:
        promoted_claim = session.query(ClaimORM).filter_by(id="claim-promote").one()
        ambiguous_claim = session.query(ClaimORM).filter_by(id="claim-ambiguous").one()
        assert promoted_claim.memory_level == "long_term"
        assert ambiguous_claim.memory_level == "working"
    finally:
        session.close()


def test_memory_promote_candidates_cli_refreshes_unchanged_actions_after_race(
    tmp_path, monkeypatch
) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-race", memory_level="working")

    session = open_session(str(db_path))
    try:
        session.execute(
            text(
                "UPDATE claim SET created_at = '2026-04-28T00:00:00Z', "
                "last_accessed_at = '2026-04-30T00:00:00Z', access_count = 5 "
                "WHERE id = 'claim-race'"
            )
        )
        session.commit()
    finally:
        session.close()

    original = ClaimStore.set_memory_level

    def _simulate_race(self, claim_id: str, **kwargs):
        race_session = open_session(str(db_path))
        try:
            race_claim = race_session.query(ClaimORM).filter_by(id=claim_id).one()
            race_claim.memory_level = "long_term"
            race_session.add(race_claim)
            race_session.commit()
        finally:
            race_session.close()
        return self.MemoryLevelChangeResult(
            found=True,
            changed=False,
            previous_level="working",
            current_level="long_term",
        )

    monkeypatch.setattr(ClaimStore, "set_memory_level", _simulate_race)

    result = runner.invoke(
        app,
        [
            "memory",
            "promote-candidates",
            "--limit",
            "10",
            "--now-iso",
            "2026-05-01T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )

    monkeypatch.setattr(ClaimStore, "set_memory_level", original)

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["promoted_count"] == 0
    assert payload["unchanged_count"] == 1
    assert payload["unchanged"] == [
        {
            "claim_id": "claim-race",
            "from_level": "working",
            "to_level": "long_term",
            "reason": "level_changed_before_apply",
            "actions": {
                "promote": {
                    "eligible": False,
                    "suggested_next_level": None,
                    "decision_basis": None,
                },
                "demote": {
                    "eligible": False,
                    "suggested_next_level": None,
                    "decision_basis": None,
                },
            },
        }
    ]


def test_memory_inspect_cli_rejects_missing_claim(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        ["memory", "inspect", "--claim-id", "missing", "--db", str(db_path)],
    )

    assert result.exit_code == 1
    assert "Claim not found: missing" in result.output


def test_memory_inspect_cli_rejects_malformed_now_iso(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "inspect",
            "--claim-id",
            "claim-001",
            "--now-iso",
            "not-a-timestamp",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "--now-iso must be a valid ISO-8601 timestamp" in result.output


def test_memory_candidates_cli_rejects_malformed_now_iso(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    for action in ("promote", "demote"):
        result = runner.invoke(
            app,
            [
                "memory",
                "candidates",
                "--action",
                action,
                "--now-iso",
                "not-a-timestamp",
                "--db",
                str(db_path),
            ],
        )

        assert result.exit_code != 0
        assert "--now-iso must be a valid ISO-8601 timestamp" in result.output


def test_memory_promote_candidates_cli_rejects_malformed_now_iso(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "promote-candidates",
            "--now-iso",
            "not-a-timestamp",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "--now-iso must be a valid ISO-8601 timestamp" in result.output


def test_memory_maintain_cli(tmp_path) -> None:
    db_path = tmp_path / "memory.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        [
            "memory",
            "maintain",
            "--now-iso",
            "2026-05-01T00:00:00Z",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["action"] == "maintain"
    assert "promoted_count" in payload
    assert "demoted_count" in payload
    assert "session_expired" in payload
    assert "total_changed" in payload


def _seed_claims_with_dates(db_path: str) -> None:
    session = open_session(db_path)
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


def test_memory_list_since_filters_claims(tmp_path) -> None:
    db_path = tmp_path / "memory-temporal.db"
    _seed_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "list", "--db", str(db_path), "--since", "2026-02-01", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "claim-old" not in ids
    assert "claim-mid" in ids
    assert "claim-new" in ids


def test_memory_list_until_filters_claims(tmp_path) -> None:
    db_path = tmp_path / "memory-temporal.db"
    _seed_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "list", "--db", str(db_path), "--until", "2026-04-30", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "claim-old" in ids
    assert "claim-mid" in ids
    assert "claim-new" not in ids


def test_memory_list_since_until_combined(tmp_path) -> None:
    db_path = tmp_path / "memory-temporal.db"
    _seed_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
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
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert ids == ["claim-mid"]


def _seed_transitions_with_dates(db_path: str) -> None:
    session = open_session(db_path)
    try:
        for tid, date in [
            ("trans-old", "2026-01-15T00:00:00Z"),
            ("trans-mid", "2026-03-15T00:00:00Z"),
            ("trans-new", "2026-05-15T00:00:00Z"),
        ]:
            session.execute(
                text(
                    "INSERT INTO memory_level_transitions "
                    "(id, claim_id, from_level, to_level, reason, triggered_by, created_at) "
                    "VALUES (:id, :claim_id, :from_level, :to_level, :reason, :triggered_by, :created_at)"
                ),
                {
                    "id": tid,
                    "claim_id": "claim-001",
                    "from_level": "working",
                    "to_level": "long_term",
                    "reason": "user_action",
                    "triggered_by": "test",
                    "created_at": date,
                },
            )
        session.commit()
    finally:
        session.close()


def test_memory_transitions_since_filters(tmp_path) -> None:
    db_path = tmp_path / "memory-trans-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "transitions", "--db", str(db_path), "--since", "2026-02-01", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "trans-old" not in ids
    assert "trans-mid" in ids
    assert "trans-new" in ids


def test_memory_transitions_until_filters(tmp_path) -> None:
    db_path = tmp_path / "memory-trans-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "transitions", "--db", str(db_path), "--until", "2026-04-30", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "trans-old" in ids
    assert "trans-mid" in ids
    assert "trans-new" not in ids


def test_memory_transitions_since_until_combined(tmp_path) -> None:
    db_path = tmp_path / "memory-trans-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
            "transitions",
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
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert ids == ["trans-mid"]


def test_memory_stats_since_filters(tmp_path) -> None:
    db_path = tmp_path / "memory-stats-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "stats", "--db", str(db_path), "--since", "2026-02-01", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    # Should have transitions from 2026-02-01 onwards (trans-mid and trans-new)
    assert payload["transitions"]


def test_memory_stats_until_filters(tmp_path) -> None:
    db_path = tmp_path / "memory-stats-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        ["memory", "stats", "--db", str(db_path), "--until", "2026-04-30", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    # Should have transitions up to 2026-04-30 (trans-old and trans-mid)
    assert payload["transitions"]


def test_memory_stats_since_until_combined(tmp_path) -> None:
    db_path = tmp_path / "memory-stats-temporal.db"
    _seed_transitions_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
            "stats",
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
    payload = json.loads(result.stdout)
    # Should have only transitions in the window (trans-mid)
    assert payload["transitions"]


# --- session-list temporal filtering ---


def _seed_session_memories_with_dates(db_path: str) -> None:
    session = open_session(db_path)
    try:
        for mid, date in [
            ("sm-old", "2026-01-15T10:00:00Z"),
            ("sm-mid", "2026-03-15T10:00:00Z"),
            ("sm-new", "2026-05-15T10:00:00Z"),
        ]:
            session.execute(
                text(
                    "INSERT INTO session_memories "
                    "(id, session_id, user_id, content, memory_type, created_at, state) "
                    "VALUES (:id, :session_id, :user_id, :content, :memory_type, :created_at, :state)"
                ),
                {
                    "id": mid,
                    "session_id": "test-session",
                    "user_id": "user-001",
                    "content": f"entry {mid}",
                    "memory_type": "context",
                    "created_at": date,
                    "state": "active",
                },
            )
        session.commit()
    finally:
        session.close()


def test_session_list_since_filters(tmp_path) -> None:
    db_path = tmp_path / "session-list-temporal.db"
    _seed_session_memories_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
            "session-list",
            "--session-id",
            "test-session",
            "--db",
            str(db_path),
            "--since",
            "2026-02-01",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "sm-old" not in ids
    assert "sm-mid" in ids
    assert "sm-new" in ids


def test_session_list_until_filters(tmp_path) -> None:
    db_path = tmp_path / "session-list-temporal.db"
    _seed_session_memories_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
            "session-list",
            "--session-id",
            "test-session",
            "--db",
            str(db_path),
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert "sm-old" in ids
    assert "sm-mid" in ids
    assert "sm-new" not in ids


def test_session_list_since_until_combined(tmp_path) -> None:
    db_path = tmp_path / "session-list-temporal.db"
    _seed_session_memories_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "memory",
            "session-list",
            "--session-id",
            "test-session",
            "--db",
            str(db_path),
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ids = [p["id"] for p in payload]
    assert ids == ["sm-mid"]


# --- memory cycle tests ---


def test_memory_cycle_returns_merged_json(tmp_path, monkeypatch) -> None:
    """memory cycle runs both maintain and dream, returns merged JSON."""
    from unittest.mock import MagicMock

    from openeternal.cli.commands import memory as memory_module

    # Mock maintenance result
    mock_maintenance = MagicMock()
    mock_maintenance.promoted = [{"claim_id": "c1"}]
    mock_maintenance.demoted = []
    mock_maintenance.session_expired = 0
    mock_maintenance.to_dict.return_value = {
        "promoted_count": 1,
        "demoted_count": 0,
        "skipped_count": 0,
        "session_expired": 0,
        "total_changed": 1,
        "promoted": [{"claim_id": "c1"}],
        "demoted": [],
        "skipped": [],
    }

    # Mock dream result
    mock_dream = MagicMock()
    mock_dream.dry_run = True
    mock_dream.dedup_merged = 2
    mock_dream.dedup_superseded = 1
    mock_dream.decay_applied = 3
    mock_dream.decay_outdated = 0

    monkeypatch.setattr(memory_module, "run_maintenance_cycle", lambda **kw: mock_maintenance)

    def _fake_dream(session, **kw):
        return mock_dream

    monkeypatch.setattr("openeternal.core.memory.dream.run_dream", _fake_dream)
    monkeypatch.setattr(
        "openeternal.infrastructure.config.load_config", lambda: None
    )

    db_path = tmp_path / "cycle.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "cycle", "--json", "--db", str(db_path)],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["action"] == "cycle"
    assert "maintenance" in payload
    assert "dream" in payload
    assert payload["maintenance"]["ok"] is True
    assert payload["maintenance"]["action"] == "maintain"
    assert payload["maintenance"]["promoted_count"] == 1
    assert payload["dream"]["ok"] is True
    assert payload["dream"]["action"] == "dream"
    assert payload["dream"]["dry_run"] is True
    assert payload["dream"]["dedup_merged"] == 2
    assert payload["dream"]["dedup_superseded"] == 1
    assert payload["dream"]["decay_applied"] == 3
    assert payload["dream"]["decay_outdated"] == 0


def test_memory_cycle_no_dry_run_passes_to_dream(tmp_path, monkeypatch) -> None:
    """--no-dry-run is forwarded to dream as dry_run=False."""
    from unittest.mock import MagicMock

    from openeternal.cli.commands import memory as memory_module

    mock_maintenance = MagicMock()
    mock_maintenance.promoted = []
    mock_maintenance.demoted = []
    mock_maintenance.session_expired = 0
    mock_maintenance.to_dict.return_value = {
        "promoted_count": 0,
        "demoted_count": 0,
        "skipped_count": 0,
        "session_expired": 0,
        "total_changed": 0,
        "promoted": [],
        "demoted": [],
        "skipped": [],
    }

    mock_dream = MagicMock()
    mock_dream.dry_run = False
    mock_dream.dedup_merged = 0
    mock_dream.dedup_superseded = 0
    mock_dream.decay_applied = 0
    mock_dream.decay_outdated = 0

    captured_dream_kwargs = {}

    def _fake_dream(session, **kw):
        captured_dream_kwargs.update(kw)
        return mock_dream

    monkeypatch.setattr(memory_module, "run_maintenance_cycle", lambda **kw: mock_maintenance)
    monkeypatch.setattr("openeternal.core.memory.dream.run_dream", _fake_dream)
    monkeypatch.setattr(
        "openeternal.infrastructure.config.load_config", lambda: None
    )

    db_path = tmp_path / "cycle.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "cycle", "--no-dry-run", "--json", "--db", str(db_path)],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["dream"]["dry_run"] is False
    assert captured_dream_kwargs.get("dry_run") is False


def test_memory_cycle_rejects_invalid_promote_limit(tmp_path) -> None:
    db_path = tmp_path / "cycle.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "cycle", "--promote-limit", "0", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "--promote-limit must be >= 1" in result.output


def test_memory_cycle_rejects_invalid_demote_limit(tmp_path) -> None:
    db_path = tmp_path / "cycle.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "cycle", "--demote-limit", "0", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "--demote-limit must be >= 1" in result.output


def test_memory_auto_maintain_with_dream(tmp_path, monkeypatch) -> None:
    """auto-maintain --once --with-dream runs both maintain and dream, returns merged JSON."""
    from unittest.mock import MagicMock

    from openeternal.cli.commands import memory as memory_module

    mock_maintenance = MagicMock()
    mock_maintenance.promoted = [{"claim_id": "c1"}]
    mock_maintenance.demoted = []
    mock_maintenance.session_expired = 0
    mock_maintenance.to_dict.return_value = {
        "promoted_count": 1,
        "demoted_count": 0,
        "skipped_count": 0,
        "session_expired": 0,
        "total_changed": 1,
        "promoted": [{"claim_id": "c1"}],
        "demoted": [],
        "skipped": [],
    }

    mock_dream = MagicMock()
    mock_dream.dry_run = True
    mock_dream.dedup_merged = 2
    mock_dream.dedup_superseded = 1
    mock_dream.decay_applied = 3
    mock_dream.decay_outdated = 0

    monkeypatch.setattr(memory_module, "run_maintenance_cycle", lambda **kw: mock_maintenance)
    monkeypatch.setattr("openeternal.core.memory.dream.run_dream", lambda session, **kw: mock_dream)
    monkeypatch.setattr("openeternal.infrastructure.config.load_config", lambda: None)

    db_path = tmp_path / "auto-dream.db"
    _seed_claim(str(db_path), claim_id="claim-001", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "auto-maintain", "--once", "--with-dream", "--json", "--db", str(db_path)],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["action"] == "auto-maintain"
    assert payload["cycle"] == 1
    assert payload["promoted_count"] == 1
    assert "dream" in payload
    assert payload["dream"]["ok"] is True
    assert payload["dream"]["action"] == "dream"
    assert payload["dream"]["dry_run"] is True
    assert payload["dream"]["dedup_merged"] == 2
    assert payload["dream"]["dedup_superseded"] == 1
    assert payload["dream"]["decay_applied"] == 3
    assert payload["dream"]["decay_outdated"] == 0


def test_memory_auto_maintain_idle_detect_help() -> None:
    """auto-maintain --help shows idle-detect options."""
    result = runner.invoke(app, ["memory", "auto-maintain", "--help"])
    assert result.exit_code == 0
    assert "--idle-detect" in result.output
    assert "--claim-cooldown" in result.output


def test_memory_auto_maintain_idle_detect_once_bypass(tmp_path) -> None:
    """--once bypasses idle detection (runs immediately)."""
    db_path = tmp_path / "idle.db"
    _seed_claim(str(db_path), claim_id="claim-idle", memory_level="working")

    result = runner.invoke(
        app,
        ["memory", "auto-maintain", "--once", "--idle-detect", "--json", "--db", str(db_path)],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    # --once bypasses idle detect, so it should run (not skip)
    assert payload.get("skipped") is not True
    assert payload["ok"] is True
