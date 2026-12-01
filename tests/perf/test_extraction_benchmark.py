"""Benchmark for process_claim_through_gate using pytest-benchmark.

Run with: pytest tests/perf/test_extraction_benchmark.py --benchmark-only -v
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from openeternal.core.memory.model import Claim
from openeternal.core.evidence.model import Evidence
from openeternal.core.extraction.pipeline import process_claim_through_gate


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_claim() -> Claim:
    return Claim(
        id="bench-claim-001",
        claim_type="preference",
        entity_key="user.food.coffee",
        content="Alice likes coffee",
        confidence=0.85,
        evidence_ids=("ev-001",),
        state="active",
        created_at="2026-06-21T00:00:00Z",
    )


@pytest.fixture
def mock_evidences() -> list[Evidence]:
    return [
        Evidence(
            id="ev-001",
            content="Alice likes coffee",
            source="manual:test",
            captured_at="2026-06-21T00:00:00Z",
            ingested_at="2026-06-21T00:00:00Z",
            type="text",
            metadata_json={},
        ),
    ]


@pytest.fixture
def mock_safety_gate() -> MagicMock:
    """Safety gate that always returns PASS."""
    gate = MagicMock()
    gate_result = MagicMock()
    gate_result.decision = "PASS"
    gate.check_claim.return_value = gate_result
    return gate


@pytest.fixture
def mock_claim_store() -> MagicMock:
    """Claim store that never finds duplicates."""
    store = MagicMock()
    store.find_exact_active_duplicate.return_value = None
    return store


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------


def test_benchmark_process_claim_through_gate(
    benchmark,
    mock_claim: Claim,
    mock_evidences: list[Evidence],
    mock_safety_gate: MagicMock,
    mock_claim_store: MagicMock,
) -> None:
    """Benchmark process_claim_through_gate with PASS gate, no duplicates."""
    result = benchmark(
        process_claim_through_gate,
        claim_store=mock_claim_store,
        safety_gate=mock_safety_gate,
        claim=mock_claim,
        evidences=mock_evidences,
    )
    claim, disposition = result
    assert disposition == "inserted"
