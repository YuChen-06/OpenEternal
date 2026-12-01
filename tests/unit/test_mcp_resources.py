"""Unit tests for MCP Resources and Prompts SDK methods and CLI commands.

Covers:
- list_resources normal/not-connected/error
- read_resource normal/not-connected/error
- list_prompts normal/not-connected/error
- get_prompt normal/not-connected/error
- CLI list-resources and list-prompts commands
"""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock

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


# ---------------------------------------------------------------------------
# list_resources
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListResources:
    async def test_not_connected_raises(self) -> None:
        client = MCPClientSDK(_make_config())
        with pytest.raises(RuntimeError, match="Not connected"):
            await client.list_resources()

    async def test_returns_list(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_resource = MagicMock()
        mock_resource.uri = "file:///data"
        mock_resource.name = "data"
        mock_resource.description = "The data file"
        mock_resource.mimeType = "text/plain"

        mock_result = MagicMock()
        mock_result.resources = [mock_resource]

        mock_session = AsyncMock()
        mock_session.list_resources.return_value = mock_result
        client._session = mock_session

        result = await client.list_resources()
        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["uri"] == "file:///data"
        assert result[0]["name"] == "data"
        assert result[0]["description"] == "The data file"
        assert result[0]["mimeType"] == "text/plain"

    async def test_exception_returns_empty(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_session = AsyncMock()
        mock_session.list_resources.side_effect = asyncio.TimeoutError()
        client._session = mock_session

        result = await client.list_resources()
        assert result == []


# ---------------------------------------------------------------------------
# read_resource
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestReadResource:
    async def test_not_connected_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        result = await client.read_resource("file:///data")
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.NOT_CONNECTED.value

    async def test_returns_contents(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_content = MagicMock()
        mock_content.text = "hello world"
        mock_content.mimeType = "text/plain"
        mock_content.uri = "file:///data"
        # Ensure no blob attribute for text content
        del mock_content.blob

        mock_result = MagicMock()
        mock_result.contents = [mock_content]

        mock_session = AsyncMock()
        mock_session.read_resource.return_value = mock_result
        client._session = mock_session

        result = await client.read_resource("file:///data")
        assert result["isError"] is False
        assert len(result["contents"]) == 1
        assert result["contents"][0]["text"] == "hello world"
        assert result["contents"][0]["mimeType"] == "text/plain"
        from pydantic import AnyUrl
        mock_session.read_resource.assert_called_once_with(AnyUrl("file:///data"))

    async def test_exception_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_session = AsyncMock()
        mock_session.read_resource.side_effect = asyncio.TimeoutError()
        client._session = mock_session

        result = await client.read_resource("file:///data")
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.TIMEOUT.value


# ---------------------------------------------------------------------------
# list_prompts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListPrompts:
    async def test_not_connected_raises(self) -> None:
        client = MCPClientSDK(_make_config())
        with pytest.raises(RuntimeError, match="Not connected"):
            await client.list_prompts()

    async def test_returns_list(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_arg = MagicMock()
        mock_arg.name = "topic"
        mock_arg.description = "The topic"
        mock_arg.required = True

        mock_prompt = MagicMock()
        mock_prompt.name = "summarize"
        mock_prompt.description = "Summarize text"
        mock_prompt.arguments = [mock_arg]

        mock_result = MagicMock()
        mock_result.prompts = [mock_prompt]

        mock_session = AsyncMock()
        mock_session.list_prompts.return_value = mock_result
        client._session = mock_session

        result = await client.list_prompts()
        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["name"] == "summarize"
        assert result[0]["description"] == "Summarize text"
        assert len(result[0]["arguments"]) == 1
        assert result[0]["arguments"][0]["name"] == "topic"
        assert result[0]["arguments"][0]["required"] is True

    async def test_exception_returns_empty(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_session = AsyncMock()
        mock_session.list_prompts.side_effect = asyncio.TimeoutError()
        client._session = mock_session

        result = await client.list_prompts()
        assert result == []


# ---------------------------------------------------------------------------
# get_prompt
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetPrompt:
    async def test_not_connected_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        result = await client.get_prompt("summarize")
        assert result["isError"] is True
        assert result["error_type"] == MCPErrorType.NOT_CONNECTED.value

    async def test_returns_messages(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_content = MagicMock()
        mock_content.text = "Here is the summary"

        mock_msg = MagicMock()
        mock_msg.role = "assistant"
        mock_msg.content = mock_content

        mock_result = MagicMock()
        mock_result.description = "Summarized result"
        mock_result.messages = [mock_msg]

        mock_session = AsyncMock()
        mock_session.get_prompt.return_value = mock_result
        client._session = mock_session

        result = await client.get_prompt("summarize", {"topic": "AI"})
        assert result["isError"] is False
        assert result["description"] == "Summarized result"
        assert len(result["messages"]) == 1
        assert result["messages"][0]["role"] == "assistant"
        assert result["messages"][0]["text"] == "Here is the summary"
        mock_session.get_prompt.assert_called_once_with("summarize", {"topic": "AI"})

    async def test_exception_returns_error(self) -> None:
        client = MCPClientSDK(_make_config())
        client._connected = True

        mock_session = AsyncMock()
        mock_session.get_prompt.side_effect = RuntimeError("prompt not found")
        client._session = mock_session

        result = await client.get_prompt("nonexistent")
        assert result["isError"] is True
        assert "prompt not found" in result["error_message"]


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------


def _inject_mock_client_sdk() -> MagicMock:
    mock_module = ModuleType("openeternal.infrastructure.mcp.client_sdk")
    mock_sdk_cls = MagicMock()
    mock_module.MCPClientSDK = mock_sdk_cls  # type: ignore[attr-defined]
    sys.modules["openeternal.infrastructure.mcp.client_sdk"] = mock_module
    return mock_sdk_cls


def _remove_mock_client_sdk() -> None:
    sys.modules.pop("openeternal.infrastructure.mcp.client_sdk", None)


# ---------------------------------------------------------------------------
# CLI list-resources
# ---------------------------------------------------------------------------


def test_list_resources_help() -> None:
    from openeternal.cli.commands.mcp import mcp_app

    result = runner.invoke(mcp_app, ["list-resources", "--help"])
    assert result.exit_code == 0
    assert "--config" in result.output
    assert "--server" in result.output
    assert "--json" in result.output


def test_list_resources_success(tmp_path: object) -> None:
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_list_resources() -> list:
            return [
                {"uri": "file:///data", "name": "data", "description": "The data", "mimeType": "text/plain"},
            ]

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.list_resources = mock_list_resources
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["list-resources", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "file:///data" in result.output
    finally:
        _remove_mock_client_sdk()


def test_list_resources_json_output(tmp_path: object) -> None:
    import json
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_list_resources() -> list:
            return [{"uri": "res://test", "name": "test", "description": None, "mimeType": None}]

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.list_resources = mock_list_resources
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["list-resources", "--json", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data[0]["server"] == "srv"
        assert data[0]["resources"][0]["uri"] == "res://test"
    finally:
        _remove_mock_client_sdk()


def test_list_resources_no_servers_fails(tmp_path: object) -> None:
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {}}')

    result = runner.invoke(
        mcp_app,
        ["list-resources", "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "No MCP servers" in result.output


# ---------------------------------------------------------------------------
# CLI list-prompts
# ---------------------------------------------------------------------------


def test_list_prompts_help() -> None:
    from openeternal.cli.commands.mcp import mcp_app

    result = runner.invoke(mcp_app, ["list-prompts", "--help"])
    assert result.exit_code == 0
    assert "--config" in result.output
    assert "--server" in result.output
    assert "--json" in result.output


def test_list_prompts_success(tmp_path: object) -> None:
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_list_prompts() -> list:
            return [
                {"name": "summarize", "description": "Summarize text", "arguments": []},
            ]

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.list_prompts = mock_list_prompts
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["list-prompts", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "summarize" in result.output
    finally:
        _remove_mock_client_sdk()


def test_list_prompts_json_output(tmp_path: object) -> None:
    import json
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_list_prompts() -> list:
            return [{"name": "greet", "description": None, "arguments": []}]

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.list_prompts = mock_list_prompts
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["list-prompts", "--json", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data[0]["server"] == "srv"
        assert data[0]["prompts"][0]["name"] == "greet"
    finally:
        _remove_mock_client_sdk()


def test_list_prompts_no_servers_fails(tmp_path: object) -> None:
    from pathlib import Path

    from openeternal.cli.commands.mcp import mcp_app

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {}}')

    result = runner.invoke(
        mcp_app,
        ["list-prompts", "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "No MCP servers" in result.output
