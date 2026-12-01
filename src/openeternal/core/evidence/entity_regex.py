"""Entity Regex Pre-Extractor — 零 LLM 实体提及检测

从 evidence 内容和 metadata 中 regex 提取实体提及，
注入 metadata 以提升 LLM extraction 的 entity_key canonicalization 准确率。

设计参考：gbrain 零 LLM 图谱提取模式（regex 匹配 wikilinks/frontmatter）。
本模块不替代 LLM extraction，仅作为预处理层。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# --- Patterns ---

# Obsidian wikilinks: [[target|alias]] or [[target]]
# We capture the full target before any | alias separator.
_WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")

# @-mentions: @person:xxx or @person/xxx (ASCII-only slugs)
_AT_PERSON_RE = re.compile(r"@person[:/]([a-zA-Z0-9_\-]+)")

# Chinese kinship terms — two patterns to avoid greedy single-char suffix issues.
# Pattern 1: name + two-char suffix (张老师, 李先生, 王阿姨)
_KINSHIP_WITH_NAME_RE = re.compile(
    r"([一-鿿]{1,6})(老师|同学|先生|女士|阿姨|爷爷|奶奶|外公|外婆|姥爷|姥姥)",
)
# Pattern 2: standalone two-char kinship words (妈妈, 爸爸, 哥哥, 姐姐, etc.)
_KINSHIP_STANDALONE_RE = re.compile(
    r"(?:^|[^一-鿿])(妈妈|爸爸|哥哥|姐姐|弟弟|妹妹|叔叔|婶婶|舅舅|姑姑|姨妈|爷爷|奶奶|外公|外婆|姥爷|姥姥)",
)

# Namespace prefixes that map to person: entity keys
_PERSON_NAMESPACE_PREFIXES = ("person:", "person/", "people/", "people:")


@dataclass(frozen=True)
class DetectedEntities:
    """Regex 检测到的实体提及结果"""

    # Canonical person:* keys detected (deduplicated, sorted)
    people: tuple[str, ...] = ()
    # Topic mentions detected (deduplicated, sorted)
    topics: tuple[str, ...] = ()
    # All raw text mentions for debugging / auditing
    raw_mentions: tuple[str, ...] = ()


def _normalize_person_key(raw: str) -> str | None:
    """Normalize a raw person reference to canonical person:xxx key.

    Returns None if the raw string doesn't look like a person reference.
    """
    raw = raw.strip()
    if not raw:
        return None

    # Direct person: or person/ prefix
    for prefix in _PERSON_NAMESPACE_PREFIXES:
        if raw.startswith(prefix):
            slug = raw[len(prefix) :].strip()
            if slug:
                return f"person:{slug}"
            return None

    return None


def _extract_people_from_wikilinks(content: str) -> list[str]:
    """Extract person:* keys from wikilinks in content.

    Handles:
    - [[person:alice]] → person:alice
    - [[people/alice]] → person:alice
    - [[Note Title]] → ignored (no person namespace)
    """
    people: list[str] = []
    for match in _WIKILINK_RE.finditer(content):
        target = match.group(1).strip()
        key = _normalize_person_key(target)
        if key is not None:
            people.append(key)
    return people


def _extract_people_from_at_mentions(content: str) -> list[str]:
    """Extract person:* keys from @person:xxx mentions."""
    people: list[str] = []
    for match in _AT_PERSON_RE.finditer(content):
        slug = match.group(1).strip()
        if slug:
            people.append(f"person:{slug}")
    return people


def _extract_people_from_kinship(content: str) -> list[str]:
    """Extract person:* keys from Chinese kinship term patterns.

    Two modes:
    - name + suffix: "张老师" → person:张老师
    - standalone: "妈妈说..." → person:妈妈
    """
    people: list[str] = []
    # Pattern 1: name + two-char suffix
    for match in _KINSHIP_WITH_NAME_RE.finditer(content):
        name = match.group(1).strip()
        suffix = match.group(2).strip()
        if name and suffix:
            people.append(f"person:{name}{suffix}")
    # Pattern 2: standalone two-char kinship words
    for match in _KINSHIP_STANDALONE_RE.finditer(content):
        term = match.group(1).strip()
        if term:
            people.append(f"person:{term}")
    return people


def _extract_people_from_metadata(metadata: dict[str, Any]) -> list[str]:
    """Extract person:* keys from metadata fields.

    Checks:
    - metadata["people"] list
    - metadata["frontmatter"]["people"] / metadata["frontmatter"]["person"]
    - metadata["frontmatter"]["tags"] containing person:* entries
    """
    people: list[str] = []

    # Direct people field
    direct = metadata.get("people")
    if isinstance(direct, list):
        for item in direct:
            if isinstance(item, str) and item.startswith("person:"):
                people.append(item)

    # Frontmatter people/person fields
    frontmatter = metadata.get("frontmatter")
    if isinstance(frontmatter, dict):
        for field_name in ("people", "person"):
            fm_people = frontmatter.get(field_name)
            if isinstance(fm_people, list):
                for item in fm_people:
                    if isinstance(item, str):
                        key = _normalize_person_key(item)
                        if key is not None:
                            people.append(key)
            elif isinstance(fm_people, str):
                key = _normalize_person_key(fm_people)
                if key is not None:
                    people.append(key)

        # Tags containing person:* entries
        tags = frontmatter.get("tags")
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str) and tag.startswith("person:"):
                    people.append(tag)

    return people


def _extract_topics_from_wikilinks(content: str) -> list[str]:
    """Extract topic-like wikilinks (non-person, non-namespace).

    Bare [[Topic Name]] links that don't have a person: or people/ prefix
    are treated as topic references.
    """
    topics: list[str] = []
    for match in _WIKILINK_RE.finditer(content):
        target = match.group(1).strip()
        # Skip person namespaced links
        if _normalize_person_key(target) is not None:
            continue
        # Skip paths (Folder/Note) — these are note links, not topic references
        if "/" in target or "\\" in target:
            continue
        if target:
            topics.append(target)
    return topics


def detect_entities(
    content: str,
    metadata: dict[str, Any] | None = None,
) -> DetectedEntities:
    """Detect entity mentions from evidence content and metadata.

    Args:
        content: Evidence text content
        metadata: Evidence metadata dict (optional)

    Returns:
        DetectedEntities with deduplicated people, topics, and raw mentions.
    """
    metadata = metadata or {}

    # Collect all person mentions from various sources
    all_people: list[str] = []
    all_people.extend(_extract_people_from_wikilinks(content))
    all_people.extend(_extract_people_from_at_mentions(content))
    all_people.extend(_extract_people_from_kinship(content))
    all_people.extend(_extract_people_from_metadata(metadata))

    # Topics from wikilinks
    topics = _extract_topics_from_wikilinks(content)

    # Deduplicate while preserving order
    unique_people = list(dict.fromkeys(all_people))
    unique_topics = list(dict.fromkeys(topics))

    # Raw mentions for debugging
    raw: list[str] = []
    for match in _WIKILINK_RE.finditer(content):
        raw.append(f"wiki:{match.group(1).strip()}")
    for match in _AT_PERSON_RE.finditer(content):
        raw.append(f"at:person:{match.group(1).strip()}")
    for match in _KINSHIP_WITH_NAME_RE.finditer(content):
        raw.append(f"kinship:{match.group(0)}")
    for match in _KINSHIP_STANDALONE_RE.finditer(content):
        raw.append(f"kinship:{match.group(1)}")

    return DetectedEntities(
        people=tuple(sorted(unique_people)),
        topics=tuple(sorted(unique_topics)),
        raw_mentions=tuple(raw),
    )


def enrich_metadata(
    metadata: dict[str, Any],
    detected: DetectedEntities,
) -> dict[str, Any]:
    """Enrich evidence metadata with detected entity mentions.

    Returns a new dict; does not mutate the original.
    Only adds fields if entities were detected.
    """
    if not detected.people and not detected.topics:
        return metadata

    enriched = dict(metadata)

    # Merge detected people into existing people list
    existing_people = enriched.get("people")
    if isinstance(existing_people, list):
        merged = list(existing_people)
        for p in detected.people:
            if p not in merged:
                merged.append(p)
        enriched["people"] = merged
    elif detected.people:
        enriched["people"] = list(detected.people)

    # Add detected topics if any
    if detected.topics:
        enriched["detected_topics"] = list(detected.topics)

    return enriched
