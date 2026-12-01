"""Bitmap pre-filter for evidence extraction.

Builds lightweight inverted indexes (Python sets) on evidence type, source,
and captured_at date so that the extraction pipeline can skip irrelevant
records before making expensive LLM calls.

No external dependencies -- plain ``set`` intersection.
"""

from __future__ import annotations

from collections.abc import Sequence

from openeternal.core.evidence.model import Evidence
from openeternal.utils.time import parse_iso_utc as _parse_iso_dt

# ---------------------------------------------------------------------------
# Index builders
# ---------------------------------------------------------------------------


def build_type_index(evidences: Sequence[Evidence]) -> dict[str, set[str]]:
    """Return an inverted index mapping each evidence *type* to its IDs.

    >>> ev = Evidence(id="1", content="", source="s", \
...     captured_at="2025-01-01T00:00:00Z", ingested_at=None, \
...     type="chat_text", metadata_json={})
    >>> idx = build_type_index([ev])
    >>> idx["chat_text"] == {"1"}
    True
    """
    index: dict[str, set[str]] = {}
    for ev in evidences:
        key = ev.type or ""
        index.setdefault(key, set()).add(ev.id)
    return index


def build_source_index(evidences: Sequence[Evidence]) -> dict[str, set[str]]:
    """Return an inverted index mapping each evidence *source* to its IDs."""
    index: dict[str, set[str]] = {}
    for ev in evidences:
        key = ev.source or ""
        index.setdefault(key, set()).add(ev.id)
    return index


def build_date_index(evidences: Sequence[Evidence]) -> dict[str, str]:
    """Return a mapping of evidence ID to its captured_at timestamp string."""
    return {ev.id: ev.captured_at for ev in evidences}


# ---------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------


def filter_evidence(
    evidences: Sequence[Evidence],
    *,
    type_filter: str | None = None,
    source_filter: str | None = None,
    since: str | None = None,
) -> list[Evidence]:
    """Filter evidence using inverted-set pre-filtering.

    All provided filters are AND-ed: an evidence record must match every
    non-``None`` filter to be included in the result.

    Args:
        evidences: The full list of evidence records.
        type_filter: If set, only evidence with this ``type`` value is kept.
        source_filter: If set, only evidence with this ``source`` value is kept.
        since: If set, only evidence with ``captured_at >= since`` is kept.
            Parsed as ISO-8601.

    Returns:
        Filtered list preserving original order.
    """
    if not evidences:
        return []

    # Build all candidate ID sets
    candidate_ids: set[str] | None = None

    if type_filter is not None:
        type_idx = build_type_index(evidences)
        type_ids = type_idx.get(type_filter, set())
        candidate_ids = type_ids

    if source_filter is not None:
        source_idx = build_source_index(evidences)
        source_ids = source_idx.get(source_filter, set())
        candidate_ids = source_ids if candidate_ids is None else candidate_ids & source_ids

    if since is not None:
        since_dt = _parse_iso_dt(since)
        if since_dt is not None:
            date_ids = {
                ev.id
                for ev in evidences
                if (dt := _parse_iso_dt(ev.captured_at)) is not None and dt >= since_dt
            }
            candidate_ids = date_ids if candidate_ids is None else candidate_ids & date_ids

    if candidate_ids is None:
        # No filters applied
        return list(evidences)

    id_set = candidate_ids
    return [ev for ev in evidences if ev.id in id_set]
