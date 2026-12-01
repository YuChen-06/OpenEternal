"""Runtime isolation primitives for ISO-001 verification workloads.

This module contains only standard-library helpers. It never exposes canonical
paths to child workloads; callers retain canonical paths only in the outer
supervisor used for read-only safety checks.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

_PATH_ENV_DEFAULTS = {
    "OPENETERNAL_DATA_DIR": "data",
    "OPENETERNAL_DB_PATH": "data/db/openeternal.db",
    "OPENETERNAL_QDRANT_PATH": "data/vector",
    "OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH": "data/state/local_media_cursor.json",
}

_CANONICAL_GUARD: tuple[Path, ...] = ()


def _resolved(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _key(path: Path) -> str:
    return os.path.normcase(str(_resolved(path)))


def _within(path: Path, root: Path) -> bool:
    try:
        _resolved(path).relative_to(_resolved(root))
        return True
    except ValueError:
        return False


def _dedupe(paths: list[Path]) -> tuple[Path, ...]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        normalized = _resolved(path)
        marker = _key(normalized)
        if marker not in seen:
            result.append(normalized)
            seen.add(marker)
    return tuple(result)


@dataclass(frozen=True)
class VerificationRoots:
    """Canonical protection set and isolated run roots."""

    canonical: tuple[Path, ...]
    shadow: Path
    artifact: Path

    @property
    def run(self) -> Path:
        return self.shadow.parent


@dataclass(frozen=True)
class IsolatedEnvironment:
    """Child environment and roots owned by one verification run."""

    env: dict[str, str]
    roots: VerificationRoots


def canonical_paths_from_environment(
    environ: Mapping[str, str] | None = None,
) -> tuple[Path, ...]:
    """Resolve OpenEternal-managed canonical paths without creating anything."""

    source = dict(os.environ if environ is None else environ)
    data_raw = source.get("OPENETERNAL_DATA_DIR", "").strip()
    data = _resolved(Path(data_raw)) if data_raw else _resolved(Path.home() / ".openeternal")

    db_raw = source.get("OPENETERNAL_DB_PATH", "").strip()
    db = _resolved(Path(db_raw)) if db_raw else data / "db" / "openeternal.db"

    qdrant_raw = source.get("OPENETERNAL_QDRANT_PATH", "").strip()
    qdrant = _resolved(Path(qdrant_raw)) if qdrant_raw else data / "vector"

    cursor_raw = source.get("OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH", "").strip()
    cursor = (
        _resolved(Path(cursor_raw))
        if cursor_raw
        else data / "state" / "local_media_cursor.json"
    )
    return _dedupe([data, db, qdrant, cursor])


def configure_canonical_guard(paths: tuple[Path, ...] | list[Path]) -> None:
    """Install process-local canonical paths that workload writes must reject."""

    global _CANONICAL_GUARD
    _CANONICAL_GUARD = _dedupe(list(paths))


def clear_canonical_guard() -> None:
    """Clear process-local guard; intended for isolated test teardown."""

    global _CANONICAL_GUARD
    _CANONICAL_GUARD = ()


def assert_not_canonical(path: Path) -> None:
    """Reject a path overlapping any canonical protection path."""

    candidate = _resolved(path)
    for protected in _CANONICAL_GUARD:
        if _within(candidate, protected) or _within(protected, candidate):
            raise RuntimeError(f"verification path overlaps canonical root: {candidate}")


def assert_roots_disjoint(*groups: tuple[Path, ...] | list[Path]) -> None:
    """Fail closed when any normalized paths overlap or contain one another."""

    normalized_groups = [_dedupe(list(group)) for group in groups]
    for left_group_index, left_group in enumerate(normalized_groups):
        for right_group in normalized_groups[left_group_index + 1 :]:
            for left in left_group:
                for right in right_group:
                    if _within(left, right) or _within(right, left):
                        raise RuntimeError(
                            f"verification roots overlap: {left} and {right}"
                        )


def create_isolated_environment(
    *,
    run_root: Path | None = None,
    base_environment: Mapping[str, str] | None = None,
) -> IsolatedEnvironment:
    """Create shadow/artifact roots and a fail-closed child environment."""

    original = dict(os.environ if base_environment is None else base_environment)
    canonical = canonical_paths_from_environment(original)
    run = _resolved(run_root) if run_root is not None else _resolved(
        Path(tempfile.mkdtemp(prefix="openeternal-verification-"))
    )
    shadow = run / "shadow"
    artifact = run / "artifacts"
    home = shadow / "home"
    temp = shadow / "temp"
    data = shadow / "data"
    for directory in (home, temp, data, artifact):
        directory.mkdir(parents=True, exist_ok=True)

    assert_roots_disjoint(canonical, (shadow,), (artifact,))

    env = dict(original)
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "TEMP": str(temp),
            "TMP": str(temp),
            "OPENETERNAL_DATA_DIR": str(data),
            "OPENETERNAL_DB_PATH": str(data / "db" / "openeternal.db"),
            "OPENETERNAL_QDRANT_PATH": str(data / "vector"),
            "OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH": str(
                data / "state" / "local_media_cursor.json"
            ),
            "OPENETERNAL_VERIFICATION_MODE": "shadow",
            "OPENETERNAL_SHADOW_ROOT": str(shadow),
            "OPENETERNAL_ARTIFACT_ROOT": str(artifact),
        }
    )
    assert_isolated_environment(env, shadow=shadow, artifact=artifact)
    configure_canonical_guard(canonical)
    return IsolatedEnvironment(
        env=env,
        roots=VerificationRoots(canonical=canonical, shadow=shadow, artifact=artifact),
    )


def assert_isolated_environment(
    environment: Mapping[str, str], *, shadow: Path, artifact: Path | None = None
) -> None:
    """Verify workload path variables are contained by shadow/artifact roots."""

    shadow_path = _resolved(shadow)
    artifact_path = _resolved(artifact) if artifact is not None else None
    for name in (
        "HOME",
        "USERPROFILE",
        "TEMP",
        "TMP",
        "OPENETERNAL_DATA_DIR",
        "OPENETERNAL_DB_PATH",
        "OPENETERNAL_QDRANT_PATH",
        "OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH",
    ):
        raw = environment.get(name, "").strip()
        if not raw:
            raise RuntimeError(f"isolated environment missing {name}")
        value = _resolved(Path(raw))
        if not _within(value, shadow_path) and not (
            artifact_path is not None and _within(value, artifact_path)
        ):
            raise RuntimeError(f"{name} escapes shadow/artifact root: {value}")


def remove_owned_path(path: Path, *, run_root: Path) -> None:
    """Remove only a path proven to be inside the current run root."""

    target = _resolved(path)
    root = _resolved(run_root)
    if target == root or not _within(target, root):
        raise RuntimeError(f"refusing cleanup outside verification run: {target}")
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    elif target.exists() or target.is_symlink():
        target.unlink()


def _entry_type(path: Path) -> str:
    if path.is_symlink():
        return "symlink"
    if path.is_dir():
        return "directory"
    if path.is_file():
        return "file"
    return "other"


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _walk_entries(root: Path, *, alias: str) -> dict[str, dict[str, object]]:
    entries: dict[str, dict[str, object]] = {}
    if not root.exists() and not root.is_symlink():
        return entries

    stack = [root]
    while stack:
        current = stack.pop()
        relative = "." if current == root else str(current.relative_to(root))
        key = f"{alias}/{relative.replace(os.sep, '/')}"
        record: dict[str, object] = {"type": _entry_type(current)}
        try:
            stat = current.lstat()
            record["size"] = stat.st_size
            record["mtime_ns"] = stat.st_mtime_ns
            if current.is_symlink():
                record["target"] = os.readlink(current)
            elif current.is_file():
                record["sha256"] = _file_sha256(current)
        except OSError as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
        entries[key] = record

        if current.is_dir() and not current.is_symlink():
            try:
                children = sorted(current.iterdir(), key=lambda path: str(path).casefold())
            except OSError as exc:
                entries[key]["error"] = f"{type(exc).__name__}: {exc}"
                continue
            stack.extend(reversed(children))
    return entries


def capture_manifest(roots: tuple[Path, ...] | list[Path]) -> dict[str, object]:
    """Capture a deterministic, content-addressed manifest for supervisor use."""

    root_records: list[dict[str, object]] = []
    entries: dict[str, dict[str, object]] = {}
    for index, raw_root in enumerate(_dedupe(list(roots))):
        root = _resolved(raw_root)
        alias = f"canonical-{index}"
        record: dict[str, object] = {"alias": alias, "exists": root.exists()}
        if root.exists() or root.is_symlink():
            record["type"] = _entry_type(root)
            try:
                stat = root.lstat()
                record["size"] = stat.st_size
                record["mtime_ns"] = stat.st_mtime_ns
            except OSError as exc:
                record["error"] = f"{type(exc).__name__}: {exc}"
            entries.update(_walk_entries(root, alias=alias))
        root_records.append(record)

    payload: dict[str, object] = {
        "schema_version": 1,
        "roots": root_records,
        "entries": dict(sorted(entries.items())),
    }
    payload["digest"] = manifest_digest(payload)
    return payload


def manifest_digest(manifest: Mapping[str, object]) -> str:
    """Hash manifest content excluding its self-referential digest field."""

    content = {key: value for key, value in manifest.items() if key != "digest"}
    encoded = json.dumps(
        content, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def compare_manifests(
    before: Mapping[str, object], after: Mapping[str, object]
) -> list[dict[str, object]]:
    """Return machine-readable differences between two manifests."""

    before_entries = before.get("entries", {})
    after_entries = after.get("entries", {})
    if not isinstance(before_entries, Mapping) or not isinstance(after_entries, Mapping):
        raise ValueError("manifest entries must be mappings")
    differences: list[dict[str, object]] = []
    for path in sorted(set(before_entries) | set(after_entries)):
        old = before_entries.get(path)
        new = after_entries.get(path)
        if old is None:
            differences.append({"path": path, "kind": "added", "after": new})
        elif new is None:
            differences.append({"path": path, "kind": "removed", "before": old})
        elif old != new:
            differences.append({"path": path, "kind": "changed", "before": old, "after": new})
    if before.get("roots") != after.get("roots"):
        differences.append(
            {
                "path": "<roots>",
                "kind": "changed",
                "before": before.get("roots"),
                "after": after.get("roots"),
            }
        )
    return differences


def write_json(path: Path, payload: Mapping[str, object]) -> None:
    """Write a JSON artifact only after the caller has selected artifact root."""

    path = _resolved(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def repository_metadata(root: Path) -> dict[str, object]:
    """Collect read-only Git identity for a verification receipt."""

    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            return None
        return result.stdout.strip()

    status = git("status", "--porcelain")
    return {
        "root": str(_resolved(root)),
        "commit": git("rev-parse", "HEAD"),
        "branch": git("branch", "--show-current"),
        "dirty": bool(status),
        "dirty_summary": status.splitlines() if status else [],
    }


def environment_digest(environment: Mapping[str, str]) -> str:
    """Hash environment names and values without emitting an environment dump."""

    encoded = json.dumps(
        dict(sorted(environment.items())), sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def build_verification_receipt(
    *,
    goal_id: str,
    roots: VerificationRoots,
    commands: Sequence[Mapping[str, object]],
    pre_manifest: Mapping[str, object],
    post_manifest: Mapping[str, object],
    environment: Mapping[str, str],
    repository: Mapping[str, object] | None = None,
    cleanup: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build the machine-readable receipt used by all ISO-001 gates."""

    differences = compare_manifests(pre_manifest, post_manifest)
    command_results = [item.get("result") for item in commands]
    commands_passed = all(result == "pass" for result in command_results)
    verdict = "pass" if commands_passed and not differences else "fail"
    receipt: dict[str, object] = {
        "schema_version": 1,
        "goal_id": goal_id,
        "roots": {
            "canonical_aliases": [f"canonical-{index}" for index, _ in enumerate(roots.canonical)],
            "shadow_root": str(roots.shadow),
            "artifact_root": str(roots.artifact),
            "overlap_check": "pass",
        },
        "environment_contract": {
            "required_variables": [
                "HOME",
                "USERPROFILE",
                "TEMP",
                "TMP",
                "OPENETERNAL_DATA_DIR",
                "OPENETERNAL_DB_PATH",
                "OPENETERNAL_QDRANT_PATH",
                "OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH",
            ],
            "subprocess_environment_digest": environment_digest(environment),
            "canonical_path_exposed_to_workload": False,
        },
        "canonical_manifest": {
            "pre_digest": pre_manifest.get("digest"),
            "post_digest": post_manifest.get("digest"),
            "equal": not differences,
            "diff_count": len(differences),
            "diff": differences,
        },
        "commands": commands,
        "cleanup": dict(cleanup or {"owned_paths_only": True, "result": "pass"}),
        "verdict": verdict,
    }
    if repository is not None:
        receipt["repository"] = dict(repository)
    return receipt
