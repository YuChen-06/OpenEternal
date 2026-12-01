"""Obsidian Vault 适配器单元测试"""

from __future__ import annotations

from pathlib import Path

import pytest

from openeternal.adapters.obsidian.indexer import (
    ObsidianIngestAdapter,
    ObsidianNote,
    ObsidianVaultScanner,
    convert_note_to_evidence,
    extract_relations,
    extract_wiki_links,
    parse_frontmatter,
    parse_obsidian_note,
)


@pytest.fixture(autouse=True)
def clear_obsidian_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """隔离 .env 自动加载带来的 Obsidian 配置污染，保持单测可重复。"""
    for key in (
        "OPENETERNAL_OBSIDIAN_VAULT_PATH",
        "OPENETERNAL_OBSIDIAN_EXCLUDE_PATTERNS",
        "OPENETERNAL_OBSIDIAN_INCLUDE_PATTERNS",
    ):
        monkeypatch.delenv(key, raising=False)


class TestParseFrontmatter:
    """测试 frontmatter 解析"""

    def test_with_frontmatter(self) -> None:
        content = """---
title: 测试笔记
tags: [ai, research]
created: 2024-01-01
---

这是正文内容。
"""
        fm, body = parse_frontmatter(content)
        assert fm["title"] == "测试笔记"
        assert fm["tags"] == ["ai", "research"]
        # YAML 自动解析日期为 date 对象
        from datetime import date

        assert fm["created"] == date(2024, 1, 1)
        assert body.strip() == "这是正文内容。"

    def test_without_frontmatter(self) -> None:
        content = "这是没有 frontmatter 的笔记。"
        fm, body = parse_frontmatter(content)
        assert fm == {}
        assert body == content

    def test_empty_frontmatter(self) -> None:
        content = """---
---

正文在这里。
"""
        fm, body = parse_frontmatter(content)
        assert fm == {}
        # body 包含 frontmatter 分隔符后的内容
        assert "正文在这里。" in body

    def test_invalid_yaml(self) -> None:
        content = """---
title: [unclosed
---

正文。
"""
        fm, body = parse_frontmatter(content)
        assert "_parse_error" in fm
        assert body.strip() == "正文。"


class TestExtractWikiLinks:
    """测试 wiki links 提取"""

    def test_simple_link(self) -> None:
        content = "这是一个 [[测试笔记]] 的链接。"
        links = extract_wiki_links(content)
        assert links == ["测试笔记"]

    def test_link_with_alias(self) -> None:
        content = "请看 [[测试笔记|显示文本]] 这里。"
        links = extract_wiki_links(content)
        assert links == ["测试笔记"]

    def test_multiple_links(self) -> None:
        content = "[[笔记一]] 和 [[笔记二]] 都在这里。"
        links = extract_wiki_links(content)
        assert links == ["笔记一", "笔记二"]

    def test_path_link(self) -> None:
        content = "[[Folder/Note Title]] 在子目录中。"
        links = extract_wiki_links(content)
        assert links == ["Folder/Note Title"]

    def test_no_links(self) -> None:
        content = "这里没有链接。"
        links = extract_wiki_links(content)
        assert links == []


class TestExtractRelations:
    """测试 Relations 区块提取"""

    def test_simple_relation(self) -> None:
        content = "这是一个 [^相关::另一篇笔记] 的关系。"
        relations = extract_relations(content)
        assert relations == [{"type": "相关", "target": "另一篇笔记"}]

    def test_multiple_relations(self) -> None:
        content = "[^引用::论文一] 和 [^引用::论文二]"
        relations = extract_relations(content)
        assert len(relations) == 2
        assert relations[0] == {"type": "引用", "target": "论文一"}
        assert relations[1] == {"type": "引用", "target": "论文二"}

    def test_no_relations(self) -> None:
        content = "没有关系区块。"
        relations = extract_relations(content)
        assert relations == []


class TestParseObsidianNote:
    """测试 Obsidian Note 解析"""

    def test_parse_complete_note(self, tmp_path: Path) -> None:
        # 创建临时测试文件
        note_file = tmp_path / "test_note.md"
        note_content = """---
title: 测试笔记
tags: [ai]
---

这是 [[相关笔记]] 的正文。
包含 [^引用::某篇论文] 的关系。
"""
        note_file.write_text(note_content, encoding="utf-8")

        note = parse_obsidian_note(str(note_file), str(tmp_path))
        assert note is not None
        assert note.relative_path == "test_note.md"
        assert note.frontmatter == {"title": "测试笔记", "tags": ["ai"]}
        assert "相关笔记" in note.wiki_links
        assert len(note.relations) == 1
        assert note.relations[0]["type"] == "引用"

    def test_parse_nonexistent_file(self) -> None:
        note = parse_obsidian_note("/path/to/nonexistent.md", "/path")
        assert note is None

    def test_parse_non_md_file(self, tmp_path: Path) -> None:
        txt_file = tmp_path / "test.txt"
        txt_file.write_text("内容")
        note = parse_obsidian_note(str(txt_file), str(tmp_path))
        assert note is None


