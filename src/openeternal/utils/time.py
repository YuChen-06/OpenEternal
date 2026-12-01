from __future__ import annotations

from datetime import datetime, time, timezone


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_from_timestamp_iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(ts, tz=timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_time_filter(raw: str, *, is_end: bool = False) -> str | None:
    """Parse a time filter value, returning None on failure."""
    value = raw.strip()
    if not value:
        return None
    try:
        if len(value) == 10:
            dt = datetime.fromisoformat(value)
            dt = datetime.combine(
                dt.date(),
                time(23, 59, 59) if is_end else time(0, 0, 0),
                tzinfo=timezone.utc,
            )
            return _to_utc_iso(dt)

        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return _to_utc_iso(dt)
    except ValueError:
        return None


def _to_utc_iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso_utc(value: str | None) -> datetime | None:
    """Parse ISO 8601 string to UTC datetime, returning None on failure."""
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).astimezone(timezone.utc)
    except ValueError:
        return None
