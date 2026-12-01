from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openeternal.infrastructure.paths import get_local_media_cursor_path
from openeternal.utils.atomic import atomic_write_json

CURSOR_VERSION = 2


def get_default_cursor_path() -> str:
    return str(get_local_media_cursor_path())


DEFAULT_CURSOR_PATH = get_default_cursor_path()


@dataclass
class RootCursor:
    last_scan_time: str | None
    last_file_index: int
    seen_files: dict[str, str] = field(default_factory=dict)


def _is_pytest_temp_path(path: str) -> bool:
    normalized_parts = [part.lower() for part in path.replace("\\", "/").split("/") if part]
    return any(part.startswith(("pytest-of-", "pytest-")) for part in normalized_parts)


def _should_filter_test_only_state(cursor_path: str) -> bool:
    try:
        return Path(cursor_path).resolve() == get_local_media_cursor_path().resolve()
    except OSError:
        return False


def _sanitize_seen_files(
    seen_files_raw: Any,
    *,
    filter_test_only: bool,
) -> dict[str, str]:
    seen_files: dict[str, str] = {}
    if not isinstance(seen_files_raw, dict):
        return seen_files

    for path, signature in seen_files_raw.items():
        if not isinstance(path, str) or not path or not isinstance(signature, str) or not signature:
            continue
        if filter_test_only and _is_pytest_temp_path(path):
            continue
        seen_files[path] = signature
    return seen_files


def _normalize_cursor_payload(cursor_path: str, payload: Any) -> dict[str, Any]:
    filter_test_only = _should_filter_test_only_state(cursor_path)
    data = payload if isinstance(payload, dict) else {}
    roots_raw = data.get("roots", {})

    roots: dict[str, Any] = {}
    if isinstance(roots_raw, dict):
        for root, root_data in roots_raw.items():
            if not isinstance(root, str) or not root:
                continue
            if filter_test_only and _is_pytest_temp_path(root):
                continue

            root_payload = root_data if isinstance(root_data, dict) else {}
            last_scan_time = root_payload.get("last_scan_time")
            if not isinstance(last_scan_time, str):
                last_scan_time = None

            last_file_index = root_payload.get("last_file_index", 0)
            if not isinstance(last_file_index, int) or last_file_index < 0:
                last_file_index = 0

            roots[root] = {
                "last_scan_time": last_scan_time,
                "last_file_index": last_file_index,
                "seen_files": _sanitize_seen_files(
                    root_payload.get("seen_files", {}),
                    filter_test_only=filter_test_only,
                ),
            }

    return {"version": CURSOR_VERSION, "roots": roots}


def load_root_cursor(cursor_path: str, root: str) -> RootCursor:
    try:
        with open(cursor_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return RootCursor(last_scan_time=None, last_file_index=0)
    except json.JSONDecodeError:
        return RootCursor(last_scan_time=None, last_file_index=0)

    normalized = _normalize_cursor_payload(cursor_path, data)
    roots: dict[str, Any] = normalized["roots"]
    root_data = roots.get(root, {})

    last_scan_time = root_data.get("last_scan_time")
    last_file_index = root_data.get("last_file_index", 0)

    if not isinstance(last_scan_time, str):
        last_scan_time = None
    if not isinstance(last_file_index, int) or last_file_index < 0:
        last_file_index = 0

    return RootCursor(
        last_scan_time=last_scan_time,
        last_file_index=last_file_index,
        seen_files=dict(root_data.get("seen_files", {})),
    )


def save_root_cursor(
    cursor_path: str,
    *,
    root: str,
    last_scan_time: str,
    seen_files: dict[str, str],
    last_file_index: int = 0,
) -> None:
    Path(cursor_path).parent.mkdir(parents=True, exist_ok=True)

    try:
        with open(cursor_path, encoding="utf-8") as f:
            data: Any = json.load(f)
    except FileNotFoundError:
        data = {}
    except json.JSONDecodeError:
        data = {}

    normalized = _normalize_cursor_payload(cursor_path, data)
    roots = normalized["roots"]
    if not (_should_filter_test_only_state(cursor_path) and _is_pytest_temp_path(root)):
        roots[root] = {
            "last_scan_time": last_scan_time,
            "last_file_index": int(last_file_index),
            "seen_files": dict(
                sorted(
                    _sanitize_seen_files(
                        seen_files,
                        filter_test_only=_should_filter_test_only_state(cursor_path),
                    ).items()
                )
            ),
        }

    atomic_write_json(cursor_path, normalized)
