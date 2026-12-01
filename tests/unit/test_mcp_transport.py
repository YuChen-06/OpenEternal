"""Tests for MCP transport type support (SSE, Streamable HTTP)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from openeternal.infrastructure.mcp.client import (
    MCPConfigLoader,
    MCPServerConfig,
    TransportType,
    validate_server_config,
)


class TestTransportType:
    def test_values(self) -> None:
        assert TransportType.STDIO.value == "stdio"
        assert TransportType.SSE.value == "sse"
        assert TransportType.STREAMABLE_HTTP.value == "streamable_http"

    def test_from_string(self) -> None:
        assert TransportType("stdio") is TransportType.STDIO
        assert TransportType("sse") is TransportType.SSE
        assert TransportType("streamable_http") is TransportType.STREAMABLE_HTTP

    def test_default_transport_is_stdio(self) -> None:
        config = MCPServerConfig(name="test", command="echo")
        assert config.transport is TransportType.STDIO


class TestParseServerConfigs:
    def test_stdio_backward_compat(self) -> None:
        """Existing config format with no transport/url defaults to stdio."""
        raw = {
            "mcpServers": {
                "obsidian": {
                    "command": "npx",
                    "args": ["-y", "obsidian-cli-mcp"],
                    "enabled": True,
                    "description": "test",
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 1
        sc = servers[0]
        assert sc.name == "obsidian"
        assert sc.transport is TransportType.STDIO
        assert sc.command == "npx"
        assert sc.url == ""

    def test_sse_config(self) -> None:
        raw = {
            "mcpServers": {
                "remote": {
                    "transport": "sse",
                    "url": "https://example.com/mcp/sse",
                    "env": {"Authorization": "Bearer token"},
                    "enabled": True,
                    "description": "SSE server",
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 1
        sc = servers[0]
        assert sc.transport is TransportType.SSE
        assert sc.url == "https://example.com/mcp/sse"
        assert sc.env == {"Authorization": "Bearer token"}

    def test_streamable_http_config(self) -> None:
        raw = {
            "mcpServers": {
                "modern": {
                    "transport": "streamable_http",
                    "url": "https://example.com/mcp",
                    "enabled": True,
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 1
        sc = servers[0]
        assert sc.transport is TransportType.STREAMABLE_HTTP
        assert sc.url == "https://example.com/mcp"

    def test_unknown_transport_defaults_stdio(self) -> None:
        raw = {
            "mcpServers": {
                "bad": {
                    "transport": "unknown_transport",
                    "command": "echo",
                    "args": [],
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 1
        assert servers[0].transport is TransportType.STDIO

    def test_http_config_without_url_skipped(self) -> None:
        """HTTP transport with empty URL should be skipped by validation."""
        raw = {
            "mcpServers": {
                "no-url": {
                    "transport": "sse",
                    "enabled": True,
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 0

    def test_stdio_config_without_command_skipped(self) -> None:
        """stdio transport with empty command should be skipped by validation."""
        raw = {
            "mcpServers": {
                "no-cmd": {
                    "transport": "stdio",
                    "enabled": True,
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 0

    def test_disabled_server_parsed_but_skipped_by_manager(self) -> None:
        """Disabled servers are parsed but marked as not enabled."""
        raw = {
            "mcpServers": {
                "off": {
                    "transport": "sse",
                    "url": "https://example.com/mcp",
                    "enabled": False,
                }
            }
        }
        servers = MCPConfigLoader.parse_server_configs(raw)
        assert len(servers) == 1
        assert servers[0].enabled is False


class TestValidateServerConfig:
    def test_stdio_requires_command(self) -> None:
        sc = MCPServerConfig(name="test", transport=TransportType.STDIO, command="")
        err = validate_server_config(sc)
        assert err is not None
        assert "command" in err

    def test_stdio_valid(self) -> None:
        sc = MCPServerConfig(name="test", transport=TransportType.STDIO, command="echo")
        assert validate_server_config(sc) is None

    def test_sse_requires_url(self) -> None:
        sc = MCPServerConfig(name="test", transport=TransportType.SSE, url="")
        err = validate_server_config(sc)
        assert err is not None
        assert "url" in err

    def test_sse_valid(self) -> None:
        sc = MCPServerConfig(
            name="test", transport=TransportType.SSE, url="https://example.com/sse"
        )
        assert validate_server_config(sc) is None

    def test_streamable_http_requires_url(self) -> None:
        sc = MCPServerConfig(name="test", transport=TransportType.STREAMABLE_HTTP, url="")
        err = validate_server_config(sc)
        assert err is not None
        assert "url" in err

    def test_streamable_http_valid(self) -> None:
        sc = MCPServerConfig(
            name="test",
            transport=TransportType.STREAMABLE_HTTP,
            url="https://example.com/mcp",
        )
        assert validate_server_config(sc) is None


class TestMCPServerConfigDefaults:
    def test_http_config_omits_command_and_args(self) -> None:
        """HTTP configs should work without command/args."""
        sc = MCPServerConfig(
            name="remote",
            transport=TransportType.SSE,
            url="https://example.com/sse",
        )
        assert sc.command == ""
        assert sc.args == []
        assert sc.url == "https://example.com/sse"
        assert validate_server_config(sc) is None


# ---------------------------------------------------------------------------
# Mock-based transport routing tests (no mcp SDK required)
# ---------------------------------------------------------------------------
# client_sdk.py imports `from mcp import ClientSession` at module level.
# We mock the mcp module in sys.modules so MCPClientSDK can be imported
# even when mcp is not installed. The mock is scoped to this class via
# setup/teardown to avoid polluting other test files.

import sys
from unittest.mock import AsyncMock

_MOCK_MCP_MODULES = [
    "mcp",
    "mcp.client",
    "mcp.client.stdio",
    "mcp.client.sse",
    "mcp.client.streamable_http",
]


def _install_mock_mcp() -> tuple[MagicMock, MagicMock, MagicMock, MagicMock, MagicMock]:
    """Install mock mcp modules into sys.modules. Returns (mcp, client, stdio, sse, http)."""
    mock_mcp = MagicMock()
    mock_mcp.ClientSession = MagicMock()
    mock_mcp.StdioServerParameters = MagicMock()
    mock_client = MagicMock()
    mock_stdio = MagicMock()
    mock_sse = MagicMock()
    mock_http = MagicMock()
    mock_mcp.client = mock_client
    mock_client.stdio = mock_stdio
    mock_client.sse = mock_sse
    mock_client.streamable_http = mock_http

    for mod_name, mod_obj in [
        ("mcp", mock_mcp),
        ("mcp.client", mock_client),
        ("mcp.client.stdio", mock_stdio),
        ("mcp.client.sse", mock_sse),
        ("mcp.client.streamable_http", mock_http),
    ]:
        sys.modules[mod_name] = mod_obj

    return mock_mcp, mock_client, mock_stdio, mock_sse, mock_http


# Deferred mock installation: only install at test-time (not during collection)
# to avoid polluting sys.modules for other test files (e.g. test_mcp_cli.py).
_original_modules: dict[str, object] = {}
_mock_mcp = _mock_client = _mock_stdio = _mock_sse = _mock_http = None
MCPClientSDK = None  # type: ignore[assignment]
MCPErrorType = None  # type: ignore[assignment]


@pytest.fixture(scope="module", autouse=True)
def _setup_mock_mcp():
    """Install mock mcp, import MCPClientSDK, and clean up after."""
    global _mock_mcp, _mock_client, _mock_stdio, _mock_sse, _mock_http
    global MCPClientSDK, MCPErrorType

    for _m in _MOCK_MCP_MODULES:
        _original_modules[_m] = sys.modules.get(_m)

    _mock_mcp, _mock_client, _mock_stdio, _mock_sse, _mock_http = _install_mock_mcp()

    # Force re-import so client_sdk.py picks up the mocked mcp modules
    sys.modules.pop("openeternal.infrastructure.mcp.client_sdk", None)

    from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK as _SDK  # noqa: E402, N814
    from openeternal.infrastructure.mcp.client_sdk import MCPErrorType as _ET  # noqa: E402, N814
    MCPClientSDK = _SDK
    MCPErrorType = _ET

    yield

    for mod_name in _MOCK_MCP_MODULES:
        if _original_modules[mod_name] is None:
            sys.modules.pop(mod_name, None)
        else:
            sys.modules[mod_name] = _original_modules[mod_name]
    sys.modules.pop("openeternal.infrastructure.mcp.client_sdk", None)


@pytest.fixture(autouse=True)
def _reset_mock_mcp():
    """Reset mock call counts between tests."""
    if _mock_mcp is not None:
        _mock_mcp.reset_mock()
        _mock_client.reset_mock()
        _mock_stdio.reset_mock()
        _mock_sse.reset_mock()
        _mock_http.reset_mock()
    yield


@pytest.mark.asyncio
class TestTransportRouting:
    """Test that _open_transport dispatches to the correct transport client."""

    async def test_stdio_dispatches_to_stdio_client(self) -> None:
        config = MCPServerConfig(
            name="stdio-server",
            command="echo",
            args=["hello"],
            transport=TransportType.STDIO,
        )
        client = MCPClientSDK(config, connect_timeout=1.0)

        mock_read = AsyncMock()
        mock_write = AsyncMock()
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(mock_read, mock_write))
        _mock_stdio.stdio_client.return_value = mock_ctx

        # Mock ClientSession to avoid real protocol
        mock_session_instance = AsyncMock()
        _mock_mcp.ClientSession.return_value = mock_session_instance

        result = await client.connect()
        assert result is True
        assert client.is_connected is True
        assert client._transport_ctx is mock_ctx

        await client.disconnect()
        assert client._transport_ctx is None

    async def test_sse_dispatches_to_sse_client(self) -> None:
        config = MCPServerConfig(
            name="sse-server",
            transport=TransportType.SSE,
            url="https://example.com/mcp/sse",
            env={"Authorization": "Bearer token"},
        )
        client = MCPClientSDK(config, connect_timeout=1.0)

        mock_read = AsyncMock()
        mock_write = AsyncMock()
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(mock_read, mock_write))
        _mock_sse.sse_client.return_value = mock_ctx

        mock_session_instance = AsyncMock()
        _mock_mcp.ClientSession.return_value = mock_session_instance

        result = await client.connect()
        assert result is True
        assert client.is_connected is True
        # Verify sse_client was called with url and headers
        _mock_sse.sse_client.assert_called_once_with(
            url="https://example.com/mcp/sse",
            headers={"Authorization": "Bearer token"},
        )

        await client.disconnect()

    async def test_streamable_http_dispatches_to_sdk_client(self) -> None:
        config = MCPServerConfig(
            name="http-server",
            transport=TransportType.STREAMABLE_HTTP,
            url="https://example.com/mcp",
        )
        client = MCPClientSDK(config, connect_timeout=1.0)

        mock_read = AsyncMock()
        mock_write = AsyncMock()
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(mock_read, mock_write))
        _mock_http.streamablehttp_client.return_value = mock_ctx

        mock_session_instance = AsyncMock()
        _mock_mcp.ClientSession.return_value = mock_session_instance

        result = await client.connect()
        assert result is True
        assert client.is_connected is True
        _mock_http.streamablehttp_client.assert_called_once_with(
            url="https://example.com/mcp",
        )

        await client.disconnect()

    async def test_connect_failure_returns_false(self) -> None:
        config = MCPServerConfig(
            name="fail-server",
            transport=TransportType.SSE,
            url="https://example.com/mcp/sse",
        )
        client = MCPClientSDK(config, connect_timeout=0.1)

        _mock_sse.sse_client.side_effect = ConnectionRefusedError("refused")

        result = await client.connect()
        assert result is False
        assert client.is_connected is False

        _mock_sse.sse_client.side_effect = None

    async def test_connect_timeout_returns_false(self) -> None:
        import asyncio

        config = MCPServerConfig(
            name="timeout-server",
            transport=TransportType.SSE,
            url="https://example.com/mcp/sse",
        )
        client = MCPClientSDK(config, connect_timeout=0.01)

        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(side_effect=asyncio.TimeoutError("timed out"))
        _mock_sse.sse_client.return_value = mock_ctx

        result = await client.connect()
        assert result is False

    async def test_unsupported_transport_returns_false(self) -> None:
        config = MCPServerConfig(
            name="bad-server",
            command="echo",
            transport=TransportType.STDIO,
        )
        config.transport = "invalid"  # type: ignore[assignment]
        client = MCPClientSDK(config, connect_timeout=0.1)

        result = await client.connect()
        assert result is False

    async def test_disconnect_cleans_up_transport_ctx(self) -> None:
        config = MCPServerConfig(
            name="test-server",
            command="echo",
            transport=TransportType.STDIO,
        )
        client = MCPClientSDK(config)
        client._connected = True
        client._session = AsyncMock()
        client._transport_ctx = AsyncMock()

        await client.disconnect()
        assert client._session is None
        assert client._transport_ctx is None

    async def test_disconnect_handles_transport_ctx_error(self) -> None:
        config = MCPServerConfig(
            name="test-server",
            command="echo",
            transport=TransportType.STDIO,
        )
        client = MCPClientSDK(config)
        client._connected = True
        client._session = AsyncMock()
        client._transport_ctx = AsyncMock()
        client._transport_ctx.__aexit__ = AsyncMock(side_effect=RuntimeError("close failed"))

        # Should not raise
        await client.disconnect()
        assert client._transport_ctx is None
