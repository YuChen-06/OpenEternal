from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_MEDIA_CURSOR = ROOT / ".openeternal" / "state" / "local_media_cursor.json"


def _is_pytest_temp_path(path: str) -> bool:
    normalized_parts = [part.lower() for part in path.replace("\\", "/").split("/") if part]
    return any(
        part.startswith("pytest-of-") or part.startswith("pytest-")
        for part in normalized_parts
    )


def check_runtime_state_hygiene(root: Path) -> list[str]:
    errors: list[str] = []
    cursor_path = root / ".openeternal" / "state" / "local_media_cursor.json"
    if not cursor_path.exists():
        return errors

    try:
        payload = json.loads(cursor_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{cursor_path.relative_to(root)}: invalid JSON ({exc.msg})"]

    roots = payload.get("roots", {}) if isinstance(payload, dict) else {}
    if not isinstance(roots, dict):
        return [f"{cursor_path.relative_to(root)}: roots must be an object"]

    for root_key, root_data in roots.items():
        if isinstance(root_key, str) and _is_pytest_temp_path(root_key):
            errors.append(
                f"{cursor_path.relative_to(root)}: contains pytest temp root: {root_key}"
            )
        if not isinstance(root_data, dict):
            continue
        seen_files = root_data.get("seen_files", {})
        if not isinstance(seen_files, dict):
            continue
        for seen_path in seen_files:
            if isinstance(seen_path, str) and _is_pytest_temp_path(seen_path):
                errors.append(
                    f"{cursor_path.relative_to(root)}: contains pytest temp seen_file: {seen_path}"
                )

    return errors


def main() -> int:
    errors = check_runtime_state_hygiene(ROOT)
    if errors:
        for error in errors:
            print(error)
        return 1

    print("runtime state hygiene checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
