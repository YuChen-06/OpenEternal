"""Tests for extract run --vector-index/--no-vector-index flag."""

from __future__ import annotations

import sys
import types
from unittest.mock import patch

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.core.evidence.factory import new_evidence
from openeternal.core.memory import Claim, ExtractionResult
from openeternal.infrastructure.config import LLMConfig
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore

runner = CliRunner()

_FAKE_LLM_CONFIG = LLMConfig(
    provider="ollama",
    base_url="http://localhost:11434",
    model="test-model",
    api_key=None,
)


def _seed_evidence(db_path: str, evidence_id: str, content: str) -> None:
    session = open_session(db_path)
    try:
        store = EvidenceStore(session)
        ev = new_evidence(
            content=content,
            source=f"test://{evidence_id}",
            captured_at="2026-05-07T00:00:00Z",
            ingested_at="2026-05-07T00:00:00Z",
            type="text",
            metadata_json={},
        )
        ev = ev.__class__(
            id=evidence_id,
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


def _make_claim(claim_id: str, evidence_id: str) -> Claim:
    return Claim(
        id=claim_id,
        claim_type="preference",
        entity_key="person:test",
        content="test claim content",
        confidence=0.9,
        evidence_ids=[evidence_id],
        created_at="2026-05-07T00:00:00Z",
    )


class FakeExtractor:
    def __init__(self, gateway, **kwargs):
        pass

    async def extract_many(self, evidences, **kwargs):
        return [
            ExtractionResult(
                claims=[_make_claim("claim-001", evidences[0].id)],
                raw_response="[]",
                parse_errors=[],
            )
        ]


def _make_mem0_fake_module(adapter_cls):
    mod = types.ModuleType("openeternal.adapters.mem0_adapter")
    mod.Mem0Adapter = adapter_cls
    mod.load_mem0_config = lambda: types.SimpleNamespace(
        llm_api_key="test-key",
        embedder_api_key=None,
    )
    return mod


def test_extract_vector_index_enabled_by_default(tmp_path, monkeypatch) -> None:
    """--vector-index is the default; vector indexing runs after extraction."""
    db_path = tmp_path / "vi.db"
    _seed_evidence(str(db_path), "ev-001", "Alice likes coffee")

    index_calls: list[str] = []

    class FakeMem0Adapter:
        def __init__(self, cfg):
            pass

        def extract_claims(self, evidence, *, infer=False):
            index_calls.append(evidence.id)

    monkeypatch.setattr(
        "openeternal.cli.commands.extract.MemoryExtractor",
        FakeExtractor,
    )
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path))
    monkeypatch.setitem(
        sys.modules,
        "openeternal.adapters.mem0_adapter",
        _make_mem0_fake_module(FakeMem0Adapter),
    )

    with patch("openeternal.cli.commands.extract.load_llm_config", return_value=_FAKE_LLM_CONFIG):
        result = runner.invoke(
            app,
            ["extract", "run", "--db", str(db_path), "--limit", "1"],
        )
    assert result.exit_code == 0, result.output
    assert "Vector indexed: 1" in result.output


def test_extract_no_vector_index_skips(tmp_path, monkeypatch) -> None:
    """--no-vector-index skips vector indexing entirely."""
    db_path = tmp_path / "nvi.db"
    _seed_evidence(str(db_path), "ev-001", "Alice likes coffee")

    monkeypatch.setattr(
        "openeternal.cli.commands.extract.MemoryExtractor",
        FakeExtractor,
    )

    with patch("openeternal.cli.commands.extract.load_llm_config", return_value=_FAKE_LLM_CONFIG):
        result = runner.invoke(
            app,
            ["extract", "run", "--db", str(db_path), "--limit", "1", "--no-vector-index"],
        )
    assert result.exit_code == 0, result.output
    assert "Vector indexed" not in result.output


def test_extract_vector_index_failure_does_not_block(tmp_path, monkeypatch) -> None:
    """Vector indexing failure logs warning but doesn't fail extraction."""
    db_path = tmp_path / "vif.db"
    _seed_evidence(str(db_path), "ev-001", "Alice likes coffee")

    class FailingMem0Adapter:
        def __init__(self, cfg):
            pass

        def extract_claims(self, evidence, *, infer=False):
            raise RuntimeError("embedder API unreachable")

    monkeypatch.setattr(
        "openeternal.cli.commands.extract.MemoryExtractor",
        FakeExtractor,
    )
    monkeypatch.setitem(
        sys.modules,
        "openeternal.adapters.mem0_adapter",
        _make_mem0_fake_module(FailingMem0Adapter),
    )

    with patch("openeternal.cli.commands.extract.load_llm_config", return_value=_FAKE_LLM_CONFIG):
        result = runner.invoke(
            app,
            ["extract", "run", "--db", str(db_path), "--limit", "1"],
        )
    assert result.exit_code == 0, result.output
    assert "Claims: 1 extracted" in result.output
    assert "Vector indexed" not in result.output
