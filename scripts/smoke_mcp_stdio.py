from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def _run() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "openeternal", "mcp", "serve"],
        env=dict(os.environ),
    )
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        names = sorted(tool.name for tool in tools.tools)
        if len(names) != 11:
            raise RuntimeError(f"expected 11 MCP tools, got {len(names)}: {names}")
        result = await session.call_tool("eternal_claim_list", {"limit": 1})
        if result.is_error:
            raise RuntimeError(f"read-only MCP call failed: {result.content}")
        print(json.dumps({"tool_count": len(names), "read_call": "ok"}))


if __name__ == "__main__":
    asyncio.run(_run())
