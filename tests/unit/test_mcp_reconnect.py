"""Unit tests for MCP call_tool_with_retry and CLI --retry flag.

Covers:
- Retry succeeds on CONNECTION_REFUSED after reconnect
- Retry succeeds on TIMEOUT after reconnect
- Non-retryable error returns immediately without retry
- max_retries exhausted returns last error
- call_tool (without retry) still works normally
- CLI --retry flag
"""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from typer.testing import CliRunner

from openeternal.infrastructure.mcp.client import MCPServerConfig

mcp = pytest.importorskip("mcp", reason="mcp SDK not installed")

from openeternal.infrastructure.mcp.client_sdk import (  # noqa: E402
    MCPClientSDK,
    MCPErrorType,
)

runner = CliRunner()


def _make_config() -> MCPServerConfig:
    return MCPServerConfig(
        name="test-server",
        command="echo",
        args=["hello"],
    )


def _error_result(error_type: MCPErrorType) -> dict:
    """Helper to build an error result dict matching call_tool's format."""
    return {
        "content": [],
        "isError": True,
        "error_type": error_type.value,
        "error_message": f"simulated {error_type.value}",
    }


def _success_result() -> dict:
    return {
        "content": [{"type": "text", "text": "ok"}],
        "isError": False,
    }


# ---------------------------------------------------------------------------
# call_tool_with_retry
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCallToolWithRetry:
    async def test_retry_succeeds_on_connection_refused(self) -> None:
        """CONNECTION_REFUSED triggers reconnect, second call succeeds."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_results = [_error_result(MCPErrorType.CONNECTION_REFUSED), _success_result()]
        call_tool_mock = AsyncMock(side_effect=call_results)
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
            patch.object(client, "connect", new_callable=AsyncMock, return_value=True) as mock_conn,
            patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
        ):
            result = await client.call_tool_with_retry("my_tool", {"x": 1})

        assert result["isError"] is False
        assert result["content"] == [{"type": "text", "text": "ok"}]
        assert call_tool_mock.call_count == 2
        mock_disc.assert_awaited_once()
        mock_conn.assert_awaited_once()
        mock_sleep.assert_awaited_once_with(1)

    async def test_retry_succeeds_on_timeout(self) -> None:
        """TIMEOUT triggers reconnect, second call succeeds."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_results = [_error_result(MCPErrorType.TIMEOUT), _success_result()]
        call_tool_mock = AsyncMock(side_effect=call_results)
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock),
            patch.object(client, "connect", new_callable=AsyncMock, return_value=True),
            patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
        ):
            result = await client.call_tool_with_retry("my_tool")

        assert result["isError"] is False
        assert call_tool_mock.call_count == 2
        mock_sleep.assert_awaited_once_with(1)

    async def test_non_retryable_returns_immediately(self) -> None:
        """TOOL_ERROR is not retryable; returns without reconnect."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_tool_mock = AsyncMock(return_value=_error_result(MCPErrorType.TOOL_ERROR))
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
            patch.object(client, "connect", new_callable=AsyncMock) as mock_conn,
        ):
            result = await client.call_tool_with_retry("my_tool")

        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.TOOL_ERROR.value
        assert call_tool_mock.call_count == 1
        mock_disc.assert_not_awaited()
        mock_conn.assert_not_awaited()

    async def test_max_retries_exhausted(self) -> None:
        """All retries fail -> returns last error."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        # Always CONNECTION_REFUSED
        call_tool_mock = AsyncMock(
            return_value=_error_result(MCPErrorType.CONNECTION_REFUSED)
        )
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
            patch.object(client, "connect", new_callable=AsyncMock, return_value=True),
            patch("asyncio.sleep", new_callable=AsyncMock),
        ):
            result = await client.call_tool_with_retry("my_tool", max_retries=2)

        assert result["isError"] is True
        # 3 calls: 1 initial + 2 retries
        assert call_tool_mock.call_count == 3
        # 2 disconnects (one per retry)
        assert mock_disc.await_count == 2

    async def test_success_no_retry(self) -> None:
        """First call succeeds -> no retry."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_tool_mock = AsyncMock(return_value=_success_result())
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
            patch.object(client, "connect", new_callable=AsyncMock) as mock_conn,
        ):
            result = await client.call_tool_with_retry("my_tool")

        assert result["isError"] is False
        assert call_tool_mock.call_count == 1
        mock_disc.assert_not_awaited()
        mock_conn.assert_not_awaited()

    async def test_exponential_backoff_delay(self) -> None:
        """First retry waits 1s, second retry waits 2s."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        # Always CONNECTION_REFUSED
        call_tool_mock = AsyncMock(
            return_value=_error_result(MCPErrorType.CONNECTION_REFUSED)
        )
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        sleep_calls: list[float] = []
        _original_sleep = asyncio.sleep

        async def capture_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock),
            patch.object(client, "connect", new_callable=AsyncMock, return_value=True),
            patch("asyncio.sleep", side_effect=capture_sleep),
        ):
            await client.call_tool_with_retry("my_tool", max_retries=2)

        assert sleep_calls == [1, 2]

    async def test_not_connected_returns_error(self) -> None:
        """If not connected, call_tool returns NOT_CONNECTED; no retry."""
        client = MCPClientSDK(_make_config())
        # _connected defaults to False

        result = await client.call_tool_with_retry("my_tool")
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.NOT_CONNECTED.value

    async def test_unknown_error_type_no_retry(self) -> None:
        """UNKNOWN error type is not retryable."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_tool_mock = AsyncMock(return_value=_error_result(MCPErrorType.UNKNOWN))
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
        ):
            result = await client.call_tool_with_retry("my_tool")

        assert result["isError"] is True
        assert call_tool_mock.call_count == 1
        mock_disc.assert_not_awaited()

    async def test_custom_max_retries(self) -> None:
        """max_retries=0 means no retries at all."""
        client = MCPClientSDK(_make_config())
        client._connected = True
        client._session = AsyncMock()

        call_tool_mock = AsyncMock(
            return_value=_error_result(MCPErrorType.TIMEOUT)
        )
        client.call_tool = call_tool_mock  # type: ignore[method-assign]

        with (
            patch.object(client, "disconnect", new_callable=AsyncMock) as mock_disc,
        ):
            result = await client.call_tool_with_retry("my_tool", max_retries=0)

        assert result["isError"] is True
        assert call_tool_mock.call_count == 1
        mock_disc.assert_not_awaited()


# ---------------------------------------------------------------------------
# CLI --retry flag
# ---------------------------------------------------------------------------


def _inject_mock_client_sdk() -> MagicMock:
    mock_module = ModuleType("openeternal.infrastructure.mcp.client_sdk")
    mock_sdk_cls = MagicMock()
    mock_module.MCPClientSDK = mock_sdk_cls  # type: ignore[attr-defined]
    sys.modules["openeternal.infrastructure.mcp.client_sdk"] = mock_module
    return mock_sdk_cls


def _remove_mock_client_sdk() -> None:
    sys.modules.pop("openeternal.infrastructure.mcp.client_sdk", None)


def test_call_tool_help_has_retry() -> None:
    from openeternal.cli.commands.mcp import mcp_app

    result = runner.invoke(mcp_app, ["call-tool", "--help"])
    assert result.exit_code == 0
    assert "--retry" in result.output


def test_call_tool_with_retry_flag(tmp_path: object) -> None:
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(tool: str, args: dict) -> dict:
            return {"content": [{"type": "text", "text": "retried-ok"}], "isError": False}

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.call_tool = mock_call_tool
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["call-tool", "--server", "srv", "--tool", "my_tool", "--retry", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "retried-ok" in result.output
    finally:
        _remove_mock_client_sdk()


def test_call_tool_without_retry_flag(tmp_path: object) -> None:
    """Without --retry, call_tool (not call_tool_with_retry) is used."""
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(tool: str, args: dict) -> dict:
            return {"content": [{"type": "text", "text": "direct-ok"}], "isError": False}

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.call_tool = mock_call_tool
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["call-tool", "--server", "srv", "--tool", "my_tool", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "direct-ok" in result.output
    finally:
        _remove_mock_client_sdk()
