"""MCP Client 实际连接实现

使用 mcp SDK 实现与外部 MCP Server 的 stdio 连接。

参考：plan-mcp-integration.md Phase 2
"""

from __future__ import annotations

import asyncio
from enum import Enum
from typing import Any

from loguru import logger
from mcp import ClientSession
from pydantic import AnyUrl

from openeternal.infrastructure.mcp.client import MCPClient as MCPClientBase
from openeternal.infrastructure.mcp.client import MCPServerConfig


class MCPErrorType(str, Enum):
    """MCP 操作故障分类"""

    TIMEOUT = "timeout"
    CONNECTION_REFUSED = "connection_refused"
    TOOL_ERROR = "tool_error"
    NOT_CONNECTED = "not_connected"
    UNKNOWN = "unknown"


DEFAULT_CONNECT_TIMEOUT_S = 30.0
DEFAULT_CALL_TIMEOUT_S = 60.0


def _classify_error(exc: Exception) -> MCPErrorType:
    """根据异常类型分类故障"""
    if isinstance(exc, asyncio.TimeoutError):
        return MCPErrorType.TIMEOUT
    if isinstance(exc, ConnectionRefusedError | ConnectionError | OSError):
        return MCPErrorType.CONNECTION_REFUSED
    if isinstance(exc, RuntimeError) and "not connected" in str(exc).lower():
        return MCPErrorType.NOT_CONNECTED
    return MCPErrorType.UNKNOWN


