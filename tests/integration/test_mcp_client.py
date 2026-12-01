"""MCP Client 集成测试

测试 MCP Client Manager 和配置加载。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openeternal.infrastructure.mcp.client import (
    MCPClient,
    MCPClientManager,
    MCPConfigLoader,
    MCPServerConfig,
)


class TestMCPConfigLoader:
    """测试 MCP 配置加载"""

    def test_load_nonexistent_file(self) -> None:
        config = MCPConfigLoader.load("/nonexistent/path.json")
        assert config == {"mcpServers": {}, "ingestAdapters": {}}

    def test_load_valid_config(self, tmp_path: Path) -> None:
        config_file = tmp_path / "mcp_config.json"
        test_config = {
            "mcpServers": {
                "test-server": {
                    "command": "python",
                    "args": ["-m", "test"],
                    "env": {"TEST": "value"},
                    "enabled": True,
                    "description": "Test server",
                }
            },
            "ingestAdapters": {
                "test-adapter": {
                    "mcpServer": "test-server",
                    "tools": ["tool1", "tool2"],
                    "batchSize": 5,
                }
            },
        }
        config_file.write_text(json.dumps(test_config))

        config = MCPConfigLoader.load(str(config_file))
        assert "mcpServers" in config
        assert config["mcpServers"]["test-server"]["command"] == "python"

    def test_parse_server_configs(self) -> None:
        config = {
            "mcpServers": {
                "server1": {
                    "command": "cmd1",
                    "args": ["arg1"],
                    "enabled": True,
                    "description": "Desc 1",
                },
                "server2": {
                    "command": "cmd2",
                    "args": [],
                    "enabled": False,
                },
            }
        }

        servers = MCPConfigLoader.parse_server_configs(config)
        assert len(servers) == 2

        server1 = next(s for s in servers if s.name == "server1")
        assert server1.command == "cmd1"
        assert server1.enabled is True
        assert server1.description == "Desc 1"

    def test_parse_ingest_configs(self) -> None:
        config = {
            "ingestAdapters": {
                "adapter1": {
                    "mcpServer": "server1",
                    "tools": ["tool1"],
                    "batchSize": 10,
                    "description": "Test adapter",
                }
            }
        }

        adapters = MCPConfigLoader.parse_ingest_configs(config)
        assert len(adapters) == 1
        assert adapters[0].name == "adapter1"
        assert adapters[0].mcp_server == "server1"
        assert adapters[0].batch_size == 10


class TestMCPClient:
    """测试 MCP Client 基类"""

    def test_initial_state(self) -> None:
        config = MCPServerConfig(
            name="test",
            command="python",
            args=[],
            enabled=True,
        )
        client = MCPClient(config)

        assert client.config == config
        assert client.is_connected is False


class TestMCPClientManager:
    """测试 MCP Client Manager"""

    @pytest.fixture
    def mock_config_file(self, tmp_path: Path) -> Path:
        config_file = tmp_path / "mcp_config.json"
        test_config = {
            "mcpServers": {
                "disabled-server": {
                    "command": "python",
                    "args": [],
                    "enabled": False,
                }
            },
            "ingestAdapters": {},
        }
        config_file.write_text(json.dumps(test_config))
        return config_file

    def test_manager_loads_config(self, mock_config_file: Path) -> None:
        manager = MCPClientManager(str(mock_config_file))

        assert len(manager.server_configs) == 1
        assert manager.server_configs[0].name == "disabled-server"

    def test_list_connected_servers_empty(self, mock_config_file: Path) -> None:
        manager = MCPClientManager(str(mock_config_file))

        # 未连接任何服务器
        connected = manager.list_connected_servers()
        assert connected == []


class TestIntegration:
    """集成测试"""

    @pytest.mark.skip(reason="需要实际 MCP Server 运行")
    def test_real_mcp_connection(self) -> None:
        """测试真实 MCP 连接（需要外部 MCP Server）"""
        pass

    def test_config_roundtrip(self, tmp_path: Path) -> None:
        """测试配置读写一致性"""
        config_file = tmp_path / "mcp_config.json"

        original_config = {
            "mcpServers": {
                "obsidian": {
                    "command": "npx",
                    "args": ["-y", "obsidian-cli-mcp"],
                    "env": {"OBSIDIAN_VAULT_PATH": "/path/to/vault"},
                    "enabled": True,
                    "description": "Obsidian MCP",
                }
            },
            "ingestAdapters": {
                "obsidian": {
                    "mcpServer": "obsidian",
                    "tools": ["obsidian_list_files", "obsidian_read_note"],
                    "batchSize": 10,
                }
            },
        }

        # 写入
        config_file.write_text(json.dumps(original_config, indent=2))

        # 读取
        loaded = MCPConfigLoader.load(str(config_file))
        servers = MCPConfigLoader.parse_server_configs(loaded)
        adapters = MCPConfigLoader.parse_ingest_configs(loaded)

        assert len(servers) == 1
        assert servers[0].name == "obsidian"
        assert servers[0].command == "npx"

        assert len(adapters) == 1
        assert adapters[0].name == "obsidian"
        assert adapters[0].mcp_server == "obsidian"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
