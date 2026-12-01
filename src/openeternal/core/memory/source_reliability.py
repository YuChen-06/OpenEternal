"""Source Reliability Tracker - 来源可靠性追踪

Per-source accuracy tracking for confidence scoring.
Each evidence source (e.g. "wechat", "file", "obsidian") gets a reliability
score derived from its confirmed/rejected claim ratio.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from openeternal.utils.json import json_dumps

_DEFAULT_SCORE = 0.5
_PERSISTENCE_FILE = "source_reliability.json"


class SourceReliabilityTracker:
    """Track per-source accuracy over time.

    Maintains an in-memory dict of source stats and periodically persists
    to a JSON file under the state directory.

    Attributes:
        _sources: {source_name: {"total": int, "confirmed": int, "rejected": int}}
    """

    def __init__(self, *, persist_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._sources: dict[str, dict[str, int]] = {}
        self._persist_path = persist_path
        if persist_path is not None:
            self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, source: str, *, confirmed: bool) -> None:
        """Record a claim outcome for *source*.

        Args:
            source: Evidence source name (e.g. "wechat", "obsidian", "file").
            confirmed: True if the claim was confirmed, False if rejected.
        """
        with self._lock:
            entry = self._sources.setdefault(source, {"total": 0, "confirmed": 0, "rejected": 0})
            entry["total"] += 1
            if confirmed:
                entry["confirmed"] += 1
            else:
                entry["rejected"] += 1

            if self._persist_path is not None:
                self._save()

    def get(self, source: str) -> float:
        """Return reliability score for *source* (0.0 - 1.0).

        Score = confirmed / (confirmed + rejected).
        Returns ``_DEFAULT_SCORE`` for unknown sources (no history).
        """
        with self._lock:
            entry = self._sources.get(source)
            if entry is None:
                return _DEFAULT_SCORE
            confirmed = entry["confirmed"]
            rejected = entry["rejected"]
            total = confirmed + rejected
            if total == 0:
                return _DEFAULT_SCORE
            return confirmed / total

    def get_all(self) -> dict[str, float]:
        """Return reliability scores for all known sources."""
        with self._lock:
            result: dict[str, float] = {}
            for source, entry in self._sources.items():
                confirmed = entry["confirmed"]
                rejected = entry["rejected"]
                total = confirmed + rejected
                if total > 0:
                    result[source] = confirmed / total
                else:
                    result[source] = _DEFAULT_SCORE
            return result

    def get_stats(self, source: str) -> dict[str, int] | None:
        """Return raw stats dict for *source*, or None if unknown."""
        with self._lock:
            entry = self._sources.get(source)
            if entry is None:
                return None
            return dict(entry)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> None:
        """Load state from JSON file (best-effort)."""
        if self._persist_path is None:
            return
        try:
            data = json.loads(self._persist_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._sources = {
                    k: v
                    for k, v in data.items()
                    if isinstance(v, dict)
                    and all(isinstance(v.get(f), int) for f in ("total", "confirmed", "rejected"))
                }
        except (json.JSONDecodeError, OSError):
            self._sources = {}

    def _save(self) -> None:
        """Persist state to JSON file (best-effort, caller holds lock externally)."""
        if self._persist_path is None:
            return
        try:
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            self._persist_path.write_text(
                json_dumps(self._sources, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass  # persistence is best-effort


# ------------------------------------------------------------------
# Module-level singleton (lazy)
# ------------------------------------------------------------------

_default_tracker: SourceReliabilityTracker | None = None
_singleton_lock = threading.Lock()


def get_default_tracker() -> SourceReliabilityTracker:
    """Return the module-level singleton tracker.

    On first call it tries to locate a persistence path via
    ``openeternal.infrastructure.paths.get_state_dir()``; if the import
    fails (e.g. during tests with minimal deps) it falls back to an
    in-memory-only tracker.
    """
    global _default_tracker  # noqa: PLW0603
    if _default_tracker is not None:
        return _default_tracker
    with _singleton_lock:
        if _default_tracker is not None:
            return _default_tracker
        persist_path: Path | None = None
        try:
            from openeternal.infrastructure.paths import get_state_dir

            persist_path = get_state_dir() / _PERSISTENCE_FILE
        except ImportError:
            pass  # get_state_dir unavailable in test/embedded contexts
        _default_tracker = SourceReliabilityTracker(persist_path=persist_path)
        return _default_tracker


def update_source_reliability(source: str, *, confirmed: bool) -> None:
    """Convenience wrapper: update the default tracker."""
    get_default_tracker().update(source, confirmed=confirmed)


def get_source_reliability(source: str) -> float:
    """Convenience wrapper: get reliability for a source from the default tracker."""
    return get_default_tracker().get(source)


def get_all_reliabilities() -> dict[str, float]:
    """Convenience wrapper: get all reliabilities from the default tracker."""
    return get_default_tracker().get_all()
