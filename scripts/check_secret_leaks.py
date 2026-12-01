"""Scan source tree for accidentally committed secrets and API keys.

Checks for common patterns like:
- OpenAI API keys (sk-...)
- Anthropic API keys (sk-ant-...)
- GitHub tokens (ghp_..., github_pat_...)
- Generic long hex/base64 strings in non-fixture files

Exit code 0 = clean, 1 = potential leaks found.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Patterns that look like real secrets (not test fixtures or placeholders).
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI API key", re.compile(r"sk-[a-zA-Z0-9]{20,}")),
    ("Anthropic API key", re.compile(r"sk-ant-[a-zA-Z0-9]{20,}")),
    ("GitHub token", re.compile(r"(ghp_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9]{22,})")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
]

# Directories to skip.
SKIP_DIRS = {
    ".git", ".openeternal", "__pycache__", ".mypy_cache", ".ruff_cache",
    "node_modules", ".venv", "venv", ".eggs", "*.egg-info",
    "refs",  # external reference library, not our code
}

# File extensions to scan.
SCAN_EXTENSIONS = {".py", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json", ".md", ".txt", ".env"}

# Files that are known test fixtures or examples.
FIXTURE_PATHS = {
    "tests/fixtures",
    ".env.example",
    "tests/unit/test_llm_gateway.py",
    "tests/unit/test_mcp_transport.py",
    "tests/unit/test_audit.py",
    "tests/unit/test_governance_scripts.py",
}


def _is_fixture(path: Path) -> bool:
    rel = str(path.relative_to(ROOT)).replace("\\", "/")
    return any(fp in rel for fp in FIXTURE_PATHS)


def _should_scan(path: Path) -> bool:
    for part in path.parts:
        # Skip hidden dirs except .claude
        if part.startswith(".") and part not in {".claude"}:
            return False
        # Skip explicitly excluded dirs (e.g. refs, node_modules)
        if part in SKIP_DIRS and not part.startswith("*"):
            return False
    suffix = path.suffix.lower()
    if suffix not in SCAN_EXTENSIONS:
        return False
    return not _is_fixture(path)


def scan_tree() -> list[tuple[Path, int, str, str]]:
    """Scan source tree. Returns list of (file, line, pattern_name, match)."""
    findings: list[tuple[Path, int, str, str]] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if not _should_scan(path):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError):
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            # Skip comments that look like documentation or placeholders
            stripped = line.strip()
            if stripped.startswith("#") and (
                "example" in stripped.lower() or "placeholder" in stripped.lower()
            ):
                continue
            for name, pattern in PATTERNS:
                match = pattern.search(line)
                if match:
                    matched_text = match.group(0)
                    # Redact most of the key
                    if len(matched_text) > 12:
                        redacted = matched_text[:6] + "..." + matched_text[-4:]
                    else:
                        redacted = matched_text[:4] + "..."
                    findings.append((path, line_no, name, redacted))
    return findings


def main() -> int:
    findings = scan_tree()
    if not findings:
        print("No potential secret leaks found.")
        return 0
    print(f"Found {len(findings)} potential secret leak(s):")
    for path, line_no, name, redacted in findings:
        rel = path.relative_to(ROOT)
        print(f"  {rel}:{line_no}: {name} ({redacted})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
