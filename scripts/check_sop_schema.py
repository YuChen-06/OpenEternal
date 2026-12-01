#!/usr/bin/env python3
"""Validate SOP documents in docs/sops/ against the schema definition.

Checks:
- YAML frontmatter exists and parses
- Required fields present with correct types
- sop_id matches filename
- documentation_ref / contract_ref paths exist on disk

Exit 0 if all SOPs valid, exit 1 with problem list otherwise.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOPS_DIR = ROOT / "docs" / "sops"

REQUIRED_FIELDS: dict[str, str] = {
    "sop_id": "str",
    "version": "int",
    "title": "str",
    "description": "str",
    "applicable_when": "list",
    "preconditions": "list",
    "steps": "list",
}

STEP_REQUIRED_FIELDS = {"name", "command", "description"}

OPTIONAL_FIELD_TYPES: dict[str, str] = {
    "confidence": "float",
    "evidence_refs": "list",
    "last_verified_at": "str",
    "documentation_ref": "str",
    "contract_ref": "str",
}


def parse_frontmatter(text: str) -> dict[str, object] | None:
    """Parse YAML frontmatter from markdown text. Returns None if no frontmatter found.

    Handles the minimal YAML subset used in SOP files:
    - Simple key: value (strings, ints, booleans)
    - Lists of strings (- item)
    - Lists of dicts (- name: val, key: val)
    """
    match = re.match(r"^---\s*\n(.*?)---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        return None

    raw = match.group(1)
    result: dict[str, object] = {}
    current_list: list[object] | None = None
    current_dict: dict[str, object] | None = None

    for line in raw.split("\n"):
        # Top-level key: value
        kv_match = re.match(r"^(\w[\w_-]*):\s*(.*)", line)
        if kv_match and not line.startswith(" "):
            # Save previous dict item if any
            if current_dict and current_list is not None:
                current_list.append(current_dict)
                current_dict = None

            key, value = kv_match.group(1), kv_match.group(2).strip()
            if value == "" or value == "[]":
                # Could be a list or nested structure
                current_list = []
                current_dict = None
                result[key] = current_list
            else:
                # Scalar value
                result[key] = _parse_scalar(value)
                current_list = None
                current_dict = None
            continue

        # List item start: - name: value (dict in list) — must check BEFORE string match
        list_dict_match = re.match(r"^\s+-\s+(\w[\w_-]*):\s*(.*)", line)
        if list_dict_match and current_list is not None:
            # Save previous dict item
            if current_dict:
                current_list.append(current_dict)
            key = list_dict_match.group(1)
            val = _parse_scalar(list_dict_match.group(2).strip())
            current_dict = {key: val}
            continue

        # List item: - value (string in list)
        list_str_match = re.match(r'^\s+-\s+"?([^"]*)"?\s*$', line)
        if list_str_match and current_list is not None and current_dict is None:
            current_list.append(list_str_match.group(1).strip())
            continue

        # Continuation of dict item: key: value
        dict_match = re.match(r"^\s+(\w[\w_-]*):\s*(.*)", line)
        if dict_match and current_dict is not None:
            dk = dict_match.group(1)
            dv = _parse_scalar(dict_match.group(2).strip())
            current_dict[dk] = dv
            continue

    # Save last dict item
    if current_dict and current_list is not None:
        current_list.append(current_dict)

    return result


def _parse_scalar(value: str) -> str | int | float | bool:
    """Parse a YAML scalar value."""
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    if value == "true":
        return True
    if value == "false":
        return False
    if value == "null" or value == "~" or value == "":
        return ""
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def validate_sop(filepath: Path, root: Path = ROOT) -> list[str]:
    """Validate a single SOP file. Returns list of problems."""
    problems: list[str] = []
    try:
        relative = filepath.relative_to(root)
    except ValueError:
        relative = filepath
    text = filepath.read_text(encoding="utf-8")

    frontmatter = parse_frontmatter(text)
    if frontmatter is None:
        problems.append(f"{relative}: missing YAML frontmatter (--- delimiters)")
        return problems

    # Check required fields
    for field, expected_type in REQUIRED_FIELDS.items():
        if field not in frontmatter:
            problems.append(f"{relative}: missing required field '{field}'")
            continue
        value = frontmatter[field]
        if expected_type == "str" and not isinstance(value, str):
            got = type(value).__name__
            problems.append(f"{relative}: field '{field}' must be string, got {got}")
        elif expected_type == "int" and not isinstance(value, int):
            got = type(value).__name__
            problems.append(f"{relative}: field '{field}' must be int, got {got}")
        elif expected_type == "list" and not isinstance(value, list):
            problems.append(f"{relative}: field '{field}' must be list, got {type(value).__name__}")

    # Check sop_id matches filename
    if "sop_id" in frontmatter and isinstance(frontmatter["sop_id"], str):
        expected_filename = frontmatter["sop_id"] + ".md"
        if filepath.name != expected_filename:
            sid = frontmatter["sop_id"]
            problems.append(
                f"{relative}: sop_id '{sid}' does not match filename '{filepath.name}'"
            )

    # Check steps structure
    if "steps" in frontmatter and isinstance(frontmatter["steps"], list):
        for i, step in enumerate(frontmatter["steps"]):
            if not isinstance(step, dict):
                problems.append(f"{relative}: step {i} must be a dict")
                continue
            for req in STEP_REQUIRED_FIELDS:
                if req not in step:
                    problems.append(f"{relative}: step {i} missing required field '{req}'")

    # Check documentation_ref exists
    doc_ref = frontmatter.get("documentation_ref")
    if isinstance(doc_ref, str) and doc_ref:
        ref_path = ROOT / doc_ref
        if not ref_path.exists():
            problems.append(f"{relative}: documentation_ref '{doc_ref}' does not exist")

    # Check contract_ref exists
    contract_ref = frontmatter.get("contract_ref")
    if isinstance(contract_ref, str) and contract_ref:
        ref_path = ROOT / contract_ref
        if not ref_path.exists():
            problems.append(f"{relative}: contract_ref '{contract_ref}' does not exist")

    # Check optional governance metadata types
    confidence = frontmatter.get("confidence")
    if confidence is not None and not isinstance(confidence, (int, float)):
        got = type(confidence).__name__
        problems.append(f"{relative}: field 'confidence' must be float, got {got}")

    evidence_refs = frontmatter.get("evidence_refs")
    if evidence_refs is not None and not isinstance(evidence_refs, list):
        got = type(evidence_refs).__name__
        problems.append(f"{relative}: field 'evidence_refs' must be list, got {got}")

    last_verified_at = frontmatter.get("last_verified_at")
    if last_verified_at is not None and not isinstance(last_verified_at, str):
        got = type(last_verified_at).__name__
        problems.append(
            f"{relative}: field 'last_verified_at' must be string, got {got}"
        )

    return problems


def check_sop_schema() -> list[str]:
    """Validate all SOP files. Returns list of problems."""
    if not SOPS_DIR.exists():
        return [f"SOP directory not found: {SOPS_DIR.relative_to(ROOT)}"]

    problems: list[str] = []
    sop_files = sorted(SOPS_DIR.glob("*.md"))
    sop_files = [f for f in sop_files if f.name != "README.md"]

    if not sop_files:
        problems.append("docs/sops/: no SOP files found (excluding README.md)")

    for filepath in sop_files:
        problems.extend(validate_sop(filepath))

    return problems


def main() -> int:
    if not SOPS_DIR.exists():
        # docs/sops/ is a local, gitignored dev surface; absent in a clean clone.
        print("[skip] docs/sops/ not present (local dev docs); sop-schema not applicable")
        return 0
    problems = check_sop_schema()
    if problems:
        print("\n".join(problems))
        return 1

    print("sop-schema OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
