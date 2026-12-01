"""Tests for MCP Client timeout and failure classification."""

from __future__ import annotations

import asyncio

import pytest

from openeternal.infrastructure.mcp.client import MCPServerConfig

# MCPErrorType and _classify_error live in client_sdk which requires `mcp`.
# Skip the entire module if `mcp` is not installed.
mcp = pytest.importorskip("mcp")

from openeternal.infrastructure.mcp.client_sdk import (  # noqa: E402
    DEFAULT_CALL_TIMEOUT_S,
    DEFAULT_CONNECT_TIMEOUT_S,
    MCPClientSDK,
    MCPErrorType,
    _classify_error,
)

# --- _classify_error unit tests ---


def test_classify_timeout_error() -> None:
    assert _classify_error(asyncio.TimeoutError()) == MCPErrorType.TIMEOUT


def test_classify_connection_refused() -> None:
    assert _classify_error(ConnectionRefusedError()) == MCPErrorType.CONNECTION_REFUSED


def test_classify_connection_error() -> None:
    assert _classify_error(ConnectionError("reset")) == MCPErrorType.CONNECTION_REFUSED


def test_classify_os_error() -> None:
    assert _classify_error(OSError("network unreachable")) == MCPErrorType.CONNECTION_REFUSED


def test_classify_not_connected() -> None:
    assert (
        _classify_error(RuntimeError("Not connected to MCP server")) == MCPErrorType.NOT_CONNECTED
    )


def test_classify_unknown() -> None:
    assert _classify_error(ValueError("something weird")) == MCPErrorType.UNKNOWN


def test_classify_generic_runtime_error() -> None:
    assert _classify_error(RuntimeError("some other error")) == MCPErrorType.UNKNOWN


# --- MCPClientSDK default timeouts ---


def test_default_timeouts() -> None:
    config = MCPServerConfig(name="test", command="echo", args=[])
    client = MCPClientSDK(config)
    assert client._connect_timeout == DEFAULT_CONNECT_TIMEOUT_S
    assert client._call_timeout == DEFAULT_CALL_TIMEOUT_S


def test_custom_timeouts() -> None:
    config = MCPServerConfig(name="test", command="echo", args=[])
    client = MCPClientSDK(config, connect_timeout=5.0, call_timeout=10.0)
    assert client._connect_timeout == 5.0
    assert client._call_timeout == 10.0


# --- call_tool error structure ---


@pytest.mark.asyncio
async def test_call_tool_not_connected_returns_structured_error() -> None:
    config = MCPServerConfig(name="test", command="echo", args=[])
    client = MCPClientSDK(config)
    result = await client.call_tool("some_tool", {})
    assert result["isError"] is True
    assert result["error_type"] == MCPErrorType.NOT_CONNECTED.value
    assert "Not connected" in result["error_message"]


@pytest.mark.asyncio
async def test_call_tool_timeout_returns_structured_error() -> None:
    from unittest.mock import AsyncMock, MagicMock

    config = MCPServerConfig(name="test", command="echo", args=[])
    client = MCPClientSDK(config, call_timeout=0.01)
    client._connected = True

    mock_session = MagicMock()
    mock_session.call_tool = AsyncMock(side_effect=asyncio.TimeoutError())
    client._session = mock_session

    result = await client.call_tool("some_tool", {})
    assert result["isError"] is True
    assert result["error_type"] == MCPErrorType.TIMEOUT.value


@pytest.mark.asyncio
async def test_call_tool_connection_error_returns_structured_error() -> None:
    from unittest.mock import AsyncMock, MagicMock

    config = MCPServerConfig(name="test", command="echo", args=[])
    client = MCPClientSDK(config)
    client._connected = True

    mock_session = MagicMock()
    mock_session.call_tool = AsyncMock(side_effect=ConnectionError("broken pipe"))
    client._session = mock_session

    result = await client.call_tool("some_tool", {})
    assert result["isError"] is True
    assert result["error_type"] == MCPErrorType.CONNECTION_REFUSED.value
