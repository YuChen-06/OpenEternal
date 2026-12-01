"""Generic MCP Ingest Adapter

Reads IngestAdapterConfig, connects to MCP server, calls configured tools,
and converts results to Evidence objects.

Reference pattern: adapters/obsidian/mcp_adapter.py
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

from loguru import logger

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence
from openeternal.utils.time import utc_now_iso

if TYPE_CHECKING:
    from openeternal.infrastructure.mcp.client import (
        IngestAdapterConfig,
        MCPClientManager,
    )


class GenericMCPIngestAdapter:
    """Generic MCP Ingest Adapter

    Reads IngestAdapterConfig, calls configured tools on the MCP server,
    and converts text results to Evidence objects for the evidence store.
    """

    def __init__(
        self,
        config: IngestAdapterConfig,
        mcp_manager: MCPClientManager,
    ) -> None:
        self._config = config
        self._manager = mcp_manager
        self._server_name = config.mcp_server
        self._tools = config.tools
        self._batch_size = config.batch_size

    async def ingest(self) -> list[Evidence]:
        """Call each configured tool and convert results to Evidence.

        Returns:
            List of Evidence objects. Individual tool failures are logged
            and skipped without aborting the overall ingestion.
        """
        client = self._manager.get_client(self._server_name)
        if client is None or not client.is_connected:
            raise RuntimeError(f"MCP server '{self._server_name}' is not connected")

        evidence_list: list[Evidence] = []
        for tool_name in self._tools:
            try:
                result = await self._manager.call_tool(self._server_name, tool_name, {})
            except Exception:
                logger.warning(
                    "mcp adapter tool call failed: {} on {}",
                    tool_name,
                    self._server_name,
                    exc_info=True,
                )
                continue

            if result.get("isError"):
                logger.warning(
                    "mcp adapter tool returned error: {} → {}",
                    tool_name,
                    result.get("error_message", "unknown"),
                )
                continue

            content_items = result.get("content", [])
            for idx, item in enumerate(content_items):
                if not isinstance(item, dict) or item.get("type") != "text":
                    continue
                evidence = self._convert_to_evidence(tool_name, idx, result)
                if evidence is not None:
                    evidence_list.append(evidence)

        return evidence_list

    def _convert_to_evidence(
        self,
        tool_name: str,
        result_index: int,
        tool_result: dict[str, Any],
    ) -> Evidence | None:
        """Convert a single MCP tool result to Evidence."""
        text = self._extract_text_content(tool_result)
        if not text:
            return None

        source = self._make_source_key(tool_name, result_index, text)
        return new_evidence(
            content=text,
            source=source,
            captured_at=utc_now_iso(),
            ingested_at=None,
            type=f"mcp-{self._config.name}",
            metadata_json={
                "adapter": self._config.name,
                "mcp_server": self._server_name,
                "tool": tool_name,
                "result_index": result_index,
            },
        )

    def _extract_text_content(self, tool_result: dict[str, Any]) -> str:
        """Extract text from MCP content array (content[].text)."""
        content_items = tool_result.get("content", [])
        parts: list[str] = []
        for item in content_items:
            if isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text", "")
                if text:
                    parts.append(text)
        return "\n".join(parts)

    def _make_source_key(
        self,
        tool_name: str,
        result_index: int,
        content_text: str,
    ) -> str:
        """Generate deterministic, unique source string for dedup.

        Format: mcp:{adapter_name}:{tool_name}:{sha256(content)[:12]}
        """
        content_hash = hashlib.sha256(content_text.encode("utf-8")).hexdigest()[:12]
        return f"mcp:{self._config.name}:{tool_name}:{content_hash}"
