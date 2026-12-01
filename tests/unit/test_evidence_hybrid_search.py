"""Tests for evidence search hybrid mode: merge logic, vector degradation, CLI."""

from __future__ import annotations

import sys
import types

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.cli.commands.evidence import _merge_hybrid_results, _vector_search
from openeternal.core.evidence.factory import new_evidence
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore

runner = CliRunner()


# --- _merge_hybrid_results unit tests ---


def test_merge_empty_both() -> None:
    result = _merge_hybrid_results([], [], limit=10)
    assert result == []


def test_merge_vector_only() -> None:
    vector = [{"id": "v1", "content": "hello world"}]
    result = _merge_hybrid_results(vector, [], limit=10)
    assert len(result) == 1
    assert result[0]["id"] == "v1"


def test_merge_text_only() -> None:
    text = [{"id": "t1", "content": "hello world"}]
    result = _merge_hybrid_results([], text, limit=10)
    assert len(result) == 1
    assert result[0]["id"] == "t1"


def test_merge_dedup_by_content_prefix() -> None:
    """Text results with same 80-char content prefix as vector results are deduped."""
    base = "A" * 80  # exactly 80 chars
    vector = [{"id": "v1", "content": base + " vector suffix"}]
    text = [{"id": "t1", "content": base + " text suffix with different ending"}]
    result = _merge_hybrid_results(vector, text, limit=10)
    assert len(result) == 1
    assert result[0]["id"] == "v1"


def test_merge_different_content_not_deduped() -> None:
    """Different content prefixes are kept as separate results."""
    vector = [{"id": "v1", "content": "Alice likes coffee"}]
    text = [{"id": "t1", "content": "Bob prefers tea over coffee"}]
    result = _merge_hybrid_results(vector, text, limit=10)
    assert len(result) == 2
    assert result[0]["id"] == "v1"
    assert result[1]["id"] == "t1"


def test_merge_respects_limit() -> None:
    vector = [{"id": f"v{i}", "content": f"vector content {i}"} for i in range(5)]
    text = [{"id": f"t{i}", "content": f"text content {i}"} for i in range(5)]
    result = _merge_hybrid_results(vector, text, limit=3)
    assert len(result) == 3


def test_merge_vector_first_ordering() -> None:
    """Vector results come before text results in merged output."""
    vector = [{"id": "v1", "content": "alpha"}]
    text = [{"id": "t1", "content": "beta"}]
    result = _merge_hybrid_results(vector, text, limit=10)
    assert result[0]["id"] == "v1"
    assert result[1]["id"] == "t1"


def test_merge_empty_content_key() -> None:
    """Results with empty content are still handled."""
    vector = [{"id": "v1", "content": ""}]
    text = [{"id": "t1", "content": ""}]
    result = _merge_hybrid_results(vector, text, limit=10)
    assert len(result) == 1


def test_merge_missing_content_key() -> None:
    """Results without content key use empty string as dedup key."""
    vector = [{"id": "v1"}]
    text = [{"id": "t1"}]
    result = _merge_hybrid_results(vector, text, limit=10)
    assert len(result) == 1


# --- _vector_search graceful degradation ---


def test_vector_search_returns_empty_on_import_error(monkeypatch) -> None:
    """When mem0_adapter cannot be imported, returns empty list."""
    monkeypatch.delitem(sys.modules, "openeternal.adapters.mem0_adapter", raising=False)

    import builtins

    original_import = builtins.__import__

    def blocking_import(name, *args, **kwargs):
        if name == "openeternal.adapters.mem0_adapter":
            raise ImportError("mem0 not installed")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", blocking_import)
    result = _vector_search(query="test", limit=10)
    assert result == []


def test_vector_search_returns_empty_on_runtime_error(monkeypatch) -> None:
    """When Mem0Adapter raises at runtime, returns empty list."""

    class BrokenAdapter:
        def __init__(self, cfg):
            pass

        def search_memories(self, query):
            raise RuntimeError("qdrant unreachable")

    mod = types.ModuleType("openeternal.adapters.mem0_adapter")
    mod.Mem0Adapter = BrokenAdapter
    mod.load_mem0_config = lambda: {}
    monkeypatch.setitem(sys.modules, "openeternal.adapters.mem0_adapter", mod)

    result = _vector_search(query="test", limit=10)
    assert result == []


# --- evidence search --mode hybrid CLI ---


def _seed(db_path: str, eid: str, content: str) -> None:
    session = open_session(db_path)
    try:
        store = EvidenceStore(session)
        ev = new_evidence(
            content=content,
            source=f"test://{eid}",
            captured_at="2026-05-07T00:00:00Z",
            ingested_at="2026-05-07T00:00:00Z",
            type="text",
            metadata_json={},
        )
        ev = ev.__class__(
            id=eid,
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


def test_evidence_search_hybrid_falls_back_to_text(tmp_path, monkeypatch) -> None:
    """When vector search returns empty, hybrid mode falls back to text results."""
    db_path = tmp_path / "hybrid.db"
    _seed(str(db_path), "ev-001", "Alice likes coffee")

    # Make vector search return empty by injecting broken module
    class BrokenAdapter:
        def __init__(self, cfg):
            pass

        def search_memories(self, query):
            raise RuntimeError("no vector backend")

    mod = types.ModuleType("openeternal.adapters.mem0_adapter")
    mod.Mem0Adapter = BrokenAdapter
    mod.load_mem0_config = lambda: {}
    monkeypatch.setitem(sys.modules, "openeternal.adapters.mem0_adapter", mod)

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "coffee", "--db", str(db_path), "--mode", "hybrid"],
    )
    assert result.exit_code == 0, result.output
    assert "ev-001" in result.output


def test_evidence_search_text_mode_works(tmp_path) -> None:
    """Text mode works without any vector dependency."""
    db_path = tmp_path / "text.db"
    _seed(str(db_path), "ev-001", "Alice likes coffee")

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "coffee", "--db", str(db_path), "--mode", "text"],
    )
    assert result.exit_code == 0, result.output
    assert "ev-001" in result.output


def test_evidence_search_invalid_mode(tmp_path) -> None:
    """Invalid mode returns error."""
    db_path = tmp_path / "invalid.db"
    _seed(str(db_path), "ev-001", "test")

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "test", "--db", str(db_path), "--mode", "invalid"],
    )
    assert result.exit_code != 0
