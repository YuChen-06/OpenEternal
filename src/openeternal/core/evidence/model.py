from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Evidence:
    id: str
    content: str
    source: str
    captured_at: str
    ingested_at: str | None
    type: str
    metadata_json: dict[str, Any]
    is_deleted: bool = False
    deleted_at: str | None = None
