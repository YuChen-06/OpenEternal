"""Tests for idle detection scheduler (should_run)."""

from __future__ import annotations

from openeternal.core.memory.scheduler import should_run


class TestShouldRun:
    def test_no_last_cycle_runs_immediately(self) -> None:
        """First run: no last_cycle_at → should run."""
        assert should_run(
            now_iso="2026-05-27T12:00:00Z",
            last_cycle_at=None,
            interval_seconds=3600,
        )

    def test_interval_not_elapsed_blocks(self) -> None:
        """Less than interval since last cycle → should not run."""
        assert not should_run(
            now_iso="2026-05-27T12:30:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
        )

    def test_interval_elapsed_passes(self) -> None:
        """Exactly interval since last cycle → should run."""
        assert should_run(
            now_iso="2026-05-27T13:00:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
        )

    def test_recent_claim_blocks(self) -> None:
        """Recent claim insertion → cooldown not elapsed → block."""
        assert not should_run(
            now_iso="2026-05-27T13:00:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at="2026-05-27T12:58:00Z",
            claim_cooldown_seconds=300,
        )

    def test_old_claim_passes(self) -> None:
        """Old claim insertion → cooldown elapsed → should run."""
        assert should_run(
            now_iso="2026-05-27T13:10:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at="2026-05-27T12:00:00Z",
            claim_cooldown_seconds=300,
        )

    def test_no_claims_passes(self) -> None:
        """No claims at all → no cooldown → should run."""
        assert should_run(
            now_iso="2026-05-27T13:00:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at=None,
        )

    def test_both_gates_must_pass(self) -> None:
        """Interval passed but claim cooldown not → blocked."""
        assert not should_run(
            now_iso="2026-05-27T13:00:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at="2026-05-27T12:59:00Z",
            claim_cooldown_seconds=300,
        )

    def test_custom_interval(self) -> None:
        """Non-default interval."""
        assert not should_run(
            now_iso="2026-05-27T12:05:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=600,
        )
        assert should_run(
            now_iso="2026-05-27T12:10:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=600,
        )

    def test_custom_cooldown(self) -> None:
        """Non-default claim cooldown."""
        assert not should_run(
            now_iso="2026-05-27T13:00:00Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at="2026-05-27T12:59:30Z",
            claim_cooldown_seconds=60,
        )
        assert should_run(
            now_iso="2026-05-27T13:01:01Z",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
            last_claim_at="2026-05-27T13:00:00Z",
            claim_cooldown_seconds=60,
        )

    def test_iso_with_offset(self) -> None:
        """ISO strings with timezone offset work correctly."""
        assert should_run(
            now_iso="2026-05-27T21:00:00+08:00",
            last_cycle_at="2026-05-27T12:00:00Z",
            interval_seconds=3600,
        )
