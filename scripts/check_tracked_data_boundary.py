"""Reject local OpenEternal data staged in Git, without printing names or values."""

from __future__ import annotations

import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parents[1]
SQLITE_HEADER = b"SQLite format 3\x00"
SQLITE_NAMES = re.compile(
    rb"\.(?:db|db3|sqlite|sqlite2|sqlite3|s3db)(?:-(?:wal|shm|journal))?"
    rb"(?:\.(?:bak|backup))?$"
)
EXPORT_NAMES = re.compile(
    rb"(?:claims?|evidence)(?:[-_.].+)?\.(?:jsonl?|ndjson|csv|tsv)(?:\.(?:gz|zip|bz2|xz|zst))?$"
)
RUNTIME_DIRS = {b".openeternal", b"test_qdrant_data"}
RUNTIME_FILES = {
    b"config.toml",
    b"local_media_cursor.json",
    b"mcp_config.json",
    b"openeternal.log",
    b"people_aliases.json",
    b"source_reliability.json",
    b"wechat_ingest_state.json",
}
RUNTIME_LOG = re.compile(rb"openeternal-\d{4}-\d{2}-\d{2}.*\.log(?:\.\w+)?")


class IndexReadError(Exception):
    """Git could not provide the expected index or object data."""


def _category(path: bytes) -> str | None:
    parts = path.lower().split(b"/")
    name = parts[-1]
    if RUNTIME_DIRS.intersection(parts) or name in RUNTIME_FILES or RUNTIME_LOG.fullmatch(name):
        return "runtime state"
    if name != b".env.example" and (name == b".env" or name.startswith(b".env.")):
        return "private environment file"
    if SQLITE_NAMES.search(name):
        return "database file or sidecar"
    if EXPORT_NAMES.fullmatch(name):
        return "evidence or claims export"
    return None


def _sqlite_blob(oid: bytes, requests: IO[bytes], responses: IO[bytes]) -> bool:
    requests.write(oid + b"\n")
    requests.flush()
    header = responses.readline().split()
    if len(header) != 3 or header[0] != oid or header[1] != b"blob":
        raise IndexReadError
    size = int(header[2])
    first_size = min(size, len(SQLITE_HEADER))
    prefix = responses.read(first_size)
    if len(prefix) != first_size:
        raise IndexReadError
    # The batch reader must consume each response before submitting another request.
    # Drain the remainder in bounded chunks, without decoding or retaining it.
    remaining = size - first_size
    while remaining:
        chunk = responses.read(min(remaining, 64 * 1024))
        if not chunk:
            raise IndexReadError
        remaining -= len(chunk)
    if responses.read(1) != b"\n":
        raise IndexReadError
    return prefix == SQLITE_HEADER


def check(repo: Path) -> Counter[str]:
    # Restrict inspection to Git's index and exactly its object IDs. Never read
    # a path in the worktree, follow a symlink, or fetch missing objects.
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1"}
    index = subprocess.run(
        ["git", "ls-files", "--stage", "-z"],
        cwd=repo,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout
    findings: Counter[str] = Counter()
    flagged_paths: set[bytes] = set()
    candidates: dict[bytes, set[bytes]] = {}

    for record in index.split(b"\x00"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, oid, _stage = metadata.split()
        category = _category(path)
        if category is not None:
            if path not in flagged_paths:
                findings[category] += 1
                flagged_paths.add(path)
        elif mode != b"160000":  # Git links are not blobs.
            candidates.setdefault(oid, set()).add(path)

    renamed: set[bytes] = set()
    with subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=repo,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as cat:
        requests, responses = cat.stdin, cat.stdout
        assert requests is not None and responses is not None
        try:
            for oid, paths in candidates.items():
                if _sqlite_blob(oid, requests, responses):
                    renamed.update(paths)
        finally:
            requests.close()
        if cat.wait() != 0:
            raise IndexReadError
    if renamed:
        findings["SQLite header"] = len(renamed)
    return findings


def main(repo: Path = ROOT) -> int:
    try:
        findings = check(repo)
    except (IndexReadError, OSError, ValueError, subprocess.SubprocessError):
        print("tracked data boundary: could not verify the Git index and blobs")
        return 1
    if not findings:
        print("tracked data boundary: passed")
        return 0
    print("tracked data boundary: blocked")
    for category, count in sorted(findings.items()):
        print(f"  {category}: {count}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
