from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.models import SessionMemoryORM
from openeternal.utils.ids import uuid7_str
from openeternal.utils.time import utc_now_iso

DEFAULT_SESSION_TTL_MINUTES = int(os.getenv("OPENETERNAL_SESSION_TTL_MINUTES", "120"))


def _utc_after_minutes_iso(minutes: int) -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .__add__(timedelta(minutes=minutes))
        .isoformat()
        .replace("+00:00", "Z")
    )


class SessionMemoryStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(
        self,
        *,
        session_id: str,
        user_id: str,
        content: str,
        memory_type: str = "context",
        ttl_minutes: int = DEFAULT_SESSION_TTL_MINUTES,
    ) -> SessionMemoryORM:
        row = SessionMemoryORM(
            id=f"session_memory:{uuid7_str()}",
            session_id=session_id,
            user_id=user_id,
            content=content,
            memory_type=memory_type,
            created_at=utc_now_iso(),
            expires_at=_utc_after_minutes_iso(ttl_minutes),
        )
        self._session.add(row)
        self._session.flush()
        return row

    def list_by_session(
        self,
        *,
        session_id: str,
        include_expired: bool = False,
        now_iso: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[SessionMemoryORM]:
        stmt = (
            select(SessionMemoryORM)
            .where(SessionMemoryORM.session_id == session_id)
            .order_by(SessionMemoryORM.created_at.asc())
        )
        if not include_expired:
            stmt = stmt.where(SessionMemoryORM.state == "active")
        if since:
            stmt = stmt.where(SessionMemoryORM.created_at >= since)
        if until:
            stmt = stmt.where(SessionMemoryORM.created_at <= until + "T23:59:59")
        return list(self._session.execute(stmt).scalars().all())

    def cleanup_expired(self, *, now_iso: str | None = None) -> int:
        now_value = now_iso or utc_now_iso()
        stmt = (
            update(SessionMemoryORM)
            .where(
                SessionMemoryORM.expires_at.is_not(None),
                SessionMemoryORM.expires_at < now_value,
                SessionMemoryORM.state == "active",
            )
            .values(state="expired")
        )
        result = cast(CursorResult, self._session.execute(stmt))
        self._session.flush()
        return int(result.rowcount or 0)

    def stats(self) -> dict[str, object]:
        """Return session memory statistics."""
        total = int(
            self._session.execute(select(func.count(SessionMemoryORM.id))).scalar_one() or 0
        )
        active = int(
            self._session.execute(
                select(func.count(SessionMemoryORM.id)).where(SessionMemoryORM.state == "active")
            ).scalar_one()
            or 0
        )
        expired = int(
            self._session.execute(
                select(func.count(SessionMemoryORM.id)).where(SessionMemoryORM.state == "expired")
            ).scalar_one()
            or 0
        )
        unique_sessions = int(
            self._session.execute(
                select(func.count(func.distinct(SessionMemoryORM.session_id)))
            ).scalar_one()
            or 0
        )
        return {
            "total": total,
            "active": active,
            "expired": expired,
            "unique_sessions": unique_sessions,
        }
