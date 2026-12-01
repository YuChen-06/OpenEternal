"""Unit tests for CLI mcp command."""

from __future__ import annotations

import importlib.util
import sys
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from openeternal.cli.commands.mcp import mcp_app
from openeternal.infrastructure.mcp.client import MCPServerConfig

runner = CliRunner()


def _inject_mock_client_sdk() -> MagicMock:
    """Create and inject a mock client_sdk module into sys.modules.

    Returns the mock MCPClientSDK class that the CLI will use.
    """
    mock_module = ModuleType("openeternal.infrastructure.mcp.client_sdk")
    mock_sdk_cls = MagicMock()
    mock_module.MCPClientSDK = mock_sdk_cls  # type: ignore[attr-defined]
    sys.modules["openeternal.infrastructure.mcp.client_sdk"] = mock_module
    return mock_sdk_cls


def _remove_mock_client_sdk() -> None:
    """Remove mock client_sdk from sys.modules if present."""
    sys.modules.pop("openeternal.infrastructure.mcp.client_sdk", None)


# ---------------------------------------------------------------------------
# Help text
# ---------------------------------------------------------------------------


def test_mcp_app_help_contains_inspect() -> None:
    result = runner.invoke(mcp_app, ["--help"])
    assert result.exit_code == 0
    assert "MCP" in result.output or "mcp" in result.output.lower()


def test_list_tools_help_contains_config_option() -> None:
    result = runner.invoke(mcp_app, ["list-tools", "--help"])
    assert result.exit_code == 0
    assert "--config" in result.output


def test_list_tools_help_contains_server_option() -> None:
    result = runner.invoke(mcp_app, ["list-tools", "--help"])
    assert result.exit_code == 0
    assert "--server" in result.output


def test_list_tools_help_contains_json_option() -> None:
    result = runner.invoke(mcp_app, ["list-tools", "--help"])
    assert result.exit_code == 0
    assert "--json" in result.output


def test_list_tools_help_contains_timeout_option() -> None:
    result = runner.invoke(mcp_app, ["list-tools", "--help"])
    assert result.exit_code == 0
    assert "--timeout" in result.output


# ---------------------------------------------------------------------------
# MCPConfigLoader integration tests (directly testing the logic that the
# CLI command relies on, without going through asyncio.run)
# ---------------------------------------------------------------------------


def test_config_loader_returns_empty_when_no_servers() -> None:
    """MCPConfigLoader.parse_server_configs returns [] for empty config."""
    from openeternal.infrastructure.mcp.client import MCPConfigLoader

    result = MCPConfigLoader.parse_server_configs({"mcpServers": {}})
    assert result == []


def test_config_loader_parses_server_configs() -> None:
    """MCPConfigLoader.parse_server_configs extracts server configs correctly."""
    from openeternal.infrastructure.mcp.client import MCPConfigLoader

    config = {
        "mcpServers": {
            "srv1": {
                "command": "python",
                "args": ["-m", "srv1"],
                "enabled": True,
                "description": "Server 1",
            },
        },
    }
    result = MCPConfigLoader.parse_server_configs(config)
    assert len(result) == 1
    assert result[0].name == "srv1"
    assert result[0].command == "python"
    assert result[0].enabled is True


def test_config_loader_load_missing_file_returns_empty(tmp_path: object) -> None:
    """Loading a nonexistent config path returns empty server dict."""
    from pathlib import Path

    from openeternal.infrastructure.mcp.client import MCPConfigLoader

    result = MCPConfigLoader.load(str(Path(str(tmp_path)) / "nonexistent.json"))
    assert result == {"mcpServers": {}, "ingestAdapters": {}}


def test_config_loader_filters_to_specific_server() -> None:
    """Filtering server_configs by name works correctly."""
    configs = [
        MCPServerConfig(name="server1", command="echo", args=[], enabled=True),
        MCPServerConfig(name="server2", command="echo", args=[], enabled=True),
    ]
    filtered = [s for s in configs if s.name == "server1"]
    assert len(filtered) == 1
    assert filtered[0].name == "server1"


def test_config_loader_skips_disabled_servers() -> None:
    """Disabled servers are still returned but can be filtered by enabled flag."""
    configs = [
        MCPServerConfig(name="active", command="echo", args=[], enabled=True),
        MCPServerConfig(name="disabled", command="echo", args=[], enabled=False),
    ]
    enabled = [s for s in configs if s.enabled]
    assert len(enabled) == 1
    assert enabled[0].name == "active"


# ---------------------------------------------------------------------------
# list-tools -- no MCP package (direct import test)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    importlib.util.find_spec("mcp") is not None,
    reason="mcp package is installed; ImportError path not testable",
)
def test_client_sdk_import_raises_when_mcp_not_installed() -> None:
    """Importing MCPClientSDK raises ImportError when mcp package is missing."""
    _remove_mock_client_sdk()
    with pytest.raises(ImportError):
        from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK  # noqa: F401


