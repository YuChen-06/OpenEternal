from __future__ import annotations

from typing import Any

from openeternal.core.evidence.model import Evidence
from openeternal.utils.ids import uuid7_str


def generate_evidence_id() -> str:
    """生成 Evidence ID（UUID v7）"""
    return uuid7_str()


def new_evidence(
    *,
    content: str,
    source: str,
    captured_at: str,
    ingested_at: str | None,
    type: str,
    metadata_json: dict[str, Any],
) -> Evidence:
    return Evidence(
        id=uuid7_str(),
        content=content,
        source=source,
        captured_at=captured_at,
        ingested_at=ingested_at,
        type=type,
        metadata_json=metadata_json,
        is_deleted=False,
        deleted_at=None,
    )
