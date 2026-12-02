from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _plan_utils import parse_machine_readable_index
from check_doc_locales import check_doc_locales

ROOT = Path(__file__).resolve().parents[1]


def _read(root: Path, relative_path: str) -> str:
    return (root / relative_path).read_text(encoding="utf-8")


def _require(text: str, needle: str, *, file_path: str, errors: list[str]) -> None:
    if needle not in text:
        errors.append(f"{file_path}: missing required text: {needle}")


def _forbid(text: str, needle: str, *, file_path: str, errors: list[str]) -> None:
    if needle in text:
        errors.append(f"{file_path}: forbidden stale text present: {needle}")


def _require_all(
    text: str, needles: tuple[str, ...], *, file_path: str, errors: list[str]
) -> None:
    for needle in needles:
        _require(text, needle, file_path=file_path, errors=errors)


def _require_any(
    text: str, needles: tuple[str, ...], *, file_path: str, errors: list[str], label: str
) -> None:
    if not any(needle in text for needle in needles):
        errors.append(f"{file_path}: missing required semantic anchor: {label}")


def _get_active_plan_reference(
    plans_readme: str, *, root: Path, errors: list[str]
) -> str | None:
    indexed = parse_machine_readable_index(plans_readme)
    active = indexed.get("active", [])
    active_dir = root / "plans" / "active"
    disk_active = {
        f"active/{path.name}"
        for path in active_dir.iterdir()
        if path.is_file() and path.suffix == ".md" and path.name != "README.md"
    } if active_dir.exists() else set()

    indexed_active = set(active)
    missing = sorted(indexed_active - disk_active)
    if missing:
        errors.append(f"active plan indexed but missing on disk: {missing}")
    if indexed_active != disk_active:
        errors.append(
            "active plan index does not match plans/active: "
            f"indexed={sorted(indexed_active)}, disk={sorted(disk_active)}"
        )

    if len(active) == 0:
        return None
    if len(active) != 1:
        errors.append("plans/README.md: machine-readable index must list zero or one active plan")
        return None
    active_plan = active[0]
    if not active_plan.startswith("active/"):
        errors.append(f"plans/README.md: invalid active plan entry: {active_plan}")
        return None
    return f"plans/{active_plan}"


# --- Declarative rule tables ---
#
# Two tiers:
# - PUBLIC: files shipped in the public repository. Always checked.
# - DEV: local development-process files (plans/, AGENTS.md, RULES.md, ...).
#   They are gitignored and absent from a clean clone, so these rules run only
#   when the dev surface is present. A partially present dev surface fails.

PUBLIC_REQUIRED_FILES = [
    "README.md", "docs/README.md", "docs/USAGE.md", "docs/mcp_setup.md", ".env.example",
]

DEV_REQUIRED_FILES = [
    "AGENTS.md", "RULES.md", "CLAUDE.md", "docs/phase1-product-definition.md",
    "plans/README.md", "plans/MASTER-ROADMAP.md", "plans/PLAN-MVP.md",
]

# Kept for callers that inspect the full surface.
REQUIRED_FILES = PUBLIC_REQUIRED_FILES + DEV_REQUIRED_FILES

DB_PATH = ".openeternal/db/openeternal.db"

# (file, needle) — must contain needle
PUBLIC_REQUIRE_RULES: list[tuple[str, str]] = [
    ("README.md", "docs/README.md"),
    ("README.md", "本地优先"),
]
DEV_REQUIRE_RULES: list[tuple[str, str]] = [
    ("RULES.md", "docs/README.md"),
    ("RULES.md", "refs/"),
    ("CLAUDE.md", "docs/README.md"),
    ("plans/README.md", "## Machine-Readable Index"),
    ("plans/MASTER-ROADMAP.md", "docs/"),
]

# (file, needle) — must NOT contain needle
PUBLIC_FORBID_RULES: list[tuple[str, str]] = [
    ("README.md", "当前唯一生效的计划目录是 `.codex/plans/`"),
    ("docs/mcp_setup.md", "~/.openeternal/openeternal.db"),
]
DEV_FORBID_RULES: list[tuple[str, str]] = [
    ("RULES.md", "当前单一计划真相源：`.codex/plans/`"),
    ("CLAUDE.md", "当前计划真相源在 `.codex/plans/`"),
]

