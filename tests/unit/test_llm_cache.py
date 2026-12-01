"""Tests for LLMResponseCache (model version, sharding, capacity cap)."""
from __future__ import annotations

from pathlib import Path

from openeternal.infrastructure.llm.cache import LLMResponseCache


class TestModelVersion:
    def test_same_prompt_different_model_miss(self, tmp_path: Path) -> None:
        cache_a = LLMResponseCache(tmp_path, model="gpt-4o")
        cache_a.put("hello", "response-a")

        cache_b = LLMResponseCache(tmp_path, model="gpt-4.1")
        assert cache_b.get("hello") is None

    def test_same_model_hits(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="gpt-4o")
        cache.put("hello", "response")
        assert cache.get("hello") == "response"

    def test_default_empty_model(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path)
        cache.put("hello", "response")
        assert cache.get("hello") == "response"


class TestDirectorySharding:
    def test_files_in_subdirectories(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test")
        cache.put("prompt1", "resp1")
        cache.put("prompt2", "resp2")

        # Check that files are in subdirectories, not flat
        json_files = list(tmp_path.rglob("*.json"))
        assert len(json_files) == 2
        for f in json_files:
            # Parent should be a 2-char subdirectory, not tmp_path itself
            assert f.parent != tmp_path
            assert len(f.parent.name) == 2

    def test_read_write_roundtrip(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test")
        cache.put("my prompt", "my response")
        assert cache.get("my prompt") == "my response"

    def test_corrupted_entry_deleted(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test")
        key = cache._key("test")
        path = cache._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json", encoding="utf-8")

        assert cache.get("test") is None
        assert not path.exists()


class TestCapacityCap:
    def test_eviction_triggered(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test", max_files=5)
        for i in range(7):
            cache.put(f"prompt-{i}", f"resp-{i}")

        # Should have evicted down to ~5 files
        remaining = list(tmp_path.rglob("*.json"))
        assert len(remaining) <= 6  # some tolerance

    def test_no_eviction_under_cap(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test", max_files=100)
        for i in range(5):
            cache.put(f"prompt-{i}", f"resp-{i}")

        remaining = list(tmp_path.rglob("*.json"))
        assert len(remaining) == 5

    def test_eviction_preserves_recent(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test", max_files=3)
        cache.put("old1", "resp1")
        cache.put("old2", "resp2")
        cache.put("old3", "resp3")
        cache.put("new", "resp-new")  # triggers eviction

        # "new" should survive
        assert cache.get("new") == "resp-new"


class TestAtomicWrite:
    def test_no_temp_files残留(self, tmp_path: Path) -> None:  # noqa: N802
        cache = LLMResponseCache(tmp_path, model="test")
        cache.put("prompt", "response")

        tmp_files = list(tmp_path.rglob("*.tmp"))
        assert len(tmp_files) == 0

    def test_concurrent_writes_dont_corrupt(self, tmp_path: Path) -> None:
        cache = LLMResponseCache(tmp_path, model="test")
        # Simulate rapid writes to same key
        for i in range(10):
            cache.put("same-key", f"response-{i}")

        result = cache.get("same-key")
        assert result is not None
        assert result.startswith("response-")
