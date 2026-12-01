"""Tests for MCP Client configuration and CLI."""

from __future__ import annotations

import json
from pathlib import Path

from openeternal.infrastructure.mcp.client import MCPConfigLoader, MCPServerConfig


class TestMCPConfigLoader:
    def test_load_missing_file_returns_empty(self, tmp_path: Path) -> None:
        config = MCPConfigLoader.load(str(tmp_path / "nonexistent.json"))
        assert config == {"mcpServers": {}, "ingestAdapters": {}}

    def test_load_valid_config(self, tmp_path: Path) -> None:
        config_path = tmp_path / "mcp_config.json"
        config_path.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "test-server": {
                            "command": "python",
                            "args": ["-m", "test"],
                            "enabled": True,
                            "description": "Test server",
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        config = MCPConfigLoader.load(str(config_path))
        assert "test-server" in config["mcpServers"]

    def test_load_invalid_json_returns_empty(self, tmp_path: Path) -> None:
        config_path = tmp_path / "bad.json"
        config_path.write_text("not valid json{{{", encoding="utf-8")
        config = MCPConfigLoader.load(str(config_path))
        assert config == {"mcpServers": {}, "ingestAdapters": {}}

    def test_load_non_dict_json_returns_empty(self, tmp_path: Path) -> None:
        config_path = tmp_path / "list.json"
        config_path.write_text('["not", "a", "dict"]', encoding="utf-8")
        config = MCPConfigLoader.load(str(config_path))
        assert config == {"mcpServers": {}, "ingestAdapters": {}}

    def test_parse_server_configs(self) -> None:
        config = {
            "mcpServers": {
                "srv1": {
                    "command": "python",
                    "args": ["-m", "srv1"],
                    "env": {"KEY": "val"},
                    "enabled": True,
                    "description": "Server 1",
                },
                "srv2": {
                    "command": "node",
                    "args": ["server.js"],
                    "enabled": False,
                },
            }
        }
        servers = MCPConfigLoader.parse_server_configs(config)
        assert len(servers) == 2
        names = {s.name for s in servers}
        assert names == {"srv1", "srv2"}
        srv1 = next(s for s in servers if s.name == "srv1")
        assert srv1.command == "python"
        assert srv1.args == ["-m", "srv1"]
        assert srv1.env == {"KEY": "val"}
        assert srv1.enabled is True
        srv2 = next(s for s in servers if s.name == "srv2")
        assert srv2.enabled is False

    def test_parse_server_configs_empty(self) -> None:
        servers = MCPConfigLoader.parse_server_configs({})
        assert servers == []

    def test_parse_ingest_configs(self) -> None:
        config = {
            "ingestAdapters": {
                "obsidian": {
                    "mcpServer": "obsidian-mcp",
                    "tools": ["read_note", "write_note"],
                    "batchSize": 5,
                    "description": "Obsidian adapter",
                }
            }
        }
        adapters = MCPConfigLoader.parse_ingest_configs(config)
        assert len(adapters) == 1
        assert adapters[0].name == "obsidian"
        assert adapters[0].mcp_server == "obsidian-mcp"
        assert adapters[0].tools == ["read_note", "write_note"]
        assert adapters[0].batch_size == 5

    def test_parse_ingest_configs_empty(self) -> None:
        adapters = MCPConfigLoader.parse_ingest_configs({})
        assert adapters == []


class TestMCPServerConfig:
    def test_defaults(self) -> None:
        config = MCPServerConfig(name="test", command="python", args=[])
        assert config.enabled is True
        assert config.env is None
        assert config.description == ""


class TestMCPCLISmoke:
    def test_list_tools_help(self, tmp_path: Path) -> None:
        from typer.testing import CliRunner

        from openeternal.cli.commands.mcp import mcp_app

        runner = CliRunner()
        result = runner.invoke(mcp_app, ["list-tools", "--help"])
        assert result.exit_code == 0
        assert "--config" in result.output

    def test_list_tools_missing_config(self, tmp_path: Path) -> None:
        from typer.testing import CliRunner

        from openeternal.cli.commands.mcp import mcp_app

        runner = CliRunner()
        result = runner.invoke(
            mcp_app,
            ["list-tools", "--config", str(tmp_path / "nonexistent.json")],
        )
        # Should succeed with "no servers" message or fail gracefully
        assert result.exit_code in (0, 1)

    def test_list_tools_empty_config(self, tmp_path: Path) -> None:
        from typer.testing import CliRunner

        from openeternal.cli.commands.mcp import mcp_app

        config_path = tmp_path / "empty.json"
        config_path.write_text('{"mcpServers": {}}', encoding="utf-8")

        runner = CliRunner()
        result = runner.invoke(
            mcp_app,
            ["list-tools", "--config", str(config_path)],
        )
        assert result.exit_code == 1
        assert "no" in result.output.lower() or "not" in result.output.lower()