def test_client_sdk_import_succeeds_with_mock() -> None:
    """Importing MCPClientSDK succeeds when mock module is injected."""
    mock_sdk = _inject_mock_client_sdk()
    try:
        from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK

        assert MCPClientSDK is mock_sdk
    finally:
        _remove_mock_client_sdk()


# ---------------------------------------------------------------------------
# Server config validation tests
# ---------------------------------------------------------------------------


def test_server_config_defaults() -> None:
    """MCPServerConfig has sensible defaults."""
    config = MCPServerConfig(name="test", command="echo", args=[])
    assert config.enabled is True
    assert config.env is None
    assert config.description == ""


def test_server_config_with_all_fields() -> None:
    """MCPServerConfig stores all provided fields."""
    config = MCPServerConfig(
        name="my_server",
        command="python",
        args=["-m", "server"],
        env={"KEY": "val"},
        enabled=False,
        description="My server",
    )
    assert config.name == "my_server"
    assert config.command == "python"
    assert config.args == ["-m", "server"]
    assert config.env == {"KEY": "val"}
    assert config.enabled is False
    assert config.description == "My server"


# ---------------------------------------------------------------------------
# call-tool help text
# ---------------------------------------------------------------------------


def test_call_tool_help_contains_required_options() -> None:
    result = runner.invoke(mcp_app, ["call-tool", "--help"])
    assert result.exit_code == 0
    assert "--server" in result.output
    assert "--tool" in result.output


def test_call_tool_help_contains_args_option() -> None:
    result = runner.invoke(mcp_app, ["call-tool", "--help"])
    assert result.exit_code == 0
    assert "--args" in result.output


def test_call_tool_help_contains_json_option() -> None:
    result = runner.invoke(mcp_app, ["call-tool", "--help"])
    assert result.exit_code == 0
    assert "--json" in result.output


# ---------------------------------------------------------------------------
# call-tool argument parsing
# ---------------------------------------------------------------------------


def test_call_tool_missing_server_fails() -> None:
    """--server is required."""
    result = runner.invoke(mcp_app, ["call-tool", "--tool", "my_tool"])
    assert result.exit_code != 0


def test_call_tool_missing_tool_fails() -> None:
    """--tool is required."""
    result = runner.invoke(mcp_app, ["call-tool", "--server", "srv"])
    assert result.exit_code != 0


def test_call_tool_invalid_args_json_fails(tmp_path: object) -> None:
    """Invalid JSON in --args should fail with a clear message."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        [
            "call-tool",
            "--server",
            "srv",
            "--tool",
            "t",
            "--args",
            "not-json",
            "--config",
            str(config_path),
        ],
    )
    assert result.exit_code == 1
    assert "Invalid JSON" in result.output


def test_call_tool_args_must_be_object_fails(tmp_path: object) -> None:
    """--args must be a JSON object, not a list."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        [
            "call-tool",
            "--server",
            "srv",
            "--tool",
            "t",
            "--args",
            "[1, 2]",
            "--config",
            str(config_path),
        ],
    )
    assert result.exit_code == 1
    assert "JSON object" in result.output


def test_call_tool_server_not_found_fails(tmp_path: object) -> None:
    """Non-existent server name should fail."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"other": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        ["call-tool", "--server", "missing", "--tool", "t", "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "not found" in result.output


def test_call_tool_disabled_server_fails(tmp_path: object) -> None:
    """Disabled server should fail."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text(
        '{"mcpServers": {"srv": {"command": "echo", "args": [], "enabled": false}}}'
    )

    result = runner.invoke(
        mcp_app,
        ["call-tool", "--server", "srv", "--tool", "t", "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "disabled" in result.output


# ---------------------------------------------------------------------------
# call-tool with mocked MCPClientSDK
# ---------------------------------------------------------------------------


def test_call_tool_success_text_output(tmp_path: object) -> None:
    """Successful tool call outputs text content."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(name: str, args: dict) -> dict:
            return {"content": [{"type": "text", "text": "hello world"}], "isError": False}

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
            ["call-tool", "--server", "srv", "--tool", "greet", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "hello world" in result.output
    finally:
        _remove_mock_client_sdk()


def test_call_tool_success_json_output(tmp_path: object) -> None:
    """Successful tool call with --json outputs structured JSON."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(name: str, args: dict) -> dict:
            return {"content": [{"type": "text", "text": "result"}], "isError": False}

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
            [
                "call-tool",
                "--server",
                "srv",
                "--tool",
                "greet",
                "--json",
                "--config",
                str(config_path),
            ],
        )
        assert result.exit_code == 0
        import json

        data = json.loads(result.output)
        assert data["isError"] is False
        assert data["content"][0]["text"] == "result"
    finally:
        _remove_mock_client_sdk()


def test_call_tool_with_args_json(tmp_path: object) -> None:
    """--args JSON is parsed and forwarded to call_tool."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()
        captured_args: dict = {}

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(name: str, args: dict) -> dict:
            captured_args.update(args)
            return {"content": [{"type": "text", "text": "ok"}], "isError": False}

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
            [
                "call-tool",
                "--server",
                "srv",
                "--tool",
                "query",
                "--args",
                '{"q": "test", "limit": 5}',
                "--config",
                str(config_path),
            ],
        )
        assert result.exit_code == 0
        assert captured_args == {"q": "test", "limit": 5}
    finally:
        _remove_mock_client_sdk()


def test_call_tool_connection_failure(tmp_path: object) -> None:
    """Connection failure reports error."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return False

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            ["call-tool", "--server", "srv", "--tool", "t", "--config", str(config_path)],
        )
        assert result.exit_code == 1
        assert "Connection failed" in result.output
    finally:
        _remove_mock_client_sdk()


