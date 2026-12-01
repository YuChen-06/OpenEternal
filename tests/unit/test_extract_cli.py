from __future__ import annotations

import json
import sys
import types

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.core.evidence.factory import new_evidence
from openeternal.core.memory import Claim, ExtractionResult
from openeternal.infrastructure.config import LLMConfig
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.graph_store import ClaimRelationWriteRejected
from openeternal.infrastructure.db.migrations import CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
from openeternal.infrastructure.db.models import ClaimRelationORM

runner = CliRunner()


def _apply_claim_relations_explicit_migration(db_path: str) -> None:
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )


def _seed_evidence(
    db_path: str,
    *,
    evidence_id: str,
    content: str,
    captured_at: str,
    evidence_type: str = "text",
    metadata_json: dict | None = None,
) -> None:
    session = open_session(db_path)
    try:
        store = EvidenceStore(session)
        evidence = new_evidence(
            content=content,
            source=f"test://{evidence_id}",
            captured_at=captured_at,
            ingested_at=captured_at,
            type=evidence_type,
            metadata_json=metadata_json or {},
        )
        evidence = evidence.__class__(
            id=evidence_id,
            content=evidence.content,
            source=evidence.source,
            captured_at=evidence.captured_at,
            ingested_at=evidence.ingested_at,
            type=evidence.type,
            metadata_json=evidence.metadata_json,
            is_deleted=evidence.is_deleted,
            deleted_at=evidence.deleted_at,
        )
        store.upsert_many([evidence])
        session.commit()
    finally:
        session.close()


def _claim(
    claim_id: str,
    *,
    entity_key: str,
    content: str,
    evidence_id: str,
    created_at: str,
    claim_type: str = "preference",
) -> Claim:
    return Claim(
        id=claim_id,
        claim_type=claim_type,
        entity_key=entity_key,
        content=content,
        confidence=0.9,
        evidence_ids=[evidence_id],
        created_at=created_at,
    )


def _seed_claim(db_path: str, claim: Claim) -> None:
    session = open_session(db_path)
    try:
        ClaimStore(session).insert(claim)
        session.commit()
    finally:
        session.close()


def _parse_key_values(output: str) -> dict[str, str]:
    """Parse CLI output — supports both JSON and legacy key=value format."""
    import json

    def _stringify(v: object) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        return str(v)

    stripped = output.strip()
    # Find JSON block in output (may have prefix lines like progress messages)
    json_start = stripped.find("{")
    if json_start >= 0:
        try:
            raw = json.loads(stripped[json_start:])
            return {k: _stringify(v) for k, v in raw.items()}
        except json.JSONDecodeError:
            pass
    parsed: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def test_extract_run_reports_graph_candidate_audit(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes hand-brew coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans every morning",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice likes hand-brew coffee every morning",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice buys coffee beans every morning",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(app, ["extract", "run", "--db", str(db_path), "--limit", "2", "--json"])

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["evidence_processed"] == "2"
    assert payload["claims_extracted"] == "2"
    assert payload["llm_failures"] == "0"
    assert payload["graph_candidate_pairs"] == "1"
    assert payload["graph_candidate_entities"] == "1"
    assert payload["relation_inference_enabled"] == "true"
    assert payload["relation_writeback_enabled"] == "true"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert preview == [
        {
            "left_claim_id": "claim-001",
            "right_claim_id": "claim-002",
            "entity_key": "person:alice",
            "left_entity_key": "person:alice",
            "right_entity_key": "person:alice",
            "shared_tokens": ["alice", "coffee", "every", "morning"],
            "left_claim_type": "preference",
            "right_claim_type": "preference",
        }
    ]


def test_extract_run_filters_candidates_by_self_type_and_length(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I prefer quiet mornings for focused work and reading.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="short",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-003",
        content="I prefer quiet mornings for focused work and reading.",
        captured_at="2026-04-02T00:02:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": False},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-004",
        content="I prefer quiet mornings for focused work and reading.",
        captured_at="2026-04-02T00:03:00Z",
        evidence_type="text",
        metadata_json={"is_self": True},
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:self",
                            content="User prefers quiet mornings for focused work and reading",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "10",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["evidence_processed"] == "1"
    assert payload["candidate_source_type"] == "chat_text"
    assert payload["candidate_self_only"] == "true"
    assert payload["candidate_skip_claimed_evidence"] == "true"
    assert payload["candidate_min_content_length"] == "20"
    assert payload["claims_extracted"] == "1"


def test_extract_run_reports_parse_or_empty_response_count(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I prefer quiet mornings for focused work and reading.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="I also like tea in the afternoon.",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-002", "ev-001"]
            return [
                ExtractionResult(
                    claims=[],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[],
                    raw_response="",
                    parse_errors=["LLM call failed: RuntimeError: boom"],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "0"
    assert payload["llm_failures"] == "1"
    assert payload["parse_or_empty_response_count"] == "1"


def test_extract_run_honors_prompt_profile_option(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice is preparing graduate school applications with the user.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"people": ["person:alice"], "is_self": True},
    )
    seen_profiles: list[str] = []

    class FakeExtractor:
        def __init__(self, gateway, *, prompt_profile="current", **kwargs) -> None:
            self.gateway = gateway
            seen_profiles.append(prompt_profile)

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice is preparing graduate school applications",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )
    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--evidence-ids",
            "ev-001",
            "--prompt-profile",
            "person_targeted",
            "--allow-experimental-prompt-write",
            "--json",
        ],
    )

    assert result.exit_code == 0
    assert seen_profiles == ["person_targeted"]


def test_extract_run_rejects_unsupported_prompt_profile(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--prompt-profile",
            "bogus",
            "--json",
        ],
    )

    assert result.exit_code != 0
    assert "Invalid value for --prompt-profile: Unsupported prompt profile: bogus." in result.output
    assert "Expected one of: current, person_targeted" in result.output


