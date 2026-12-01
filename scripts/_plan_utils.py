"""Shared utilities for governance check scripts."""

from __future__ import annotations

SECTIONS = ("active", "future", "research", "done")


def parse_machine_readable_index(text: str) -> dict[str, list[str]]:
    """Parse the plans/README.md machine-readable index into section -> entries."""
    sections: dict[str, list[str]] = {name: [] for name in SECTIONS}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("## "):
            current = None
        if line.startswith("### "):
            heading = line[4:].strip()
            current = heading if heading in sections else None
            continue
        if current and line.startswith("- "):
            sections[current].append(line[2:].strip())
    return sections
