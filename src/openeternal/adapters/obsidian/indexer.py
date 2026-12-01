"""Obsidian Vault L0 扫描适配器

零依赖扫描 Obsidian Vault，提取 markdown notes 到 Evidence。
支持 frontmatter、wiki links、Relations 区块提取。

参考：plan-obsidian-integration.md
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]
from loguru import logger

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence


@dataclass
class ObsidianNote:
    """解析后的 Obsidian Note"""

    file_path: str  # 绝对路径
    vault_path: str  # Vault 根目录
    relative_path: str  # 相对于 vault 的路径
    content: str  # 原始内容
    frontmatter: dict[str, Any]  # YAML frontmatter
    body: str  # 去除 frontmatter 后的正文
    wiki_links: list[str]  # [[...]] 链接
    relations: list[dict[str, str]]  # [^类型::目标] 关系
    mtime: float  # 文件修改时间
    file_hash: str  # 文件内容 hash (用于增量检测)


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """解析 YAML frontmatter

    Args:
        content: 完整的 markdown 内容

    Returns:
        (frontmatter_dict, body_without_frontmatter)
    """
    # 匹配 ---\n...\n--- 格式
    pattern = r"^---\s*\n(.*?)\n---\s*\n"
    match = re.match(pattern, content, re.DOTALL)

    if match:
        frontmatter_text = match.group(1)
        body = content[match.end() :]
        try:
            frontmatter = yaml.safe_load(frontmatter_text) or {}
        except yaml.YAMLError:
            frontmatter = {"_parse_error": "invalid_yaml"}
        return frontmatter, body

    return {}, content


def extract_wiki_links(content: str) -> list[str]:
    """提取 Obsidian wiki links [[...]]

    支持格式：
    - [[Note Title]]
    - [[Note Title|Display Text]]
    - [[Folder/Note Title]]

    Returns:
        链接目标列表（不含别名）
    """
    # 匹配 [[...]] 内容
    pattern = r"\[\[([^\]]+)\]\]"
    matches = re.findall(pattern, content)

    # 处理别名：[[Title|Alias]] -> Title
    return [t for m in matches if (t := m.split("|")[0].strip())]


def extract_relations(content: str) -> list[dict[str, str]]:
    """提取 Relations 区块 [^类型::目标]

    格式：[^类型::目标]
    示例：[^相关::另一篇笔记], [^引用::论文标题]

    Returns:
        关系列表，每项包含 type 和 target
    """
    pattern = r"\[\^([^:]+)::([^\]]+)\]"
    matches = re.findall(pattern, content)

    return [{"type": rt.strip(), "target": tgt.strip()} for rt, tgt in matches]


def parse_obsidian_note(file_path: str, vault_path: str) -> ObsidianNote | None:
    """解析单个 Obsidian Note 文件

    Args:
        file_path: 文件绝对路径
        vault_path: Vault 根目录

    Returns:
        ObsidianNote 对象，或 None 如果解析失败
    """
    path = Path(file_path)
    if not path.exists() or path.suffix != ".md":
        return None

    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        logger.warning("Failed to read {}: {}", file_path, e)
        return None

    # 解析 frontmatter
    frontmatter, body = parse_frontmatter(content)

    # 提取 wiki links（从 body 提取）
    wiki_links = extract_wiki_links(body)

    # 提取 relations
    relations = extract_relations(body)

    # 计算文件 hash (from already-read content to avoid double read)
    file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]

    # 获取文件修改时间
    mtime = path.stat().st_mtime

    # 计算相对路径（使用正斜杠）
    relative_path = str(path.relative_to(vault_path)).replace("\\", "/")

    return ObsidianNote(
        file_path=file_path,
        vault_path=vault_path,
        relative_path=relative_path,
        content=content,
        frontmatter=frontmatter,
        body=body,
        wiki_links=wiki_links,
        relations=relations,
        mtime=mtime,
        file_hash=file_hash,
    )


class ObsidianVaultScanner:
    """Obsidian Vault L0 扫描器"""

    def __init__(
        self,
        vault_path: str,
        exclude_patterns: list[str] | None = None,
        include_patterns: list[str] | None = None,
    ) -> None:
        self.vault_path = Path(vault_path)
        self.exclude_patterns = exclude_patterns or [".obsidian/**", ".git/**", "*.attachment/**"]
        self.include_patterns = include_patterns

    def _should_include(self, relative_path: str) -> bool:
        """检查文件是否应该被包含"""
        import fnmatch

        # 检查排除模式
        for pattern in self.exclude_patterns:
            first_part = relative_path.split("/")[0]
            suffix = pattern.removesuffix("/**")
            if fnmatch.fnmatch(relative_path, pattern) or fnmatch.fnmatch(first_part, suffix):
                return False

        # 如果有包含模式，检查是否匹配
        if self.include_patterns:
            for pattern in self.include_patterns:
                first_part = relative_path.split("/")[0]
                suffix = pattern.removesuffix("/**")
                if fnmatch.fnmatch(relative_path, pattern) or fnmatch.fnmatch(first_part, suffix):
                    return True
            return False

        return True

    def scan(self) -> list[ObsidianNote]:
        """扫描 Vault 中的所有 markdown 文件

        Returns:
            ObsidianNote 列表
        """
        notes = []

        for md_file in self.vault_path.rglob("*.md"):
            relative_path = str(md_file.relative_to(self.vault_path)).replace("\\", "/")

            # 检查是否应该包含
            if not self._should_include(relative_path):
                continue

            note = parse_obsidian_note(str(md_file), str(self.vault_path))
            if note:
                notes.append(note)

        return notes

    def scan_with_incremental(
        self,
        last_hashes: dict[str, str],
    ) -> tuple[list[ObsidianNote], dict[str, str]]:
        """增量扫描

        Args:
            last_hashes: 上次扫描的文件 hash 映射 {relative_path: hash}

        Returns:
            (新增或修改的 notes, 当前所有文件 hash 映射)
        """
        all_notes = self.scan()
        current_hashes = {n.relative_path: n.file_hash for n in all_notes}

        # 筛选新增或修改的文件
        changed_notes = []
        for note in all_notes:
            last_hash = last_hashes.get(note.relative_path)
            if last_hash != note.file_hash:
                changed_notes.append(note)

        return changed_notes, current_hashes


def convert_note_to_evidence(note: ObsidianNote) -> Evidence:
    """将 ObsidianNote 转换为 Evidence

    Args:
        note: 解析后的 ObsidianNote

    Returns:
        Evidence 对象
    """
    # 构建 metadata
    metadata = {
        "vault_path": note.vault_path,
        "relative_path": note.relative_path,
        "file_hash": note.file_hash,
        "mtime": note.mtime,
        "frontmatter": note.frontmatter,
        "wiki_links": note.wiki_links,
        "relations": note.relations,
        "has_frontmatter": bool(note.frontmatter),
        "wiki_link_count": len(note.wiki_links),
        "relation_count": len(note.relations),
    }

    # 构建 source
    source = f"obsidian:{note.relative_path}"

    evidence = new_evidence(
        content=note.content,
        source=source,
        captured_at=str(note.frontmatter.get("created", "")),
        ingested_at=None,
        type="obsidian",
        metadata_json=metadata,
    )

    return evidence


class ObsidianIngestAdapter:
    """Obsidian Vault Ingest 适配器"""

    def __init__(
        self,
        vault_path: str | None = None,
        exclude_patterns: list[str] | None = None,
        include_patterns: list[str] | None = None,
    ) -> None:
        """初始化适配器

        Args:
            vault_path: Vault 根目录，默认从环境变量读取
            exclude_patterns: 排除模式列表
            include_patterns: 包含模式列表（可选，限制扫描范围）
        """
        # 从环境变量读取 Vault 路径
        self.vault_path = vault_path or os.getenv("OPENETERNAL_OBSIDIAN_VAULT_PATH")
        if not self.vault_path:
            raise ValueError("Vault path not provided and OPENETERNAL_OBSIDIAN_VAULT_PATH not set")

        # 读取环境变量配置
        if exclude_patterns is None:
            env_exclude = os.getenv("OPENETERNAL_OBSIDIAN_EXCLUDE_PATTERNS", "")
            self.exclude_patterns = [p.strip() for p in env_exclude.split(",") if p.strip()] or [
                ".obsidian/**"
            ]
        else:
            self.exclude_patterns = exclude_patterns

        if include_patterns is None:
            env_include = os.getenv("OPENETERNAL_OBSIDIAN_INCLUDE_PATTERNS", "")
            self.include_patterns = [p.strip() for p in env_include.split(",") if p.strip()] or None
        else:
            self.include_patterns = include_patterns

        self.scanner = ObsidianVaultScanner(
            vault_path=self.vault_path,
            exclude_patterns=self.exclude_patterns,
            include_patterns=self.include_patterns,
        )

    def ingest(self) -> list[Evidence]:
        """扫描并转换所有 notes 为 Evidence

        Returns:
            Evidence 列表
        """
        notes = self.scanner.scan()
        return [convert_note_to_evidence(n) for n in notes]

    def get_stats(self) -> dict[str, Any]:
        """获取 Vault 统计信息"""
        notes = self.scanner.scan()

        total_files = len(notes)
        total_links = sum(len(n.wiki_links) for n in notes)
        total_relations = sum(len(n.relations) for n in notes)
        files_with_frontmatter = sum(1 for n in notes if n.frontmatter)

        return {
            "vault_path": self.vault_path,
            "total_files": total_files,
            "total_wiki_links": total_links,
            "total_relations": total_relations,
            "files_with_frontmatter": files_with_frontmatter,
            "exclude_patterns": self.exclude_patterns,
            "include_patterns": self.include_patterns,
        }
