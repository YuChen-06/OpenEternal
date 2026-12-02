"""Validate the documentation inventory and explicit language navigation."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

MAP = Path("docs/i18n/translation-map.json")
ENTRY_LOCALES = {"ja", "pt-BR", "fr", "ru"}
KINDS = {"entry", "guide", "index", "policy", "historical-digest", "sop", "eval-contract"}
INLINE_LINK = re.compile(r"(?<!!)\[[^\]\n]+\]\(([^()\s]+)\)")


def _linked_pages(page: Path) -> set[Path]:
    targets = set()
    for match in INLINE_LINK.finditer(page.read_text(encoding="utf-8")):
        link = urlsplit(match.group(1))
        if not (link.scheme or link.netloc or not link.path):
            targets.add((page.parent / unquote(link.path)).resolve())
    return targets


def _page(root: Path, entry: object) -> Path | None:
    if not isinstance(entry, str):
        return None
    rel = PurePosixPath(entry)
    if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".md":
        return None
    path = root / rel
    return path if path.is_file() and path.resolve().is_relative_to(root) else None


def _record(pages: list[Path], seen: set[Path], errors: list[str]) -> None:
    for page in pages:
        if page in seen:
            errors.append(f"duplicate registered page: {page.name}")
        seen.add(page)


def check_doc_locales(root: Path) -> list[str]:
    root = root.resolve()
    try:
        payload = json.loads((root / MAP).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read {MAP}: {exc}"]
    if not isinstance(payload, dict):
        return [f"{MAP}: expected an object"]
    rows = payload.get("pairs")
    extras = payload.get("additional_entry_points")
    if not isinstance(rows, list) or not isinstance(extras, dict):
        return [f"{MAP}: expected pairs array and additional_entry_points object"]
    errors: list[str] = []
    seen: set[Path] = set()
    roots: list[Path] = []

    for row in rows:
        if not isinstance(row, dict):
            errors.append("translation pair must be an object")
            continue
        en, zh = _page(root, row.get("en")), _page(root, row.get("zh_CN"))
        if en is None or zh is None:
            errors.append(f"missing or invalid translation path: {row}")
            continue
        kind = row.get("kind")
        canonical = row.get("canonical")
        if not isinstance(kind, str) or kind not in KINDS or canonical not in ("en", "zh-CN"):
            errors.append(f"invalid translation role: {row}")
            continue
        _record([en, zh], seen, errors)
        if kind == "entry":
            roots.extend([en, zh])
        source, companion = (en, zh) if canonical == "en" else (zh, en)
        if kind in {"sop", "eval-contract"}:
            discovery = root / ("docs/sops" if kind == "sop" else "evals/contracts")
            if source.parent != discovery or companion.is_relative_to(discovery):
                errors.append(f"translated machine-readable document in wrong directory: {row}")
        if source.resolve() not in _linked_pages(companion):
            errors.append(f"{companion.relative_to(root)}: missing canonical-language link")
        if kind != "eval-contract" and companion.resolve() not in _linked_pages(source):
            errors.append(f"{source.relative_to(root)}: missing companion-language link")

    if len(roots) != 2 or root / "README.md" not in roots or set(extras) != ENTRY_LOCALES:
        errors.append("expected two paired project READMEs and four additional entry points")
    for locale, file in extras.items():
        page = _page(root, file)
        if page is None:
            errors.append(f"missing or invalid project entry point: {locale} ({file})")
        else:
            roots.append(page)
            _record([page], seen, errors)
    for page in roots:
        missing = {other.resolve() for other in roots if other != page} - _linked_pages(page)
        if missing:
            paths = ", ".join(str(p.relative_to(root)) for p in sorted(missing))
            errors.append(f"{page.relative_to(root)}: missing project language links: {paths}")

    # Ignore local-only developer notes, as the rest of doc-sync does in a clean checkout.
    if not (root / ".git").exists():
        return errors
    result = subprocess.run(
        [
            "git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--",
            "README.md", "CONTRIBUTING.md", "docs/", "evals/", "tests/manual/",
            "src/openeternal/infrastructure/", "web/server/",
        ],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        return errors + ["git ls-files failed while checking documentation inventory"]
    inventory = {
        root / item for item in result.stdout.split("\0") if item.endswith(".md")
    }
    for page in sorted(inventory - seen):
        errors.append(f"{page.relative_to(root)}: not registered in {MAP}")
    return errors
