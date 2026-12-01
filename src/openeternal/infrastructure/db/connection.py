from __future__ import annotations

import contextlib
from pathlib import Path
from threading import RLock
from weakref import WeakSet

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.models import Base
from openeternal.infrastructure.db.session import (
    create_session_factory,
    create_sqlite_engine,
    migrate_database,
)
from openeternal.infrastructure.paths import get_sqlite_db_path

_RUNTIME_LOCK = RLock()
_ENGINE_CACHE: dict[tuple[str, bool], Engine] = {}
_SESSION_FACTORY_CACHE: dict[tuple[str, bool], sessionmaker[Session]] = {}
_ACTIVE_SESSIONS: dict[tuple[str, bool], WeakSet[Session]] = {}
_SCHEMA_READY: set[str] = set()


def _resolve_db_path(db_path: str | None = None, *, create_parent: bool = True) -> str:
    return str(get_sqlite_db_path(db_path, create_parent=create_parent))


def _cache_key(resolved: str, *, readonly: bool) -> tuple[str, bool]:
    return (resolved, readonly)


def get_engine(db_path: str | None = None, *, readonly: bool = False) -> Engine:
    resolved = _resolve_db_path(db_path, create_parent=not readonly)
    if readonly and not Path(resolved).exists():
        raise FileNotFoundError(f"database not found: {resolved}")
    key = _cache_key(resolved, readonly=readonly)
    with _RUNTIME_LOCK:
        engine = _ENGINE_CACHE.get(key)
        if engine is None:
            engine = create_sqlite_engine(resolved, readonly=readonly)
            _ENGINE_CACHE[key] = engine
        return engine


def ensure_schema(
    engine: Engine,
    *,
    include_explicit: set[str] | None = None,
) -> list[dict[str, int | str]]:
    Base.metadata.create_all(engine)
    return migrate_database(engine, include_explicit=include_explicit)


def create_session(
    engine: Engine,
    *,
    db_path: str | None = None,
    readonly: bool = False,
) -> Session:
    resolved = _resolve_db_path(db_path, create_parent=not readonly)
    key = _cache_key(resolved, readonly=readonly)
    with _RUNTIME_LOCK:
        session_factory = _SESSION_FACTORY_CACHE.get(key)
        if session_factory is None:
            session_factory = create_session_factory(engine)
            _SESSION_FACTORY_CACHE[key] = session_factory
        session = session_factory()
        _ACTIVE_SESSIONS.setdefault(key, WeakSet()).add(session)
    return session


def prepare_database(
    db_path: str | None = None,
    *,
    include_explicit: set[str] | None = None,
) -> tuple[Engine, list[dict[str, int | str]]]:
    resolved = _resolve_db_path(db_path)
    engine = get_engine(resolved)
    requested_explicit = {key for key in (include_explicit or set()) if key}
    with _RUNTIME_LOCK:
        if not requested_explicit and resolved in _SCHEMA_READY:
            return engine, []
        applied = ensure_schema(engine, include_explicit=requested_explicit)
        _SCHEMA_READY.add(resolved)
        return engine, applied


def reset_db_runtime(db_path: str | None = None) -> None:
    resolved = _resolve_db_path(db_path, create_parent=False)
    writable_engine = None
    readonly_engine = None
    with _RUNTIME_LOCK:
        _SCHEMA_READY.discard(resolved)
        writable_sessions = _ACTIVE_SESSIONS.pop(_cache_key(resolved, readonly=False), WeakSet())
        readonly_sessions = _ACTIVE_SESSIONS.pop(_cache_key(resolved, readonly=True), WeakSet())
        writable_engine = _ENGINE_CACHE.pop(_cache_key(resolved, readonly=False), None)
        readonly_engine = _ENGINE_CACHE.pop(_cache_key(resolved, readonly=True), None)
        _SESSION_FACTORY_CACHE.pop(_cache_key(resolved, readonly=False), None)
        _SESSION_FACTORY_CACHE.pop(_cache_key(resolved, readonly=True), None)
        # Invalidate and close sessions while still holding the lock.
        # close_resets_only=True means invalidate() alone does not prevent
        # reuse, so we must also close() to fully break the session.
        for session_set in (writable_sessions, readonly_sessions):
            for session in list(session_set):
                with contextlib.suppress(Exception):
                    session.invalidate()
                with contextlib.suppress(Exception):
                    session.close()
    for engine in (writable_engine, readonly_engine):
        if engine is not None:
            engine.dispose()


def open_session(db_path: str | None = None, *, readonly: bool = False) -> Session:
    if readonly:
        engine = get_engine(db_path, readonly=True)
        return create_session(engine, db_path=db_path, readonly=True)
    engine, _applied = prepare_database(db_path)
    return create_session(engine, db_path=db_path)


def open_session_scope(db_path: str | None = None, *, readonly: bool = False) -> SessionScope:
    """Create a session scope for use with ``with open_session_scope() as session:``."""
    return SessionScope(db_path, readonly=readonly)


class SessionScope:
    """Context manager for session lifecycle: auto commit/rollback + close.

    Usage::

        with open_session_scope() as session:
            store = ClaimStore(session)
            store.add_claim(claim)
        # session auto-committed and closed
    """

    def __init__(self, db_path: str | None = None, *, readonly: bool = False) -> None:
        self._db_path = db_path
        self._readonly = readonly
        self._session: Session | None = None

    def __enter__(self) -> Session:
        self._session = open_session(self._db_path, readonly=self._readonly)
        return self._session

    def __exit__(
        self,
        exc_type: type | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        if self._session is None:
            return
        try:
            if exc_type is None and not self._readonly:
                self._session.commit()
            elif exc_type is not None:
                self._session.rollback()
        finally:
            self._session.close()
            self._session = None
