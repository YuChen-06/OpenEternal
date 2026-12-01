"""Obsidian MCP Ingest Adapter

通过 MCP Client 调用 obsidian-cli-mcp 导入笔记。
作为 L0 Vault 扫描的增强选项。

参考：plan-mcp-integration.md Phase 2
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from loguru import logger

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence

if TYPE_CHECKING:
    from openeternal.infrastructure.mcp.client import MCPClientManager


class ObsidianMCPIngestAdapter:
    """Obsidian MCP Ingest 适配器

    通过 MCP Client 调用 obsidian-cli-mcp 工具导入笔记。
    """

    def __init__(self, mcp_manager: MCPClientManager | None = None) -> None:
        """初始化适配器

        Args:
            mcp_manager: MCP Client 管理器，如果为 None 则自动创建
        """
        self.mcp_manager = mcp_manager
        self.server_name = "obsidian"
        self.list_tool = "obsidian_list_files"
        self.read_tool = "obsidian_read_note"

    async def ingest(self) -> list[Evidence]:
        """通过 MCP 导入 Obsidian 笔记

        Returns:
            Evidence 列表
        """
        if self.mcp_manager is None:
            raise RuntimeError("MCP manager not initialized")

        # 1. 列出所有笔记文件
        list_result = await self.mcp_manager.call_tool(
            self.server_name,
            self.list_tool,
            {},
        )

        if list_result.get("isError"):
            raise RuntimeError(f"Failed to list files: {list_result}")

        files = self._extract_files(list_result)

        # 2. 逐个读取笔记内容
        evidence_list = []
        for file_path in files:
            try:
                read_result = await self.mcp_manager.call_tool(
                    self.server_name,
                    self.read_tool,
                    {"path": file_path},
                )

                if read_result.get("isError"):
                    continue

                evidence = self._convert_to_evidence(file_path, read_result)
                if evidence:
                    evidence_list.append(evidence)

            except Exception:
                # 单个文件失败不影响整体
                logger.warning("obsidian mcp adapter operation failed", exc_info=True)
                continue

        return evidence_list

    def _extract_files(self, list_result: dict[str, Any]) -> list[str]:
        """从 list_files 结果中提取文件路径列表"""
        content = list_result.get("content", [])

        # 从 content 中提取文本
        files = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text", "")
                # 假设是 JSON 格式的文件列表
                try:
                    import json

                    data = json.loads(text)
                    if isinstance(data, list):
                        files.extend(data)
                    elif isinstance(data, dict) and "files" in data:
                        files.extend(data["files"])
                except json.JSONDecodeError:
                    # 尝试按行分割
                    files.extend(line.strip() for line in text.split("\n") if line.strip())

        return files

    def _convert_to_evidence(
        self,
        file_path: str,
        read_result: dict[str, Any],
    ) -> Evidence | None:
        """将 MCP 读取结果转换为 Evidence"""
        content = read_result.get("content", [])

        # 从 content 中提取文本
        note_content = ""
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                note_content = item.get("text", "")
                break

        if not note_content:
            return None

        # 提取 frontmatter（如果有）
        from openeternal.adapters.obsidian.indexer import parse_frontmatter

        frontmatter, body = parse_frontmatter(note_content)

        # 构建 metadata
        metadata = {
            "source": "mcp-obsidian",
            "file_path": file_path,
            "frontmatter": frontmatter,
            "has_frontmatter": bool(frontmatter),
        }

        evidence = new_evidence(
            content=note_content,
            source=f"obsidian-mcp:{file_path}",
            captured_at=frontmatter.get("created", ""),
            ingested_at=None,
            type="obsidian-mcp",
            metadata_json=metadata,
        )

        return evidence

    async def check_available(self) -> bool:
        """检查 MCP Server 是否可用"""
        if self.mcp_manager is None:
            return False

        try:
            client = self.mcp_manager.get_client(self.server_name)
            return client is not None and client.is_connected
        except Exception:
            logger.warning("obsidian mcp adapter operation failed", exc_info=True)
            return False
