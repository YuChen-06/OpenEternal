"""Trust context for distinguishing CLI vs MCP caller trust levels."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TrustContext:
    """Caller trust context.

    is_remote=True  → untrusted (MCP callers) — strict safety gate
    is_remote=False → trusted (CLI callers) — relaxed safety gate
    """

    is_remote: bool = False

    @classmethod
    def cli(cls) -> TrustContext:
        return cls(is_remote=False)

    @classmethod
    def mcp(cls) -> TrustContext:
        return cls(is_remote=True)
