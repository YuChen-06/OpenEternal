"""Shared Protocol definitions for LLM gateway and cache.

Consolidates duplicate Protocol classes from extractor.py, summarizer.py,
and relation_inference.py into a single canonical location.
"""

from __future__ import annotations

from typing import Any, Protocol


class LLMResponseLike(Protocol):
    """Minimal response shape returned by LLM gateways."""

    @property
    def content(self) -> str: ...


class LLMGatewayLike(Protocol):
    """Minimal gateway interface for text generation."""

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> LLMResponseLike: ...


class LLMResponseCacheLike(Protocol):
    """Minimal cache interface for LLM responses."""

    def get(self, key: str) -> str | None: ...
    def put(self, key: str, value: str) -> None: ...
