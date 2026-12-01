"""Idle detection for memory maintenance scheduling.

Pure functions to decide when it's safe to run maintenance/dream cycles,
avoiding interference with active extraction pipelines.
"""

from __future__ import annotations

from datetime import datetime, timedelta


def _parse_iso(iso_str: str) -> datetime:
    """Parse ISO 8601 string to UTC datetime."""
    from openeternal.utils.time import parse_iso_utc

    result = parse_iso_utc(iso_str)
    if result is None:
        raise ValueError(f"Invalid ISO timestamp: {iso_str!r}")
    return result


def should_run(
    *,
    now_iso: str,
    last_cycle_at: str | None = None,
    interval_seconds: int = 3600,
    last_claim_at: str | None = None,
    claim_cooldown_seconds: int = 300,
) -> bool:
    """Decide whether a maintenance cycle should run now.

    Two gates must both pass:
    1. Enough time since the last cycle (>= interval_seconds)
    2. No recent claim activity (>= claim_cooldown_seconds since last claim)

    Gate 2 prevents running decay/dedup right after extraction, which would
    unfairly decay freshly-inserted claims.

    Args:
        now_iso: Current time as ISO 8601 string.
        last_cycle_at: When the last cycle ran (None = never ran → run now).
        interval_seconds: Minimum seconds between cycles (default 3600).
        last_claim_at: When the last claim was inserted (None = no claims).
        claim_cooldown_seconds: Seconds to wait after last claim (default 300).

    Returns:
        True if both gates pass and cycle should run.
    """
    now = _parse_iso(now_iso)

    # Gate 1: interval since last cycle
    if last_cycle_at is not None:
        last_cycle = _parse_iso(last_cycle_at)
        if (now - last_cycle) < timedelta(seconds=interval_seconds):
            return False

    # Gate 2: no recent claim activity
    if last_claim_at is not None:
        last_claim = _parse_iso(last_claim_at)
        if (now - last_claim) < timedelta(seconds=claim_cooldown_seconds):
            return False

    return True
