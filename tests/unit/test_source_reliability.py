"""Tests for openeternal.core.memory.source_reliability"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from openeternal.core.memory.source_reliability import (
    SourceReliabilityTracker,
    get_all_reliabilities,
    get_source_reliability,
    update_source_reliability,
)


# ---------------------------------------------------------------------------
# Basic update / get
# ---------------------------------------------------------------------------


class TestUpdateAndGet:
    def test_unknown_source_returns_default(self) -> None:
        tracker = SourceReliabilityTracker()
        assert tracker.get("nonexistent") == 0.5

    def test_single_confirmed(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("wechat", confirmed=True)
        assert tracker.get("wechat") == 1.0

    def test_single_rejected(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("wechat", confirmed=False)
        assert tracker.get("wechat") == 0.0

    def test_mixed_outcomes(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("obsidian", confirmed=True)
        tracker.update("obsidian", confirmed=True)
        tracker.update("obsidian", confirmed=False)
        # 2 confirmed / 3 total = 0.666...
        score = tracker.get("obsidian")
        assert abs(score - 2 / 3) < 1e-9

    def test_multiple_sources_independent(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("wechat", confirmed=True)
        tracker.update("wechat", confirmed=True)
        tracker.update("file", confirmed=False)
        assert tracker.get("wechat") == 1.0
        assert tracker.get("file") == 0.0

    def test_get_returns_known_default_for_zero_counts(self) -> None:
        """Source created with no confirmed/rejected returns default."""
        tracker = SourceReliabilityTracker()
        tracker._sources["empty"] = {"total": 0, "confirmed": 0, "rejected": 0}
        assert tracker.get("empty") == 0.5


# ---------------------------------------------------------------------------
# get_all / get_stats
# ---------------------------------------------------------------------------


class TestGetAllAndStats:
    def test_get_all(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("a", confirmed=True)
        tracker.update("b", confirmed=False)
        result = tracker.get_all()
        assert result == {"a": 1.0, "b": 0.0}

    def test_get_all_empty(self) -> None:
        tracker = SourceReliabilityTracker()
        assert tracker.get_all() == {}

    def test_get_stats_known(self) -> None:
        tracker = SourceReliabilityTracker()
        tracker.update("src", confirmed=True)
        tracker.update("src", confirmed=False)
        stats = tracker.get_stats("src")
        assert stats is not None
        assert stats["total"] == 2
        assert stats["confirmed"] == 1
        assert stats["rejected"] == 1

    def test_get_stats_returns_copy(self) -> None:
        """Mutating the returned dict should not affect the tracker."""
        tracker = SourceReliabilityTracker()
        tracker.update("src", confirmed=True)
        stats = tracker.get_stats("src")
        stats["confirmed"] = 999  # type: ignore[typeddict-item]
        assert tracker.get_stats("src")["confirmed"] == 1  # type: ignore[index]

    def test_get_stats_unknown(self) -> None:
        tracker = SourceReliabilityTracker()
        assert tracker.get_stats("nope") is None


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


class TestPersistence:
    def test_save_and_reload(self, tmp_path: Path) -> None:
        persist = tmp_path / "sr.json"
        t1 = SourceReliabilityTracker(persist_path=persist)
        t1.update("wechat", confirmed=True)
        t1.update("wechat", confirmed=True)
        t1.update("wechat", confirmed=False)
        # Reload from disk
        t2 = SourceReliabilityTracker(persist_path=persist)
        assert t2.get("wechat") == 2 / 3
        stats = t2.get_stats("wechat")
        assert stats == {"total": 3, "confirmed": 2, "rejected": 1}

    def test_persist_creates_parent_dirs(self, tmp_path: Path) -> None:
        deep = tmp_path / "a" / "b" / "sr.json"
        t = SourceReliabilityTracker(persist_path=deep)
        t.update("x", confirmed=True)
        assert deep.exists()
        data = json.loads(deep.read_text(encoding="utf-8"))
        assert data["x"]["confirmed"] == 1

    def test_corrupt_json_falls_back_to_empty(self, tmp_path: Path) -> None:
        persist = tmp_path / "bad.json"
        persist.write_text("not json!", encoding="utf-8")
        t = SourceReliabilityTracker(persist_path=persist)
        assert t.get_all() == {}

    def test_non_dict_json_falls_back(self, tmp_path: Path) -> None:
        persist = tmp_path / "list.json"
        persist.write_text('[1, 2, 3]', encoding="utf-8")
        t = SourceReliabilityTracker(persist_path=persist)
        assert t.get_all() == {}

    def test_persistence_update_writes_to_disk(self, tmp_path: Path) -> None:
        persist = tmp_path / "live.json"
        t = SourceReliabilityTracker(persist_path=persist)
        t.update("a", confirmed=True)
        data = json.loads(persist.read_text(encoding="utf-8"))
        assert data["a"]["confirmed"] == 1


# ---------------------------------------------------------------------------
# Thread safety (smoke test)
# ---------------------------------------------------------------------------


class TestConcurrency:
    def test_concurrent_updates(self) -> None:
        tracker = SourceReliabilityTracker()
        errors: list[Exception] = []

        def worker() -> None:
            try:
                for _ in range(100):
                    tracker.update("shared", confirmed=True)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        stats = tracker.get_stats("shared")
        assert stats is not None
        assert stats["total"] == 1000
        assert stats["confirmed"] == 1000


# ---------------------------------------------------------------------------
# Convenience wrappers
# ---------------------------------------------------------------------------


class TestConvenienceWrappers:
    def test_update_source_reliability(self) -> None:
        # These use the module-level singleton; just verify no error
        update_source_reliability("test_src", confirmed=True)
        score = get_source_reliability("test_src")
        assert score >= 0.0

    def test_get_all_reliabilities(self) -> None:
        result = get_all_reliabilities()
        assert isinstance(result, dict)