# (file, needles) — must contain ALL needles
DEV_REQUIRE_ALL_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("AGENTS.md", ("plans/active/", "plans/done/", "plans/future/", "plans/research/")),
]

# (file, needles, label) — must contain at least one needle
DEV_REQUIRE_ANY_RULES: list[tuple[str, tuple[str, ...], str]] = [
    ("AGENTS.md", ("对话历史", "聊天历史"), "chat-history warning"),
    ("AGENTS.md", ("可信状态源", "仓库内计划文件"), "repo truth-source marker"),
    ("plans/MASTER-ROADMAP.md", ("当前真相源", "truth source"), "roadmap truth-source marker"),
]

# Files that must reference the active plan when the dev surface is present.
DEV_ACTIVE_PLAN_FILES = ("docs/phase1-product-definition.md", "RULES.md", "plans/PLAN-MVP.md")


def dev_surface_state(root: Path) -> str:
    """Return "present", "absent", or "partial" for the local dev-process files."""
    present = [p for p in DEV_REQUIRED_FILES if (root / p).exists()]
    if not present:
        return "absent"
    if len(present) == len(DEV_REQUIRED_FILES):
        return "present"
    return "partial"


def check_doc_sync(root: Path) -> list[str]:
    errors: list[str] = []

    missing = [p for p in PUBLIC_REQUIRED_FILES if not (root / p).exists()]
    if missing:
        return [f"missing required file: {p}" for p in missing]

    dev_state = dev_surface_state(root)
    if dev_state == "partial":
        missing_dev = [p for p in DEV_REQUIRED_FILES if not (root / p).exists()]
        return [f"missing required dev file: {p}" for p in missing_dev]
    include_dev = dev_state == "present"

    files = PUBLIC_REQUIRED_FILES + (DEV_REQUIRED_FILES if include_dev else [])
    checks = {path: _read(root, path) for path in files}

    # DB path rules
    for path in ("README.md", "docs/USAGE.md", "docs/mcp_setup.md", ".env.example"):
        _require(checks[path], DB_PATH, file_path=path, errors=errors)

    require_rules = PUBLIC_REQUIRE_RULES + (DEV_REQUIRE_RULES if include_dev else [])
    forbid_rules = PUBLIC_FORBID_RULES + (DEV_FORBID_RULES if include_dev else [])
    for file_path, needle in require_rules:
        _require(checks[file_path], needle, file_path=file_path, errors=errors)
    for file_path, needle in forbid_rules:
        _forbid(checks[file_path], needle, file_path=file_path, errors=errors)

    if not include_dev:
        return errors

    for file_path, needles in DEV_REQUIRE_ALL_RULES:
        _require_all(checks[file_path], needles, file_path=file_path, errors=errors)

    for file_path, needles, label in DEV_REQUIRE_ANY_RULES:
        _require_any(checks[file_path], needles, file_path=file_path, errors=errors, label=label)

    doc_sync_plan = _get_active_plan_reference(
        checks["plans/README.md"], root=root, errors=errors
    )
    if doc_sync_plan is not None:
        for file_path in DEV_ACTIVE_PLAN_FILES:
            _require(checks[file_path], doc_sync_plan, file_path=file_path, errors=errors)
        _require(
            checks["plans/README.md"],
            doc_sync_plan.removeprefix("plans/"),
            file_path="plans/README.md", errors=errors,
        )
        roadmap_needles = (
            doc_sync_plan.removeprefix("plans/"),
            "README.md", "RULES.md", "AGENTS.md", "CLAUDE.md", "plans/",
        )
        _require_all(
            checks["plans/MASTER-ROADMAP.md"], roadmap_needles,
            file_path="plans/MASTER-ROADMAP.md", errors=errors,
        )

    # Forbid stale active/ prefix in done entries
    plans_index = parse_machine_readable_index(checks["plans/README.md"])
    for done_entry in plans_index.get("done", []):
        if done_entry.startswith("active/"):
            errors.append(f"plans/README.md: done entry retains active/ prefix: {done_entry}")

    return errors


def main() -> int:
    errors = check_doc_sync(ROOT) + check_doc_locales(ROOT)
    if errors:
        for err in errors:
            print(err)
        return 1
    if dev_surface_state(ROOT) == "absent":
        print("doc sync checks passed (public surface only; local dev docs not present)")
    else:
        print("doc sync checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
