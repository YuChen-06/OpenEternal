"""Obsidian Vault 适配器

L0 零依赖扫描，支持 frontmatter、wiki links、Relations 提取。
"""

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

__all__ = [
    "ObsidianIngestAdapter",
    "ObsidianNote",
    "ObsidianVaultScanner",
    "convert_note_to_evidence",
    "extract_relations",
    "extract_wiki_links",
    "parse_frontmatter",
    "parse_obsidian_note",
]
