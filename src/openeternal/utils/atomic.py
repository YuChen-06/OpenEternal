"""Atomic file write with retry fallback."""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from typing import Any


def atomic_write_json(
    path: str,
    data: Any,
    *,
    indent: int = 2,
    retries: tuple[float, ...] = (0.0, 0.05, 0.1, 0.2, 0.4, 0.8),
) -> None:
    """Write JSON to *path* atomically via temp file + os.replace().

    Falls back to direct write if all retries fail.  Cleans up the temp
    file in all code paths.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)

    tmp_path = f"{path}.{os.getpid()}.{time.time_ns()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)

    last_err: Exception | None = None
    for delay_s in retries:
        if delay_s:
            time.sleep(delay_s)
        try:
            os.replace(tmp_path, path)
            return
        except PermissionError as err:
            last_err = err
            continue
        except OSError as err:
            last_err = err
            continue

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)
    except OSError as err:
        if last_err is not None:
            raise last_err from err
        raise
    finally:
        with contextlib.suppress(OSError):
            Path(tmp_path).unlink(missing_ok=True)
