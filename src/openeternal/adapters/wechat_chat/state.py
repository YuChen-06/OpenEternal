from __future__ import annotations

import json
from pathlib import Path

from openeternal.infrastructure.paths import get_wechat_ingest_state_path
from openeternal.utils.atomic import atomic_write_json

WECHAT_INGEST_STATE_VERSION = 1


def default_wechat_ingest_state_path() -> str:
    return str(get_wechat_ingest_state_path())


def load_wechat_file_signatures(*, state_path: str, root: str) -> dict[str, str]:
    try:
        with open(state_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        return {}

    if not isinstance(data, dict):
        return {}

    roots = data.get("roots", {})
    if not isinstance(roots, dict):
        return {}

    root_payload = roots.get(root, {})
    if not isinstance(root_payload, dict):
        return {}

    files = root_payload.get("files", {})
    if not isinstance(files, dict):
        return {}

    signatures: dict[str, str] = {}
    for relative_path, signature in files.items():
        if (
            isinstance(relative_path, str)
            and relative_path
            and isinstance(signature, str)
            and signature
        ):
            signatures[relative_path] = signature
    return signatures


def save_wechat_file_signatures(
    *,
    state_path: str,
    root: str,
    signatures: dict[str, str],
) -> None:
    Path(state_path).parent.mkdir(parents=True, exist_ok=True)

    try:
        with open(state_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {"version": WECHAT_INGEST_STATE_VERSION, "roots": {}}
    except json.JSONDecodeError:
        data = {"version": WECHAT_INGEST_STATE_VERSION, "roots": {}}

    if not isinstance(data, dict):
        data = {"version": WECHAT_INGEST_STATE_VERSION, "roots": {}}

    data["version"] = WECHAT_INGEST_STATE_VERSION

    roots = data.get("roots")
    if not isinstance(roots, dict):
        roots = {}
        data["roots"] = roots

    roots[root] = {
        "files": dict(sorted(signatures.items())),
    }

    atomic_write_json(state_path, data)


def build_wechat_file_signature(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def build_wechat_relative_path(*, root: str, path: str) -> str:
    root_path = Path(root).resolve()
    target_path = Path(path).resolve()
    try:
        return str(target_path.relative_to(root_path))
    except ValueError:
        return str(target_path)


def select_wechat_processed_signatures(
    *,
    root: str,
    selected_paths: list[str],
    current_signatures: dict[str, str],
) -> dict[str, str]:
    processed: dict[str, str] = {}
    for selected_path in selected_paths:
        relative_path = build_wechat_relative_path(root=root, path=selected_path)
        signature = current_signatures.get(relative_path)
        if signature:
            processed[relative_path] = signature
    return processed


def merge_wechat_file_signatures(
    *,
    known_signatures: dict[str, str],
    current_signatures: dict[str, str],
    processed_signatures: dict[str, str],
) -> dict[str, str]:
    merged: dict[str, str] = {}
    for relative_path, current_signature in current_signatures.items():
        if relative_path in processed_signatures:
            merged[relative_path] = processed_signatures[relative_path]
            continue

        known_signature = known_signatures.get(relative_path)
        if known_signature == current_signature:
            merged[relative_path] = current_signature
            continue

        if known_signature is not None:
            merged[relative_path] = known_signature

    return dict(sorted(merged.items()))
