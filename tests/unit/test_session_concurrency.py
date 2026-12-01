"""Tests for session concurrency safety.

Verifies that open_session_scope() and ServiceContext handle multi-threaded
access correctly: no session leakage, proper isolation, auto commit/rollback.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from sqlalchemy import text

from openeternal.core.evidence.factory import new_evidence
from openeternal.infrastructure.db.connection import (
    open_session_scope,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.interfaces.service import ServiceContext
from openeternal.utils.time import utc_now_iso


@pytest.fixture(autouse=True)
def _reset_runtime(tmp_path: Path):
    """Reset DB runtime caches between tests."""
    yield
    reset_db_runtime()


class TestSessionScopeConcurrency:
    """Verify open_session_scope() is safe under concurrent access."""

    def test_concurrent_writes_no_interference(self, tmp_path: Path) -> None:
        """Multiple threads writing concurrently should not interfere."""
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        errors: list[Exception] = []
        n_threads = 8

        def write_evidence(thread_id: int) -> None:
            try:
                with open_session_scope(db_path) as session:
                    store = EvidenceStore(session)
                    ev = new_evidence(
                        content=f"Thread {thread_id} content",
                        source=f"test:thread:{thread_id}",
                        captured_at=utc_now_iso(),
                        ingested_at=utc_now_iso(),
                        type="text",
                        metadata_json={"thread_id": thread_id},
                    )
                    store.upsert_many([ev])
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=write_evidence, args=(i,)) for i in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == [], f"Concurrent write errors: {errors}"

        # Verify all writes committed
        with open_session_scope(db_path, readonly=True) as session:
            store = EvidenceStore(session)
            results = store.search(query="Thread", limit=n_threads + 5)
            assert len(results) == n_threads

    def test_concurrent_read_write_isolation(self, tmp_path: Path) -> None:
        """Readers and writers should not block each other."""
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        # Seed initial data
        with open_session_scope(db_path) as session:
            store = EvidenceStore(session)
            ev = new_evidence(
                content="Initial evidence",
                source="test:seed",
                captured_at=utc_now_iso(),
                ingested_at=utc_now_iso(),
                type="text",
                metadata_json={},
            )
            store.upsert_many([ev])

        errors: list[Exception] = []
        read_counts: list[int] = []

        def reader() -> None:
            try:
                with open_session_scope(db_path, readonly=True) as session:
                    store = EvidenceStore(session)
                    results = store.search(query="evidence", limit=100)
                    read_counts.append(len(results))
            except Exception as exc:
                errors.append(exc)

        def writer(thread_id: int) -> None:
            try:
                with open_session_scope(db_path) as session:
                    store = EvidenceStore(session)
                    ev = new_evidence(
                        content=f"Writer {thread_id}",
                        source=f"test:writer:{thread_id}",
                        captured_at=utc_now_iso(),
                        ingested_at=utc_now_iso(),
                        type="text",
                        metadata_json={},
                    )
                    store.upsert_many([ev])
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=reader),
            threading.Thread(target=writer, args=(0,)),
            threading.Thread(target=reader),
            threading.Thread(target=writer, args=(1,)),
            threading.Thread(target=reader),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == [], f"Concurrent read/write errors: {errors}"
        # All reads should succeed (count >= 1)
        assert all(c >= 1 for c in read_counts)

    def test_rollback_isolation(self, tmp_path: Path) -> None:
        """A failing thread should rollback without affecting other threads."""
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        errors: list[Exception] = []
        success_count = [0]
        lock = threading.Lock()

        def successful_write(thread_id: int) -> None:
            try:
                with open_session_scope(db_path) as session:
                    store = EvidenceStore(session)
                    ev = new_evidence(
                        content=f"Success {thread_id}",
                        source=f"test:success:{thread_id}",
                        captured_at=utc_now_iso(),
                        ingested_at=utc_now_iso(),
                        type="text",
                        metadata_json={},
                    )
                    store.upsert_many([ev])
                with lock:
                    success_count[0] += 1
            except Exception as exc:
                errors.append(exc)

        def failing_write() -> None:
            try:
                with open_session_scope(db_path) as session:
                    # Execute a raw SQL that will be rolled back
                    session.execute(
                        text("INSERT INTO evidence (id, source, content, captured_at, ingested_at, type, metadata_json, is_deleted) VALUES ('fail-id', 'test:fail', 'Will fail', '', '', 'text', '{}', 0)")
                    )
                    raise ValueError("intentional failure")
            except ValueError:
                pass  # Expected
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=successful_write, args=(0,)),
            threading.Thread(target=failing_write),
            threading.Thread(target=successful_write, args=(1,)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        assert success_count[0] == 2

        # Verify only successful writes persisted
        with open_session_scope(db_path, readonly=True) as session:
            store = EvidenceStore(session)
            results = store.search(query="Success", limit=10)
            assert len(results) == 2
            fail_results = store.search(query="Will fail", limit=10)
            assert len(fail_results) == 0


class TestServiceContextConcurrency:
    """Verify ServiceContext is safe under concurrent access."""

    def test_concurrent_service_context_operations(self, tmp_path: Path) -> None:
        """Multiple threads using ServiceContext concurrently."""
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        errors: list[Exception] = []

        def search_and_write(thread_id: int) -> None:
            try:
                with ServiceContext(db_path) as ctx:
                    from openeternal.core.memory import Claim, ClaimState

                    now = utc_now_iso()
                    claim = Claim(
                        id=f"claim-{thread_id}",
                        claim_type="fact",
                        entity_key="person:test",
                        content=f"Thread {thread_id} fact",
                        confidence=0.8,
                        evidence_ids=(f"ev-{thread_id}",),
                        state=ClaimState.ACTIVE,
                        created_at=now,
                    )
                    ctx.claim_store.insert(claim)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=search_and_write, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []

    def test_service_context_readonly_concurrent(self, tmp_path: Path) -> None:
        """Multiple readonly ServiceContext instances concurrently."""
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        errors: list[Exception] = []
        results: list[int] = []
        lock = threading.Lock()

        def readonly_query() -> None:
            try:
                with ServiceContext(db_path, readonly=True) as ctx:
                    result = ctx.list_claims()
                    with lock:
                        results.append(result.data["count"])
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=readonly_query) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        assert len(results) == 10
        assert all(r == 0 for r in results)  # Empty DB