class MCPClientSDK(MCPClientBase):
    """基于 mcp SDK 的 MCP Client 实现

    使用 stdio 传输与 MCP Server 通信。
    """

    def __init__(
        self,
        server_config: MCPServerConfig,
        *,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT_S,
        call_timeout: float = DEFAULT_CALL_TIMEOUT_S,
    ) -> None:
        super().__init__(server_config)
        self._session: ClientSession | None = None
        self._transport_ctx: Any | None = None
        self._read_stream: Any | None = None
        self._write_stream: Any | None = None
        self._connect_timeout = connect_timeout
        self._call_timeout = call_timeout

    async def connect(self) -> bool:
        """连接到 MCP Server

        Returns:
            True 如果连接成功
        """
        try:
            read_stream, write_stream = await self._open_transport()
            self._read_stream = read_stream
            self._write_stream = write_stream

            self._session = ClientSession(self._read_stream, self._write_stream)
            await self._session.__aenter__()

            await asyncio.wait_for(
                self._session.initialize(),
                timeout=self._connect_timeout,
            )

            self._connected = True
            return True

        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to connect to MCP server {}: [{}] {}",
                self.config.name,
                error_type.value,
                e,
            )
            await self.disconnect()
            return False

    async def _open_transport(self) -> tuple[Any, Any]:
        """打开对应的 transport，返回 (read_stream, write_stream)。"""
        from openeternal.infrastructure.mcp.client import TransportType

        if self.config.transport == TransportType.STDIO:
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client

            params = StdioServerParameters(
                command=self.config.command,
                args=self.config.args,
                env=self.config.env,
            )
            self._transport_ctx = stdio_client(params)

        elif self.config.transport == TransportType.SSE:
            from mcp.client.sse import sse_client

            self._transport_ctx = sse_client(
                url=self.config.url,
                headers=self.config.env,
            )

        elif self.config.transport == TransportType.STREAMABLE_HTTP:
            from mcp.client.streamable_http import streamablehttp_client

            self._transport_ctx = streamablehttp_client(
                url=self.config.url,
            )

        else:
            raise ValueError(f"Unsupported transport: {self.config.transport}")

        read_stream, write_stream = await asyncio.wait_for(
            self._transport_ctx.__aenter__(),
            timeout=self._connect_timeout,
        )
        return read_stream, write_stream

    async def list_tools(self) -> list[dict[str, Any]]:
        """列出可用的工具 (通过 MCP SDK 查询)

        Returns:
            工具列表, 每个工具包含 name, description, inputSchema
        """
        if not self._connected or not self._session:
            raise RuntimeError("Not connected to MCP server")

        try:
            result = await asyncio.wait_for(
                self._session.list_tools(),
                timeout=self._call_timeout,
            )
            return [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": tool.inputSchema,
                }
                for tool in result.tools
            ]
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to list tools from MCP server {}: [{}] {}",
                self.config.name,
                error_type.value,
                e,
            )
            return []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """调用远程工具 (通过 MCP SDK)

        Args:
            tool_name: 工具名称
            arguments: 工具参数

        Returns:
            工具执行结果，包含 error_type 和 error_message（失败时）
        """
        if not self._connected or not self._session:
            return {
                "content": [],
                "isError": True,
                "error_type": MCPErrorType.NOT_CONNECTED.value,
                "error_message": "Not connected to MCP server",
            }

        try:
            result = await asyncio.wait_for(
                self._session.call_tool(tool_name, arguments),
                timeout=self._call_timeout,
            )
            content = []
            for item in result.content:
                if hasattr(item, "text"):
                    content.append({"type": "text", "text": item.text})
                elif hasattr(item, "data"):
                    content.append({"type": item.type, "data": item.data})
                else:
                    content.append({"type": getattr(item, "type", "unknown"), "text": str(item)})
            return {"content": content, "isError": result.isError}
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to call tool {} on MCP server {}: [{}] {}",
                tool_name,
                self.config.name,
                error_type.value,
                e,
            )
            return {
                "content": [],
                "isError": True,
                "error_type": error_type.value,
                "error_message": str(e),
            }

    async def list_resources(self) -> list[dict[str, Any]]:
        """列出可用的资源 (通过 MCP SDK 查询)

        Returns:
            资源列表, 每个资源包含 uri, name, description, mimeType
        """
        if not self._connected or not self._session:
            raise RuntimeError("Not connected to MCP server")

        try:
            result = await asyncio.wait_for(
                self._session.list_resources(),
                timeout=self._call_timeout,
            )
            return [
                {
                    "uri": str(resource.uri),
                    "name": resource.name,
                    "description": getattr(resource, "description", None),
                    "mimeType": getattr(resource, "mimeType", None),
                }
                for resource in result.resources
            ]
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to list resources from MCP server {}: [{}] {}",
                self.config.name,
                error_type.value,
                e,
            )
            return []

    async def read_resource(self, uri: str) -> dict[str, Any]:
        """读取远程资源 (通过 MCP SDK)

        Args:
            uri: 资源 URI

        Returns:
            资源内容，包含 contents 列表和 isError 标志
        """
        if not self._connected or not self._session:
            return {
                "contents": [],
                "isError": True,
                "error_type": MCPErrorType.NOT_CONNECTED.value,
                "error_message": "Not connected to MCP server",
            }

        try:
            result = await asyncio.wait_for(
                self._session.read_resource(AnyUrl(uri)),
                timeout=self._call_timeout,
            )
            contents = []
            for item in result.contents:
                content: dict[str, Any] = {}
                if hasattr(item, "text"):
                    content["type"] = "text"
                    content["text"] = item.text
                elif hasattr(item, "blob"):
                    content["type"] = "blob"
                    content["blob"] = item.blob
                if hasattr(item, "mimeType"):
                    content["mimeType"] = item.mimeType
                if hasattr(item, "uri"):
                    content["uri"] = str(item.uri)
                contents.append(content)
            return {"contents": contents, "isError": False}
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to read resource {} from MCP server {}: [{}] {}",
                uri,
                self.config.name,
                error_type.value,
                e,
            )
            return {
                "contents": [],
                "isError": True,
                "error_type": error_type.value,
                "error_message": str(e),
            }

    async def list_prompts(self) -> list[dict[str, Any]]:
        """列出可用的 prompts (通过 MCP SDK 查询)

        Returns:
            prompts 列表, 每个包含 name, description, arguments
        """
        if not self._connected or not self._session:
            raise RuntimeError("Not connected to MCP server")

        try:
            result = await asyncio.wait_for(
                self._session.list_prompts(),
                timeout=self._call_timeout,
            )
            return [
                {
                    "name": prompt.name,
                    "description": getattr(prompt, "description", None),
                    "arguments": [
                        {
                            "name": arg.name,
                            "description": getattr(arg, "description", None),
                            "required": getattr(arg, "required", None),
                        }
                        for arg in (getattr(prompt, "arguments", None) or [])
                    ],
                }
                for prompt in result.prompts
            ]
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to list prompts from MCP server {}: [{}] {}",
                self.config.name,
                error_type.value,
                e,
            )
            return []

    async def get_prompt(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """获取远程 prompt (通过 MCP SDK)

        Args:
            name: prompt 名称
            arguments: prompt 参数

        Returns:
            prompt 结果，包含 description 和 messages
        """
        if not self._connected or not self._session:
            return {
                "messages": [],
                "isError": True,
                "error_type": MCPErrorType.NOT_CONNECTED.value,
                "error_message": "Not connected to MCP server",
            }

        try:
            result = await asyncio.wait_for(
                self._session.get_prompt(name, arguments),
                timeout=self._call_timeout,
            )
            messages = []
            for msg in result.messages:
                message: dict[str, Any] = {
                    "role": msg.role,
                }
                if hasattr(msg.content, "text"):
                    message["type"] = "text"
                    message["text"] = msg.content.text
                elif hasattr(msg.content, "data"):
                    message["type"] = getattr(msg.content, "type", "image")
                    message["data"] = msg.content.data
                else:
                    message["type"] = "text"
                    message["text"] = str(msg.content)
                messages.append(message)
            return {
                "description": getattr(result, "description", None),
                "messages": messages,
                "isError": False,
            }
        except Exception as e:
            error_type = _classify_error(e)
            logger.error(
                "Failed to get prompt {} from MCP server {}: [{}] {}",
                name,
                self.config.name,
                error_type.value,
                e,
            )
            return {
                "messages": [],
                "isError": True,
                "error_type": error_type.value,
                "error_message": str(e),
            }

    _RETRYABLE_TYPES = {MCPErrorType.CONNECTION_REFUSED, MCPErrorType.TIMEOUT}

    async def call_tool_with_retry(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        """调用远程工具，对可重试错误自动重连重试。

        对 CONNECTION_REFUSED 和 TIMEOUT 错误执行：
        disconnect -> exponential backoff -> connect -> retry

        Args:
            tool_name: 工具名称
            arguments: 工具参数
            max_retries: 最大重试次数 (默认 2)

        Returns:
            工具执行结果
        """
        args = arguments or {}
        last_result: dict[str, Any] = {}
        for attempt in range(max_retries + 1):
            last_result = await self.call_tool(tool_name, args)

            if not last_result.get("isError"):
                return last_result

            error_type_str = last_result.get("error_type")
            if error_type_str is None:
                return last_result

            try:
                error_type = MCPErrorType(error_type_str)
            except ValueError:
                return last_result

            if error_type not in self._RETRYABLE_TYPES:
                return last_result

            # Not the last attempt -> reconnect and retry
            if attempt < max_retries:
                delay = 2**attempt  # 1s, 2s
                logger.warning(
                    "Tool {} failed on MCP server {} ({}), retrying in {}s (attempt {}/{})",
                    tool_name,
                    self.config.name,
                    error_type.value,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                await self.disconnect()
                await asyncio.sleep(delay)
                await self.connect()

        return last_result

    async def disconnect(self) -> None:
        """断开连接"""
        try:
            if self._session:
                await self._session.__aexit__(None, None, None)
        except Exception:
            logger.error("MCP client session close failed", exc_info=True)
        finally:
            self._session = None

        try:
            if self._transport_ctx:
                await self._transport_ctx.__aexit__(None, None, None)
        except Exception:
            logger.error("MCP client transport close failed", exc_info=True)
        finally:
            self._transport_ctx = None
