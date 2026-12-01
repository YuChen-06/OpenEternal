"""MCP Client Manager

管理多个外部 MCP Server 连接，支持调用外部工具。

参考：plan-mcp-integration.md Phase 2
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from openeternal.infrastructure.paths import get_mcp_config_path


class TransportType(str, Enum):
    """MCP 传输协议类型"""

    STDIO = "stdio"
    SSE = "sse"
    STREAMABLE_HTTP = "streamable_http"


@dataclass
class MCPServerConfig:
    """MCP Server 配置

    对于 stdio transport，使用 command + args 启动子进程。
    对于 SSE/Streamable HTTP transport，使用 url 连接远程服务器，
    env 字段作为 HTTP headers 传递（如 Authorization）。
    """

    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    enabled: bool = True
    description: str = ""
    transport: TransportType = TransportType.STDIO
    url: str = ""


def validate_server_config(config: MCPServerConfig) -> str | None:
    """验证 server 配置。返回错误信息或 None。"""
    if config.transport == TransportType.STDIO:
        if not config.command:
            return f"Server '{config.name}': stdio transport requires 'command'"
    else:
        if not config.url:
            return f"Server '{config.name}': {config.transport.value} transport requires 'url'"
    return None


@dataclass
class IngestAdapterConfig:
    """Ingest Adapter 配置"""

    name: str
    mcp_server: str
    tools: list[str]
    batch_size: int = 10
    description: str = ""


class MCPConfigLoader:
    """MCP 配置加载器"""

    @staticmethod
    def load(config_path: str | None = None) -> dict[str, Any]:
        """加载 MCP 配置文件

        Args:
            config_path: 配置文件路径，默认从环境变量或默认位置读取

        Returns:
            配置字典
        """
        if config_path is None:
            # 优先使用环境变量，然后检查项目目录 .openeternal/
            env_path = os.getenv("OPENETERNAL_MCP_CONFIG_PATH")
            if env_path:
                config_path = env_path
            else:
                # 检查数据目录下的 mcp_config.json
                project_config = get_mcp_config_path()
                if project_config.exists():
                    config_path = str(project_config)
                else:
                    # 回退到用户目录
                    config_path = os.path.expanduser("~/.openeternal/mcp_config.json")

        path = Path(config_path)
        if not path.exists():
            return {"mcpServers": {}, "ingestAdapters": {}}

        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
                return {"mcpServers": {}, "ingestAdapters": {}}
        except (json.JSONDecodeError, OSError):
            from loguru import logger

            logger.warning("Failed to parse MCP config: {}", path)
            return {"mcpServers": {}, "ingestAdapters": {}}

    @staticmethod
    def parse_server_configs(config: dict[str, Any]) -> list[MCPServerConfig]:
        """解析 Server 配置列表"""
        from loguru import logger

        servers = []
        for name, server_config in config.get("mcpServers", {}).items():
            transport_str = server_config.get("transport", "stdio")
            try:
                transport = TransportType(transport_str)
            except ValueError:
                logger.warning(
                    "Unknown transport '{}' for server '{}', defaulting to stdio",
                    transport_str,
                    name,
                )
                transport = TransportType.STDIO

            sc = MCPServerConfig(
                name=name,
                command=server_config.get("command", ""),
                args=server_config.get("args", []),
                env=server_config.get("env"),
                enabled=server_config.get("enabled", True),
                description=server_config.get("description", ""),
                transport=transport,
                url=server_config.get("url", ""),
            )

            err = validate_server_config(sc)
            if err:
                logger.warning("Skipping invalid server config: {}", err)
                continue
            servers.append(sc)
        return servers

    @staticmethod
    def parse_ingest_configs(config: dict[str, Any]) -> list[IngestAdapterConfig]:
        """解析 Ingest Adapter 配置列表"""
        adapters = []
        for name, adapter_config in config.get("ingestAdapters", {}).items():
            adapters.append(
                IngestAdapterConfig(
                    name=name,
                    mcp_server=adapter_config.get("mcpServer", ""),
                    tools=adapter_config.get("tools", []),
                    batch_size=adapter_config.get("batchSize", 10),
                    description=adapter_config.get("description", ""),
                )
            )
        return adapters


class MCPClient:
    """MCP Client 基类

    用于与外部 MCP Server 通信。
    """

    def __init__(self, server_config: MCPServerConfig) -> None:
        self.config = server_config
        self._connected = False

    async def connect(self) -> bool:
        """连接到 MCP Server

        Returns:
            True 如果连接成功

        Raises:
            NotImplementedError: 基类不实现，需使用 MCPClientSDK
        """
        raise NotImplementedError("Use MCPClientSDK for real MCP connections")

    async def disconnect(self) -> None:
        """断开连接"""
        raise NotImplementedError("Use MCPClientSDK for real MCP connections")

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """调用远程工具

        Args:
            tool_name: 工具名称
            arguments: 工具参数

        Returns:
            工具执行结果

        Raises:
            NotImplementedError: 基类不实现，需使用 MCPClientSDK
        """
        raise NotImplementedError("Use MCPClientSDK for real MCP connections")

    async def list_tools(self) -> list[dict[str, Any]]:
        """列出可用的工具

        Returns:
            工具列表

        Raises:
            NotImplementedError: 基类不实现，需使用 MCPClientSDK
        """
        raise NotImplementedError("Use MCPClientSDK for real MCP connections")

    @property
    def is_connected(self) -> bool:
        return self._connected


class MCPClientManager:
    """MCP Client 管理器

    管理多个 MCP Client 连接。
    """

    def __init__(self, config_path: str | None = None) -> None:
        self.config_loader = MCPConfigLoader()
        self.config = self.config_loader.load(config_path)
        self.server_configs = self.config_loader.parse_server_configs(self.config)
        self.ingest_configs = self.config_loader.parse_ingest_configs(self.config)
        self._clients: dict[str, MCPClient] = {}

    async def connect_all(self) -> dict[str, bool]:
        """连接所有启用的 MCP Server

        Returns:
            连接结果 {server_name: success}
        """
        try:
            from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK

            client_cls: type[MCPClient] = MCPClientSDK
        except ImportError:
            client_cls = MCPClient

        results = {}
        for server_config in self.server_configs:
            if not server_config.enabled:
                continue

            client = client_cls(server_config)
            success = await client.connect()
            if success:
                self._clients[server_config.name] = client
            results[server_config.name] = success

        return results

    async def disconnect_all(self) -> None:
        """断开所有连接"""
        for client in self._clients.values():
            await client.disconnect()
        self._clients.clear()

    def get_client(self, server_name: str) -> MCPClient | None:
        """获取指定名称的 Client

        Args:
            server_name: Server 名称

        Returns:
            MCPClient 或 None
        """
        return self._clients.get(server_name)

    def list_connected_servers(self) -> list[str]:
        """列出已连接的服务器名称"""
        return [name for name, client in self._clients.items() if client.is_connected]

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """调用指定服务器的工具

        Args:
            server_name: 服务器名称
            tool_name: 工具名称
            arguments: 工具参数

        Returns:
            工具执行结果
        """
        client = self.get_client(server_name)
        if not client:
            raise ValueError(f"Server {server_name} not connected")

        return await client.call_tool(tool_name, arguments)