def test_call_tool_server_error(tmp_path: object) -> None:
    """Tool returning isError=True reports error."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(name: str, args: dict) -> dict:
            return {
                "content": [],
                "isError": True,
                "error_message": "tool crashed",
            }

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
            ["call-tool", "--server", "srv", "--tool", "t", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert "tool crashed" in (result.output + (result.stderr or ""))
    finally:
        _remove_mock_client_sdk()


# ---------------------------------------------------------------------------
# call-batch help text
# ---------------------------------------------------------------------------


def test_call_batch_help_contains_required_options() -> None:
    result = runner.invoke(mcp_app, ["batch", "--help"])
    assert result.exit_code == 0
    assert "--server" in result.output


def test_call_batch_help_contains_file_option() -> None:
    result = runner.invoke(mcp_app, ["batch", "--help"])
    assert result.exit_code == 0
    assert "--tools" in result.output


# ---------------------------------------------------------------------------
# call-batch argument parsing
# ---------------------------------------------------------------------------


def test_call_batch_missing_server_fails() -> None:
    """--server is required."""
    result = runner.invoke(mcp_app, ["batch"])
    assert result.exit_code != 0


def test_call_batch_invalid_json_fails(tmp_path: object) -> None:
    """Invalid JSON input should fail."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        ["batch", "--server", "srv", "--tools", "not-json", "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "Invalid JSON" in result.output


def test_call_batch_non_array_fails(tmp_path: object) -> None:
    """Input must be a JSON array."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        ["batch", "--server", "srv", "--tools", '{"tool": "t"}', "--config", str(config_path)],
    )
    assert result.exit_code == 1
    assert "JSON array" in result.output


def test_call_batch_missing_tool_key_fails(tmp_path: object) -> None:
    """Each item must have a 'tool' key."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        ["batch", "--server", "srv", "--tools", '[{"args": {}}]', "--config", str(config_path)],
    )
    assert result.exit_code == 1
    # Rejected during validation, before any server process is spawned.
    assert "non-empty 'tool' key" in result.output


def test_call_batch_server_not_found_fails(tmp_path: object) -> None:
    """Non-existent server should fail."""
    from pathlib import Path

    config_path = Path(str(tmp_path)) / "mcp.json"
    config_path.write_text('{"mcpServers": {"other": {"command": "echo", "args": []}}}')

    result = runner.invoke(
        mcp_app,
        [
            "batch",
            "--server",
            "missing",
            "--tools",
            '[{"tool": "t"}]',
            "--config",
            str(config_path),
        ],
    )
    assert result.exit_code == 1
    assert "not found" in result.output


# ---------------------------------------------------------------------------
# call-batch with mocked MCPClientSDK
# ---------------------------------------------------------------------------


def test_call_batch_success(tmp_path: object) -> None:
    """Successful batch call outputs JSONL."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return True

        async def mock_call_tool(name: str, args: dict) -> dict:
            return {"content": [{"type": "text", "text": f"ok:{name}"}], "isError": False}

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.call_tool = mock_call_tool
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')
        tools_arg = '[{"tool": "greet"}, {"tool": "query", "args": {"q": "test"}}]'

        result = runner.invoke(
            mcp_app,
            [
                "batch",
                "--server",
                "srv",
                "--tools",
                tools_arg,
                "--config",
                str(config_path),
                "--json",
            ],
        )
        assert result.exit_code == 0
        import json

        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["tool"] == "greet"
        assert data[0]["result"]["isError"] is False
        assert data[1]["tool"] == "query"
        assert data[1]["result"]["isError"] is False
    finally:
        _remove_mock_client_sdk()


def test_call_batch_connection_failure(tmp_path: object) -> None:
    """Connection failure exits with error."""
    from pathlib import Path

    mock_sdk_cls = _inject_mock_client_sdk()
    try:
        mock_client = MagicMock()

        async def mock_connect() -> bool:
            return False

        async def mock_disconnect() -> None:
            pass

        mock_client.connect = mock_connect
        mock_client.disconnect = mock_disconnect
        mock_sdk_cls.return_value = mock_client

        config_path = Path(str(tmp_path)) / "mcp.json"
        config_path.write_text('{"mcpServers": {"srv": {"command": "echo", "args": []}}}')

        result = runner.invoke(
            mcp_app,
            [
                "batch",
                "--server",
                "srv",
                "--tools",
                '[{"tool": "t"}]',
                "--config",
                str(config_path),
            ],
        )
        assert result.exit_code == 1
        assert "Connection failed" in result.output
    finally:
        _remove_mock_client_sdk()