def test_extract_run_allows_experimental_prompt_in_batch_mode(tmp_path) -> None:
    db_path = tmp_path / "extract.db"

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--prompt-profile",
            "person_targeted",
            "--allow-experimental-prompt-write",
            "--json",
        ],
    )

    # Should not fail with "--evidence-ids required" error
    assert "--evidence-ids" not in result.output or "require" not in result.output.lower()


def test_extract_run_rejects_experimental_prompt_without_explicit_write_ack(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--evidence-ids",
            "ev-001",
            "--prompt-profile",
            "person_targeted",
            "--json",
        ],
    )

    assert result.exit_code != 0
    assert "Experimental prompt" in result.output
    assert "profiles require" in result.output
    assert "--allow-experimental-prompt-write" in result.output


def test_extract_run_reports_zero_graph_candidates_when_no_match(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Bob runs every morning",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice likes coffee every morning",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:bob",
                            content="Bob runs every morning",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(app, ["extract", "run", "--db", str(db_path), "--limit", "2", "--json"])

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "2"
    assert payload["graph_candidate_pairs"] == "0"
    assert payload["graph_candidate_entities"] == "0"
    assert json.loads(payload["graph_candidate_preview_json"]) == []
    assert payload["relation_inference_enabled"] == "true"
    assert payload["relation_inference_preview_json"] == "[]"


def test_extract_run_relation_inference_is_audit_only_by_default(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes hand-brew coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans every morning",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice likes hand-brew coffee every morning",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice buys coffee beans every morning",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        ["extract", "run", "--db", str(db_path), "--limit", "2", "--no-write-relations", "--json"],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_enabled"] == "true"
    assert payload["relation_writeback_enabled"] == "false"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_skipped"] == "0"
    assert payload["relation_inference_failed"] == "0"
    assert payload["relation_inference_written"] == "0"
    proposal_preview = json.loads(payload["relation_inference_preview_json"])
    assert proposal_preview[0]["relation_type"] == "RELATED_TO"
    assert "coffee" in proposal_preview[0]["reason"]

    session = open_session(str(db_path))
    try:
        assert session.query(ClaimRelationORM).count() == 0
    finally:
        session.close()


def test_extract_run_default_writes_relations_without_explicit_flags(tmp_path, monkeypatch) -> None:
    """Verify new defaults: inference + writeback enabled without --infer-relations/--write-relations."""
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes hand-brew coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans every morning",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice likes hand-brew coffee every morning",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice buys coffee beans every morning",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    # No --infer-relations or --write-relations flags — uses new defaults
    result = runner.invoke(app, ["extract", "run", "--db", str(db_path), "--limit", "2", "--json"])

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_enabled"] == "true"
    assert payload["relation_writeback_enabled"] == "true"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "RELATED_TO"
    finally:
        session.close()


def test_extract_run_write_relations_persists_inferred_proposals(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_enabled"] == "true"
    assert payload["relation_writeback_enabled"] == "true"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    assert payload["relation_inference_write_failures"] == "0"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "IMPLIES"
        assert relations[0].source_claim_id == "claim-001"
        assert relations[0].target_claim_id == "claim-002"
    finally:
        session.close()


def test_extract_run_write_relations_remains_stable_after_explicit_relation_migration(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract-migrated.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )
    _apply_claim_relations_explicit_migration(str(db_path))

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_written"] == "1"
    assert payload["relation_inference_write_failures"] == "0"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "IMPLIES"
        assert relations[0].source_claim_id == "claim-001"
        assert relations[0].target_claim_id == "claim-002"
    finally:
        session.close()


def test_extract_run_write_relations_surfaces_rejection_reason(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    class FakeGraphStore:
        def __init__(self, session) -> None:
            self.session = session

        def add_relation(self, **_: object) -> ClaimRelationWriteRejected:
            return ClaimRelationWriteRejected(
                reason="missing_claim_endpoint",
                message="source_claim_id and target_claim_id must refer to existing claim rows",
            )

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr("openeternal.cli.commands.extract.GraphStore", FakeGraphStore)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_written"] == "0"
    assert payload["relation_inference_write_failures"] == "1"
    failure_preview = json.loads(payload["relation_write_failure_preview_json"])
    assert failure_preview[0]["failure_reason"] == "missing_claim_endpoint"


def test_extract_run_excludes_flagged_claims_from_relation_audit_and_writeback(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice may be a designer",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice is a designer",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice may be a designer",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                            claim_type="identity",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice is a designer",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                            claim_type="identity",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "2"
    assert payload["claims_flagged"] == "1"
    assert payload["graph_candidate_pairs"] == "0"
    assert payload["relation_inference_candidates"] == "0"
    assert payload["relation_inference_proposals"] == "0"
    assert payload["relation_inference_written"] == "0"

    session = open_session(str(db_path))
    try:
        assert session.query(ClaimRelationORM).count() == 0
        claim_store = ClaimStore(session)
        assert claim_store.get_by_id("claim-001").state == "flagged"
        assert claim_store.get_by_id("claim-002").state == "active"
    finally:
        session.close()


def test_extract_run_bridges_current_claims_to_existing_active_claims(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            evidence_id="ev-001",
            created_at="2026-04-02T00:00:00Z",
            claim_type="boundary",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["graph_candidate_pairs"] == "1"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert preview == [
        {
            "left_claim_id": "claim-existing",
            "right_claim_id": "claim-new",
            "entity_key": "person:alice",
            "left_entity_key": "person:alice",
            "right_entity_key": "person:alice",
            "shared_tokens": ["after", "alice", "quiet", "work"],
            "left_claim_type": "boundary",
            "right_claim_type": "preference",
        }
    ]

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "IMPLIES"
        assert relations[0].source_claim_id == "claim-existing"
        assert relations[0].target_claim_id == "claim-new"
    finally:
        session.close()


def test_extract_run_duplicate_merged_claims_still_bridge_relations_without_duplicate_candidates(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:02:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-002",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:03:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-003",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:04:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-boundary",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            evidence_id="ev-old-001",
            created_at="2026-04-02T00:00:00Z",
            claim_type="boundary",
        ),
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-preference",
            entity_key="person:alice",
            content="Alice prefers quiet dinners after work",
            evidence_id="ev-old-002",
            created_at="2026-04-02T00:01:00Z",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-new-003", "ev-new-002", "ev-new-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-dup-pref",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-new-003",
                            created_at="2026-04-02T00:04:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-dup-boundary-002",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-new-002",
                            created_at="2026-04-02T00:03:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-dup-boundary-001",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-new-001",
                            created_at="2026-04-02T00:02:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "3",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "0"
    assert payload["claims_merged_exact_duplicates"] == "3"
    assert payload["graph_candidate_pairs"] == "1"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert preview == [
        {
            "left_claim_id": "claim-existing-boundary",
            "right_claim_id": "claim-existing-preference",
            "entity_key": "person:alice",
            "left_entity_key": "person:alice",
            "right_entity_key": "person:alice",
            "shared_tokens": ["after", "alice", "quiet", "work"],
            "left_claim_type": "boundary",
            "right_claim_type": "preference",
        }
    ]

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "IMPLIES"
        assert relations[0].source_claim_id == "claim-existing-boundary"
        assert relations[0].target_claim_id == "claim-existing-preference"

        claims = {claim.id: claim for claim in ClaimStore(session).list_recent(limit=10)}
        assert set(claims) == {"claim-existing-boundary", "claim-existing-preference"}
        assert claims["claim-existing-boundary"].evidence_ids_list() == [
            "ev-old-001",
            "ev-new-002",
            "ev-new-001",
        ]
        assert claims["claim-existing-preference"].evidence_ids_list() == [
            "ev-old-002",
            "ev-new-003",
        ]
    finally:
        session.close()


def test_extract_run_duplicate_merged_old_claim_uses_current_touch_time_for_relation_bridge(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:02:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:03:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-boundary",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            evidence_id="ev-old-001",
            created_at="2026-01-01T00:00:00Z",
            claim_type="boundary",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-new-002", "ev-new-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new-preference",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-new-002",
                            created_at="2026-04-02T00:03:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-dup-boundary",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-new-001",
                            created_at="2026-04-02T00:02:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["claims_merged_exact_duplicates"] == "1"
    assert payload["graph_candidate_pairs"] == "1"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert preview == [
        {
            "left_claim_id": "claim-existing-boundary",
            "right_claim_id": "claim-new-preference",
            "entity_key": "person:alice",
            "left_entity_key": "person:alice",
            "right_entity_key": "person:alice",
            "shared_tokens": ["after", "alice", "quiet", "work"],
            "left_claim_type": "boundary",
            "right_claim_type": "preference",
        }
    ]

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "IMPLIES"
        assert relations[0].source_claim_id == "claim-existing-boundary"
        assert relations[0].target_claim_id == "claim-new-preference"

        claim_store = ClaimStore(session)
        assert claim_store.get_by_id("claim-existing-boundary").created_at == "2026-01-01T00:00:00Z"
    finally:
        session.close()


def test_extract_run_relation_sibling_scope_bridge_includes_existing_active_relation_claim(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new-001",
        content="Xiaoli is now building a company with the user",
        captured_at="2026-04-02T00:02:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-relation-history",
            entity_key="user.relation.xiaoli.history",
            content="User and Xiaoli were close university classmates",
            evidence_id="ev-old-001",
            created_at="2026-04-01T00:00:00Z",
            claim_type="relation",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-new-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new-relation-current",
                            entity_key="user.relation.xiaoli.current",
                            content="User and Xiaoli are now close business partners",
                            evidence_id="ev-new-001",
                            created_at="2026-04-02T00:02:00Z",
                            claim_type="relation",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "1",
            "--infer-relations",
            "--write-relations",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["graph_candidate_pairs"] == "1"
    assert payload["relation_inference_candidates"] == "1"
    assert payload["relation_inference_proposals"] == "1"
    assert payload["relation_inference_written"] == "1"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert preview == [
        {
            "left_claim_id": "claim-existing-relation-history",
            "right_claim_id": "claim-new-relation-current",
            "entity_key": "user.relation.xiaoli",
            "left_entity_key": "user.relation.xiaoli.history",
            "right_entity_key": "user.relation.xiaoli.current",
            "shared_tokens": ["close", "user", "xiaoli"],
            "left_claim_type": "relation",
            "right_claim_type": "relation",
        }
    ]

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].relation_type == "RELATED_TO"
        assert relations[0].source_claim_id == "claim-existing-relation-history"
        assert relations[0].target_claim_id == "claim-new-relation-current"
    finally:
        session.close()


def test_extract_run_does_not_backfill_existing_existing_relations_when_bridging(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes pour-over coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans every morning",
        captured_at="2026-04-02T00:01:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-003",
        content="Alice drinks coffee every morning before work",
        captured_at="2026-04-02T00:02:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-001",
            entity_key="person:alice",
            content="Alice likes pour-over coffee every morning",
            evidence_id="ev-001",
            created_at="2026-04-02T00:00:00Z",
        ),
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing-002",
            entity_key="person:alice",
            content="Alice buys coffee beans every morning",
            evidence_id="ev-002",
            created_at="2026-04-02T00:01:00Z",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 3
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new",
                            entity_key="person:alice",
                            content="Alice drinks coffee every morning before work",
                            evidence_id="ev-003",
                            created_at="2026-04-02T00:02:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "3",
            "--infer-relations",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["graph_candidate_pairs"] == "2"
    assert payload["relation_inference_candidates"] == "2"
    preview = json.loads(payload["graph_candidate_preview_json"])
    assert {item["left_claim_id"] for item in preview} == {
        "claim-existing-001",
        "claim-existing-002",
    }
    assert {item["right_claim_id"] for item in preview} == {"claim-new"}
    assert all(item["entity_key"] == "person:alice" for item in preview)


def test_extract_run_preserves_user_relation_metadata_during_writeback_bridge(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            evidence_id="ev-001",
            created_at="2026-04-02T00:00:00Z",
            claim_type="boundary",
        ),
    )

    session = open_session(str(db_path))
    try:
        session.add(
            ClaimRelationORM(
                id="rel-user-001",
                source_claim_id="claim-existing",
                target_claim_id="claim-new",
                relation_type="IMPLIES",
                confidence=0.95,
                evidence_ids='["ev-user-001"]',
                inferred_by="user",
                created_at="2026-04-02T00:00:00Z",
                updated_at="2026-04-02T00:00:00Z",
            )
        )
        session.commit()
    finally:
        session.close()

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_written"] == "1"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].id == "rel-user-001"
        assert relations[0].inferred_by == "user"
        assert relations[0].confidence == 0.95
        assert json.loads(relations[0].evidence_ids) == ["ev-user-001", "ev-001", "ev-002"]
    finally:
        session.close()


def test_extract_run_does_not_downgrade_existing_non_user_relation_confidence(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes pour-over coffee after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans after work",
        captured_at="2026-04-02T00:01:00Z",
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing",
            entity_key="person:alice",
            content="Alice likes pour-over coffee after work",
            evidence_id="ev-001",
            created_at="2026-04-02T00:00:00Z",
        ),
    )

    session = open_session(str(db_path))
    try:
        session.add(
            ClaimRelationORM(
                id="rel-llm-001",
                source_claim_id="claim-existing",
                target_claim_id="claim-new",
                relation_type="RELATED_TO",
                confidence=0.88,
                evidence_ids='["ev-llm-001"]',
                inferred_by="llm",
                created_at="2026-04-02T00:00:00Z",
                updated_at="2026-04-02T00:00:00Z",
            )
        )
        session.commit()
    finally:
        session.close()

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-new",
                            entity_key="person:alice",
                            content="Alice buys coffee beans after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--write-relations",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_written"] == "1"

    session = open_session(str(db_path))
    try:
        relations = session.query(ClaimRelationORM).all()
        assert len(relations) == 1
        assert relations[0].id == "rel-llm-001"
        assert relations[0].confidence == 0.88
        assert relations[0].inferred_by == "llm"
        assert json.loads(relations[0].evidence_ids) == ["ev-llm-001", "ev-001", "ev-002"]
    finally:
        session.close()


def test_extract_run_rejects_writeback_without_inference(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            return []

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        ["extract", "run", "--db", str(db_path), "--no-infer-relations", "--json"],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_enabled"] == "false"
    assert payload["relation_writeback_enabled"] == "false"


def test_extract_run_rejects_candidate_filters_with_explicit_evidence_ids(
    tmp_path, monkeypatch
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            return []

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--evidence-ids",
            "ev-001",
            "--self-only",
            "--json",
        ],
    )

    assert result.exit_code != 0
    assert "--evidence-ids" in result.output


def test_extract_run_supports_llm_relation_inference_mode(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice needs quiet evenings after work",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice prefers quiet dinners after work",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice needs quiet evenings after work",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                            claim_type="boundary",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice prefers quiet dinners after work",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    class FakeGatewayResponse:
        def __init__(self, content: str) -> None:
            self.content = content

    class FakeGateway:
        def __init__(self, *args, **kwargs) -> None:
            self.args = args
            self.kwargs = kwargs

        async def generate(self, prompt: str, **_: object) -> FakeGatewayResponse:
            assert "Return only one JSON object" in prompt
            return FakeGatewayResponse(
                """
                {
                  "has_relation": true,
                  "relation_type": "IMPLIES",
                  "confidence": 0.88,
                  "reason": "boundary implies preference",
                  "source_claim_id": "claim-001",
                  "target_claim_id": "claim-002"
                }
                """
            )

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr("openeternal.cli.commands.extract.LLMGateway", FakeGateway)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--relation-inference-mode",
            "llm",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_mode"] == "llm"
    assert payload["relation_inference_proposals"] == "1"
    preview = json.loads(payload["relation_inference_preview_json"])
    assert preview[0]["relation_type"] == "IMPLIES"
    assert preview[0]["inferred_by"] == "llm"


def test_extract_run_reports_llm_relation_parse_failures(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Alice likes coffee every morning",
        captured_at="2026-04-02T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Alice buys coffee beans every morning",
        captured_at="2026-04-02T00:01:00Z",
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert len(evidences) == 2
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Alice likes coffee every morning",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="person:alice",
                            content="Alice buys coffee beans every morning",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    class FakeGatewayResponse:
        def __init__(self, content: str) -> None:
            self.content = content

    class FakeGateway:
        def __init__(self, *args, **kwargs) -> None:
            self.args = args
            self.kwargs = kwargs

        async def generate(self, prompt: str, **_: object) -> FakeGatewayResponse:
            assert "Return only one JSON object" in prompt
            return FakeGatewayResponse("not json")

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr("openeternal.cli.commands.extract.LLMGateway", FakeGateway)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "2",
            "--infer-relations",
            "--relation-inference-mode",
            "llm",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["relation_inference_mode"] == "llm"
    assert payload["relation_inference_failed"] == "1"
    failure_preview = json.loads(payload["relation_inference_failure_preview_json"])
    assert failure_preview[0]["failure_reason"] == "parse_error"


def test_extract_run_skips_evidence_already_claimed_by_default(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I want to build a personal memory system.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="I need strong retrieval and control for that memory system.",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_claim(
        str(db_path),
        _claim(
            "claim-existing",
            entity_key="user.project.memory_system",
            content="User wants to build a personal memory system.",
            evidence_id="ev-001",
            created_at="2026-04-02T00:00:00Z",
            claim_type="event",
        ),
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-002"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="user.project.memory_system.goal",
                            content="User needs strong retrieval and control for the memory system.",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                            claim_type="opinion",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "10",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["evidence_processed"] == "1"
    assert payload["candidate_skip_claimed_evidence"] == "true"
    assert payload["claims_extracted"] == "1"
    assert payload["claims_merged_exact_duplicates"] == "0"


def test_extract_run_merges_exact_duplicate_claims_and_evidence_ids(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I like quiet mornings and coffee.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Quiet mornings and coffee work well for me.",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-002", "ev-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="user.food.favorite",
                            content="User likes quiet mornings and coffee.",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="user.food.favorite",
                            content="  user likes quiet mornings and COFFEE. ",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "10",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["claims_merged_exact_duplicates"] == "1"
    assert payload["graph_candidate_pairs"] == "0"

    session = open_session(str(db_path))
    try:
        claims = ClaimStore(session).list_recent(limit=10)
        assert len(claims) == 1
        assert claims[0].entity_key == "user.food.favorite"
        assert claims[0].evidence_ids_list() == ["ev-002", "ev-001"]
    finally:
        session.close()


def test_extract_run_preference_claims_skip_exact_dedup(tmp_path, monkeypatch) -> None:
    """Preference claims (user.preference.*) bypass exact duplicate guard
    to preserve time series for preference_trends analysis."""
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I like quiet mornings and coffee.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Quiet mornings and coffee work well for me.",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="user.preference.mornings",
                            content="User likes quiet mornings and coffee.",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="user.preference.mornings",
                            content="User likes quiet mornings and coffee.",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "10",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--include-claimed-evidence",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "2"
    assert payload["claims_merged_exact_duplicates"] == "0"

    session = open_session(str(db_path))
    try:
        claims = ClaimStore(session).list_recent(limit=10)
        assert len(claims) == 2
        assert all(c.entity_key == "user.preference.mornings" for c in claims)
    finally:
        session.close()


def test_extract_run_short_circuits_exact_duplicates_before_conflict_resolution(
    tmp_path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="I like quiet mornings and coffee.",
        captured_at="2026-04-02T00:00:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-002",
        content="Quiet mornings and coffee still work well for me.",
        captured_at="2026-04-02T00:01:00Z",
        evidence_type="chat_text",
        metadata_json={"is_self": True},
    )

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            assert [ev.id for ev in evidences] == ["ev-002", "ev-001"]
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="user.food.favorite",
                            content="User likes quiet mornings and coffee.",
                            evidence_id="ev-002",
                            created_at="2026-04-02T00:01:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-002",
                            entity_key="user.food.favorite",
                            content="user likes quiet mornings and coffee.",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--limit",
            "10",
            "--source-type",
            "chat_text",
            "--self-only",
            "--min-content-length",
            "20",
            "--include-claimed-evidence",
            "--resolve-conflicts",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"
    assert payload["claims_merged_exact_duplicates"] == "1"

    session = open_session(str(db_path))
    try:
        claims = ClaimStore(session).list_recent(limit=10)
        assert len(claims) == 1
        assert claims[0].evidence_ids_list() == ["ev-002", "ev-001"]
    finally:
        session.close()


def test_extract_run_since_until_filters_evidence(tmp_path, monkeypatch) -> None:
    """extract run --since/--until should filter evidence by captured_at."""
    db_path = tmp_path / "extract-temporal.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-old",
        content="I prefer quiet mornings for focused work and reading.",
        captured_at="2026-01-15T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-mid",
        content="I enjoy afternoon walks in the park with friends.",
        captured_at="2026-03-15T00:00:00Z",
    )
    _seed_evidence(
        str(db_path),
        evidence_id="ev-new",
        content="I love evening coffee and late night coding sessions.",
        captured_at="2026-05-15T00:00:00Z",
    )

    captured_ids: list[str] = []

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            captured_ids.extend([ev.id for ev in evidences])
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            f"claim-{ev.id}",
                            entity_key="person:self",
                            content=f"Claim from {ev.id}",
                            evidence_id=ev.id,
                            created_at=ev.captured_at,
                        )
                        for ev in evidences
                    ],
                    raw_response="[]",
                    parse_errors=[],
                )
            ]

    monkeypatch.setitem(
        sys.modules,
        "openeternal.adapters.mem0_adapter",
        types.ModuleType("openeternal.adapters.mem0_adapter"),
    )
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.MemoryExtractor",
        FakeExtractor,
    )
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.LLMGateway",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        [
            "extract",
            "run",
            "--db",
            str(db_path),
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
            "--skip-safety-gate",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = _parse_key_values(result.stdout)
    assert payload["claims_extracted"] == "1"


def test_extract_run_pre_extract_entities(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    # Evidence with wikilink entity mentions
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Meeting with [[person:alice]] about the project. @person:bob also joined.",
        captured_at="2026-04-02T00:00:00Z",
        metadata_json={"chat_name": "work"},
    )

    captured_evidences: list = []

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            captured_evidences.extend(evidences)
            return [
                ExtractionResult(
                    claims=[
                        _claim(
                            "claim-001",
                            entity_key="person:alice",
                            content="Met with Alice about the project",
                            evidence_id="ev-001",
                            created_at="2026-04-02T00:00:00Z",
                        )
                    ],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        ["extract", "run", "--db", str(db_path), "--limit", "1", "--pre-extract-entities"],
    )

    assert result.exit_code == 0, result.stderr
    assert "Entity regex: enriched 1/1" in result.stdout
    # Verify metadata was enriched with detected people
    assert len(captured_evidences) == 1
    meta = captured_evidences[0].metadata_json
    assert "person:alice" in meta["people"]
    assert "person:bob" in meta["people"]
    # Original metadata preserved
    assert meta["chat_name"] == "work"


def test_extract_run_no_pre_extract_by_default(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "extract.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        content="Meeting with [[person:alice]] about the project.",
        captured_at="2026-04-02T00:00:00Z",
        metadata_json={"chat_name": "work"},
    )

    captured_evidences: list = []

    class FakeExtractor:
        def __init__(self, gateway, **kwargs) -> None:
            self.gateway = gateway

        async def extract_many(self, evidences, **kwargs):
            captured_evidences.extend(evidences)
            return [
                ExtractionResult(
                    claims=[],
                    raw_response="[]",
                    parse_errors=[],
                ),
            ]

    monkeypatch.setattr("openeternal.cli.commands.extract.MemoryExtractor", FakeExtractor)
    monkeypatch.setattr(
        "openeternal.cli.commands.extract.load_llm_config",
        lambda: LLMConfig(
            provider="ollama",
            base_url="http://localhost:11434",
            model="fake",
            api_key=None,
        ),
    )

    result = runner.invoke(
        app,
        ["extract", "run", "--db", str(db_path), "--limit", "1"],
    )

    assert result.exit_code == 0, result.stderr
    assert "Entity regex" not in result.stdout
    # Metadata should NOT have people enrichment
    assert len(captured_evidences) == 1
    meta = captured_evidences[0].metadata_json
    assert "people" not in meta
