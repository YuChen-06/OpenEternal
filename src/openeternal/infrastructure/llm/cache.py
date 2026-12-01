"""LLM response cache for extraction cost reduction.

Caches LLM responses by prompt hash to avoid re-calling the API
for evidence that has already been processed. Uses file-based storage
with directory sharding and capacity management.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from loguru import logger

from openeternal.utils.json import json_dumps


class LLMResponseCache:
    """File-based LLM response cache keyed by prompt SHA256.

    Features:
    - Model version included in cache key (auto-invalidates on model change)
    - Directory sharding by hash prefix (256 subdirs, NTFS-friendly)
    - Capacity cap with mtime-based FIFO eviction
    - Atomic writes via temp file + os.replace
    """

    def __init__(
        self,
        cache_dir: str | Path,
        *,
        model: str = "",
        max_files: int = 50_000,
    ) -> None:
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._model = model
        self._max_files = max_files
        self._hits = 0
        self._misses = 0
        self._file_count_at: float = 0
        self._file_count_cached: int = -1

    def _key(self, prompt: str) -> str:
        payload = f"model:{self._model}\n{prompt}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _path(self, key: str) -> Path:
        """Sharded path: cache_dir / {key[:2]} / {key[2:]}.json"""
        return self._dir / key[:2] / f"{key[2:]}.json"

    def get(self, prompt: str) -> str | None:
        """Return cached response content, or None on miss."""
        path = self._path(self._key(prompt))
        if not path.exists():
            self._misses += 1
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._hits += 1
            return str(data["content"])
        except (json.JSONDecodeError, KeyError, OSError):
            self._misses += 1
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
            return None

    def put(self, prompt: str, content: str) -> None:
        """Store a response in the cache using atomic write."""
        path = self._path(self._key(prompt))
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json_dumps({"content": content})
        try:
            fd, tmp = tempfile.mkstemp(
                dir=path.parent,
                suffix=".tmp",
                prefix=".cache_",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(payload)
                os.replace(tmp, path)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
                raise
        except OSError as exc:
            logger.warning("Failed to write LLM cache: {}", exc)
            return
        self._invalidate_count()
        self._maybe_evict()

    def _invalidate_count(self) -> None:
        self._file_count_cached = -1

    def _count_files(self) -> int:
        now = time.monotonic()
        if self._file_count_cached >= 0 and now - self._file_count_at < 60:
            return self._file_count_cached
        count = sum(1 for _ in self._dir.rglob("*.json"))
        self._file_count_cached = count
        self._file_count_at = now
        return count

    def _maybe_evict(self) -> None:
        if self._max_files <= 0:
            return
        count = self._count_files()
        if count <= self._max_files:
            return
        # Evict oldest 10% by mtime
        evict_count = max(1, count // 10)
        try:
            files = list(self._dir.rglob("*.json"))
            files.sort(key=lambda p: p.stat().st_mtime)
            for f in files[:evict_count]:
                with contextlib.suppress(OSError):
                    f.unlink(missing_ok=True)
            logger.info(
                "LLM cache eviction: removed {} files (was {})",
                evict_count,
                count,
            )
        except OSError as exc:
            logger.warning("LLM cache eviction failed: {}", exc)
        self._invalidate_count()

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    @property
    def total(self) -> int:
        return self._hits + self._misses

    def stats_str(self) -> str:
        total = self.total
        if total == 0:
            return "cache: no requests"
        rate = self._hits / total * 100
        return f"cache: {self._hits}/{total} hits ({rate:.0f}%)"
