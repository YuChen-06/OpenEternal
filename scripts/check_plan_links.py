#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _plan_utils import SECTIONS, parse_machine_readable_index

ROOT = Path(__file__).resolve().parents[1]
PLANS = ROOT / "plans"
README = PLANS / "README.md"
ROADMAP = PLANS / "MASTER-ROADMAP.md"
ACTIVE_REQUIRED_HEADINGS = (
    "## 背景 / 问题定义",
    "## 目标",
    "## 非目标",
    "## 已知约束",
    "## 风险点",
    "## 方案候选及取舍",
    "## 最终方案",
    "## 影响范围",
    "## 验证方案",
    "## DoD",
)
ACTIVE_REFS_HEADING = "## refs/ 同域查阅结论"
PATH_PATTERN = re.compile(
    r"(?:active|future|research|done)/[A-Za-z0-9][A-Za-z0-9._-]*\.md|PLAN-MVP\.md|MASTER-ROADMAP\.md"
)
STATUS_LINE_PATTERN = re.compile(r"^>\s*状态：([^\n]+)$", re.MULTILINE)
REF_PATH_PATTERN = re.compile(r"`refs/[^`\n]+`")


def list_plan_files(root: Path, section: str) -> set[str]:
    base = root / "plans" / section
    if not base.exists():
        return set()
    return {
        f"{section}/{path.name}"
        for path in base.iterdir()
        if path.is_file() and path.suffix == ".md" and path.name != "README.md"
    }


def extract_plan_refs(text: str) -> set[str]:
    return set(PATH_PATTERN.findall(text))


def _section_has_content(text: str, heading: str) -> bool:
    """Return True if the section under *heading* has non-whitespace content."""
    idx = text.find(heading)
    if idx < 0:
        return False
    body = text[idx + len(heading):]
    next_heading = re.search(r"^## ", body, re.MULTILINE)
    if next_heading:
        body = body[: next_heading.start()]
    return bool(body.strip())


def check_done_plan_semantics(root: Path, indexed_done: set[str]) -> list[str]:
    problems: list[str] = []
    for relative_path in sorted(indexed_done):
        path = root / "plans" / relative_path
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if "## DoD" not in text:
            problems.append(f"{relative_path}: done plan missing DoD section")
        status_match = STATUS_LINE_PATTERN.search(text)
        if status_match and "done" not in status_match.group(1):
            problems.append(f"{relative_path}: done plan status marker must declare done")
        if status_match and "## 执行记录" not in text:
            problems.append(f"{relative_path}: done plan missing execution log section")
        elif "## 执行记录" in text and not _section_has_content(text, "## 执行记录"):
            problems.append(f"{relative_path}: done plan execution log is empty")
    return problems


def check_active_plan_semantics(root: Path, indexed_active: list[str]) -> list[str]:
    problems: list[str] = []
    if len(indexed_active) == 0:
        return problems
    if len(indexed_active) != 1:
        problems.append(
            f"active: expected zero or one active plan entry, got {len(indexed_active)}"
        )
        return problems

    relative_path = indexed_active[0]
    path = root / "plans" / relative_path
    if not path.exists():
        return problems

    text = path.read_text(encoding="utf-8")
    status_match = STATUS_LINE_PATTERN.search(text)
    if not status_match or "active" not in status_match.group(1):
        problems.append(f"{relative_path}: active plan status marker must declare active")

    missing_headings = [heading for heading in ACTIVE_REQUIRED_HEADINGS if heading not in text]
    if missing_headings:
        problems.append(
            f"{relative_path}: active plan missing required sections: {missing_headings}"
        )

    if ACTIVE_REFS_HEADING not in text:
        problems.append(f"{relative_path}: active plan missing refs provenance section")
        return problems

    if not _has_valid_refs_provenance(text):
        problems.append(
            f"{relative_path}: active plan refs provenance must record either "
            "consulted `refs/` paths with `采纳：` / `拒绝：`, or the explicit "
            "phrase `已检索但无同域参考`"
        )
    return problems


def _has_valid_refs_provenance(text: str) -> bool:
    if "已检索但无同域参考" in text:
        return True

    has_refs_path = bool(REF_PATH_PATTERN.search(text))
    return has_refs_path and "采纳：" in text and "拒绝：" in text


def check_plan_links(root: Path) -> list[str]:
    problems: list[str] = []

    readme_text = (root / README.relative_to(ROOT)).read_text(encoding="utf-8")
    roadmap_text = (root / ROADMAP.relative_to(ROOT)).read_text(encoding="utf-8")

    indexed = parse_machine_readable_index(readme_text)
    duplicates: dict[str, set[str]] = {}

    for section in SECTIONS:
        listed = indexed.get(section, [])
        invalid_prefixes = [path for path in listed if not path.startswith(f"{section}/")]
        if invalid_prefixes:
            problems.append(
                f"{section}: invalid prefixes in README index: {sorted(invalid_prefixes)}"
            )
        if len(listed) != len(set(listed)):
            problems.append(f"{section}: duplicate entries in README index")
        for path in listed:
            duplicates.setdefault(path, set()).add(section)

        actual = list_plan_files(root, section)
        listed_set = set(listed)
        missing = sorted(listed_set - actual)
        unlisted = sorted(actual - listed_set)
        if missing:
            problems.append(f"{section}: listed but missing on disk: {missing}")
        if unlisted:
            problems.append(f"{section}: present on disk but unlisted: {unlisted}")

    cross_section = {path: sections for path, sections in duplicates.items() if len(sections) > 1}
    if cross_section:
        rendered = {path: sorted(sections) for path, sections in cross_section.items()}
        problems.append(f"README index contains cross-section duplicates: {rendered}")

    roadmap_refs = extract_plan_refs(roadmap_text)
    readme_refs = {path for section in SECTIONS for path in indexed[section]}
    missing_roadmap = sorted(
        path
        for path in roadmap_refs
        if path not in {"PLAN-MVP.md", "MASTER-ROADMAP.md"} and not (PLANS / path).exists()
    )
    if missing_roadmap:
        problems.append(f"Roadmap references missing files: {missing_roadmap}")

    orphaned_roadmap = sorted(
        path
        for path in roadmap_refs
        if path.startswith(("active/", "future/", "research/", "done/")) and path not in readme_refs
    )
    if orphaned_roadmap:
        problems.append(f"Roadmap references not indexed in plans/README.md: {orphaned_roadmap}")

    problems.extend(check_active_plan_semantics(root, indexed["active"]))
    problems.extend(check_done_plan_semantics(root, set(indexed["done"])))

    return problems


def main() -> int:
    if not PLANS.exists():
        # plans/ is a local, gitignored dev surface; absent in a clean clone.
        print("[skip] plans/ not present (local dev docs); plan-links not applicable")
        return 0
    problems = check_plan_links(ROOT)
    if problems:
        print("\n".join(problems))
        return 1

    print("plans index OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
