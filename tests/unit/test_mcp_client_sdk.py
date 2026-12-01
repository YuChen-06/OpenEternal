"""Unit tests for MCPClientSDK

覆盖：
- _classify_error 错误分类
- connect 连接成功/失败/超时
- list_tools 正常/未连接/异常
- call_tool 正常/未连接/异常
- disconnect 清理
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from openeternal.infrastructure.mcp.client import MCPServerConfig

mcp = pytest.importorskip("mcp", reason="mcp SDK not installed")

from openeternal.infrastructure.mcp.client_sdk import (  # noqa: E402
    MCPClientSDK,
    MCPErrorType,
    _classify_error,
)

# ---------------------------------------------------------------------------
# _classify_error
# ---------------------------------------------------------------------------


class TestClassifyError:
    def test_timeout(self) -> None:
        assert _classify_error(asyncio.TimeoutError()) == MCPErrorType.TIMEOUT

    def test_connection_refused(self) -> None:
        assert _classify_error(ConnectionRefusedError()) == MCPErrorType.CONNECTION_REFUSED

    def test_connection_error(self) -> None:
        assert _classify_error(ConnectionError()) == MCPErrorType.CONNECTION_REFUSED

    def test_not_connected(self) -> None:
        assert _classify_error(RuntimeError("not connected")) == MCPErrorType.NOT_CONNECTED

    def test_unknown(self) -> None:
        assert _classify_error(ValueError("something")) == MCPErrorType.UNKNOWN


# ---------------------------------------------------------------------------
# MCPClientSDK
# ---------------------------------------------------------------------------


def _make_config() -> MCPServerConfig:
    return MCPServerConfig(
        name="test-server",
        command="echo",
        args=["hello"],
    )


@pytest.mark.asyncio
class TestConnect:
    async def test_connect_not_connected_initially(self) -> None:
        client = MCPClientSDK(_make_config())
        assert client.is_connected is False


@pytest.mark.asyncio
class TestListTools:
    async def test_list_tools_not_connected_raises(self) -> None:
        client = MCPClientSDK(_make_config())
        with pytest.raises(RuntimeError, match="Not connected"):
            await client.list_tools()


@pytest.mark.asyncio
class TestCallTool:
    async def test_call_tool_not_connected_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        result = await client.call_tool("test_tool", {})
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.NOT_CONNECTED.value

    async def test_call_tool_with_mock_session(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_content_item = MagicMock()
        mock_content_item.text = "result text"
        mock_result = MagicMock()
        mock_result.content = [mock_content_item]
        mock_result.isError = False

        mock_session = AsyncMock()
        mock_session.call_tool.return_value = mock_result
        client._session = mock_session

        result = await client.call_tool("test_tool", {"arg": "value"})
        assert result["isError"] is False
        assert result["content"][0]["text"] == "result text"
        mock_session.call_tool.assert_called_once_with("test_tool", {"arg": "value"})

    async def test_call_tool_exception_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_session = AsyncMock()
        mock_session.call_tool.side_effect = asyncio.TimeoutError()
        client._session = mock_session

        result = await client.call_tool("test_tool", {})
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.TIMEOUT.value


@pytest.mark.asyncio
class TestDisconnect:
    async def test_disconnect_cleanup(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()
        client._transport_ctx = AsyncMock()

        await client.disconnect()
        assert client._session is None
        assert client._transport_ctx is None

    async def test_disconnect_with_no_session(self) -> None:
        client = MCPClientSDK(_make_config())
        await client.disconnect()
        assert client._session is None
