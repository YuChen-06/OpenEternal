from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from openeternal.infrastructure.db.migrations import apply_migrations

_wal_set: set[str] = set()


def _set_sqlite_pragmas(
    dbapi_conn: sqlite3.Connection,
    _conn_record: Any,
    *,
    readonly: bool = False,
) -> None:
    """Ensure critical SQLite PRAGMAs for integrity and concurrency.

    - foreign_keys=ON: enforce FK constraints at runtime
    - journal_mode=WAL: better concurrency for readers/writers
    - busy_timeout=5000 ms: avoid transient 'database is locked'
    - synchronous=NORMAL (with WAL): balance durability and performance
    """
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA foreign_keys = ON")
        foreign_keys = cur.execute("PRAGMA foreign_keys").fetchone()
        if not foreign_keys or int(foreign_keys[0]) != 1:
            raise RuntimeError("sqlite foreign_keys pragma did not stay enabled")

        cur.execute("PRAGMA busy_timeout = 5000")
        if readonly:
            cur.execute("PRAGMA query_only = ON")
            query_only = cur.execute("PRAGMA query_only").fetchone()
            if not query_only or int(query_only[0]) != 1:
                raise RuntimeError("sqlite query_only pragma did not stay enabled")
        else:
            # WAL is persistent per database file - only set once per unique path
            db_rows = cur.execute("PRAGMA database_list").fetchall()
            db_file_path = db_rows[0][2] if db_rows else ":memory:"
            if db_file_path not in _wal_set:
                cur.execute("PRAGMA journal_mode = WAL")
                _wal_set.add(db_file_path)
            # NORMAL is recommended with WAL for most apps.
            cur.execute("PRAGMA synchronous = NORMAL")
            # Cache size: 8MB (negative = KB). Personal tool with FTS5 + JSON TEXT columns.
            cur.execute("PRAGMA cache_size = -8000")
            # Temp tables in memory (small dataset, no contention).
            cur.execute("PRAGMA temp_store = MEMORY")
            # Memory-mapped I/O: 256MB. Dramatically improves read performance.
            cur.execute("PRAGMA mmap_size = 268435456")
    finally:
        cur.close()


def create_sqlite_engine(db_path: str, *, readonly: bool = False) -> Engine:
    p = Path(db_path).expanduser().resolve()
    if readonly:
        uri = f"{p.as_uri()}?mode=ro"
        engine = create_engine(
            "sqlite://",
            creator=lambda: sqlite3.connect(uri, uri=True, check_same_thread=False),
            poolclass=NullPool,
            future=True,
        )
    else:
        # FastAPI runs sync dependency enter/exit in worker threads. SQLite
        # connections therefore must be safe to return/close across threads.
        engine = create_engine(
            f"sqlite:///{p.as_posix()}",
            connect_args={"check_same_thread": False},
            future=True,
        )
    # Apply PRAGMAs on every new DB-API connection
    event.listen(
        engine,
        "connect",
        lambda dbapi_conn, conn_record: _set_sqlite_pragmas(
            dbapi_conn,
            conn_record,
            readonly=readonly,
        ),
    )  # type: ignore[arg-type]
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        close_resets_only=True,
        future=True,
    )


def migrate_database(
    engine: Engine,
    *,
    include_explicit: set[str] | None = None,
) -> list[dict[str, int | str]]:
    """应用仓库内版本化迁移。"""
    return apply_migrations(engine, include_explicit=include_explicit)