class TestObsidianVaultScanner:
    """测试 Vault 扫描器"""

    @pytest.fixture
    def mock_vault(self, tmp_path: Path) -> Path:
        """创建模拟 Vault 结构"""
        # 创建 .obsidian 配置目录
        (tmp_path / ".obsidian").mkdir()
        (tmp_path / ".obsidian" / "app.json").write_text("{}")

        # 创建笔记文件
        (tmp_path / "笔记一.md").write_text("# 笔记一\n内容", encoding="utf-8")
        (tmp_path / "笔记二.md").write_text("# 笔记二\n内容", encoding="utf-8")

        # 创建子目录笔记
        subdir = tmp_path / "Folder"
        subdir.mkdir()
        (subdir / "子笔记.md").write_text("# 子笔记", encoding="utf-8")

        # 创建非 md 文件
        (tmp_path / "ignore.txt").write_text("文本")

        return tmp_path

    def test_scan_all_notes(self, mock_vault: Path) -> None:
        scanner = ObsidianVaultScanner(str(mock_vault))
        notes = scanner.scan()

        # 应该找到 3 个 md 文件
        assert len(notes) == 3
        relative_paths = [n.relative_path for n in notes]
        assert "笔记一.md" in relative_paths
        assert "笔记二.md" in relative_paths
        assert "Folder/子笔记.md" in relative_paths

    def test_exclude_config_directory(self, mock_vault: Path) -> None:
        scanner = ObsidianVaultScanner(str(mock_vault))
        notes = scanner.scan()

        # 不应该包含 .obsidian 目录下的文件
        assert not any(n.relative_path.startswith(".obsidian") for n in notes)

    def test_include_patterns(self, mock_vault: Path) -> None:
        scanner = ObsidianVaultScanner(
            str(mock_vault),
            include_patterns=["Folder/**"],
        )
        notes = scanner.scan()

        # 只应该找到 Folder 下的文件
        assert len(notes) == 1
        assert notes[0].relative_path == "Folder/子笔记.md"

    def test_incremental_scan(self, mock_vault: Path) -> None:
        scanner = ObsidianVaultScanner(str(mock_vault))

        # 第一次扫描
        notes1, hashes1 = scanner.scan_with_incremental({})
        assert len(notes1) == 3

        # 第二次扫描（无变化）
        notes2, hashes2 = scanner.scan_with_incremental(hashes1)
        assert len(notes2) == 0  # 没有变化
        assert hashes1 == hashes2


class TestConvertNoteToEvidence:
    """测试 Note 到 Evidence 转换"""

    def test_basic_conversion(self) -> None:
        note = ObsidianNote(
            file_path="/vault/test.md",
            vault_path="/vault",
            relative_path="test.md",
            content="# Test\nContent",
            frontmatter={"title": "Test Note"},
            body="Content",
            wiki_links=["Other"],
            relations=[{"type": "引用", "target": "Source"}],
            mtime=1234567890.0,
            file_hash="abc123",
        )

        evidence = convert_note_to_evidence(note)

        assert evidence.source == "obsidian:test.md"
        assert evidence.type == "obsidian"
        assert "vault_path" in evidence.metadata_json


class TestObsidianIngestAdapter:
    """测试 Obsidian Ingest 适配器"""

    def test_adapter_requires_vault_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 清空环境变量
        monkeypatch.delenv("OPENETERNAL_OBSIDIAN_VAULT_PATH", raising=False)

        with pytest.raises(ValueError, match="Vault path not provided"):
            ObsidianIngestAdapter()

    def test_adapter_with_env_path(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # 创建测试 vault
        (tmp_path / "note.md").write_text("内容", encoding="utf-8")

        monkeypatch.setenv("OPENETERNAL_OBSIDIAN_VAULT_PATH", str(tmp_path))

        adapter = ObsidianIngestAdapter()
        assert adapter.vault_path == str(tmp_path)

        evidence_list = adapter.ingest()
        assert len(evidence_list) == 1

    def test_adapter_with_explicit_path(self, tmp_path: Path) -> None:
        # 创建测试 vault
        (tmp_path / "note.md").write_text("内容", encoding="utf-8")

        adapter = ObsidianIngestAdapter(vault_path=str(tmp_path))
        evidence_list = adapter.ingest()
        assert len(evidence_list) == 1

    def test_get_stats(self, tmp_path: Path) -> None:
        # 创建带 frontmatter 和 links 的测试文件
        content = """---
title: Test
---

[[Link1]] [[Link2]]
[^引用::Source]
"""
        (tmp_path / "note.md").write_text(content, encoding="utf-8")

        adapter = ObsidianIngestAdapter(vault_path=str(tmp_path))
        stats = adapter.get_stats()

        assert stats["total_files"] == 1
        assert stats["total_wiki_links"] == 2
        assert stats["total_relations"] == 1
        assert stats["files_with_frontmatter"] == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
