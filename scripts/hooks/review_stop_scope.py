#!/usr/bin/env python3
from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE_THRESHOLD = 12
KEYWORD_THRESHOLD = 3
EXCLUDED_PREFIXES = ("docs/", "plans/", "tests/", ".claude/")
KEYWORD_PATTERN = re.compile(
    r"\b(legacy|fallback|compat(?:ibility)?|workaround)\b",
    re.IGNORECASE,
)


def run_git_command(args: list[str]) -> str | None:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def count_changed_paths(status_text: str) -> int:
    return sum(1 for line in status_text.splitlines() if line.strip())


def collect_keyword_hits(diff_text: str) -> Counter[str]:
    hits: Counter[str] = Counter()
    current_path: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            if line == "+++ /dev/null":
                current_path = None
                continue
            current_path = line.removeprefix("+++ b/")
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        if current_path and current_path.startswith(EXCLUDED_PREFIXES):
            continue
        for match in KEYWORD_PATTERN.findall(line):
            hits[match.lower()] += 1
    return hits


def build_advisories(changed_paths: int, keyword_hits: Counter[str]) -> list[str]:
    advisories: list[str] = []
    if changed_paths > FILE_THRESHOLD:
        advisories.append(
            "[stop-review] changed paths "
            f"{changed_paths} exceed advisory threshold {FILE_THRESHOLD}; "
            "consider splitting the slice before continuing."
        )

    total_hits = sum(keyword_hits.values())
    if total_hits >= KEYWORD_THRESHOLD:
        rendered_hits = ", ".join(
            f"{keyword}={count}" for keyword, count in sorted(keyword_hits.items())
        )
        advisories.append(
            "[stop-review] compatibility smell keywords in added lines: "
            f"{rendered_hits}; re-check whether this adds avoidable compatibility "
            "layers or workaround debt."
        )
    return advisories


def main() -> int:
    status_text = run_git_command(["status", "--porcelain"])
    diff_text = run_git_command(["diff", "--unified=0", "--no-color"])

    if status_text is None or diff_text is None:
        print("[stop-review] advisory skipped: unable to inspect current git worktree.")
        return 0

    advisories = build_advisories(
        count_changed_paths(status_text),
        collect_keyword_hits(diff_text),
    )
    if advisories:
        print("[stop-review] advisory only; no blocking action taken.")
        for advisory in advisories:
            print(advisory)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
