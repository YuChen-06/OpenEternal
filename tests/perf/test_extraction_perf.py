"""Performance baseline for the memory extraction pipeline.

Measures extraction throughput with a mock LLM gateway at various batch
sizes (10, 50, 100 evidence items). Compares sequential vs concurrent
extraction. All tests use in-memory mock LLM -- no real API calls.

Run with: pytest tests/perf/test_extraction_perf.py -v --tb=short
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import pytest

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.extractor import MemoryExtractor
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# Mock LLM gateway
# ---------------------------------------------------------------------------


@dataclass
class _FakeResponse:
    content: str


class _MockGateway:
    """Synchronous mock LLM that returns deterministic claims.

    Tracks call count and total latency for assertions.
    """

    def __init__(
        self, *, latency_s: float = 0.0, fail_rate: float = 0.0
    ) -> None:
        self._latency_s = latency_s
        self._fail_rate = fail_rate
        self.call_count = 0
        self.total_latency = 0.0

    async def generate(
        self, prompt: str, **_: object
    ) -> _FakeResponse:
        self.call_count += 1
        if self._latency_s > 0:
            await asyncio.sleep(self._latency_s)
        # Return a single claim per evidence
        claim = {
            "claim_type": "preference",
            "entity_key": "user.food.coffee",
            "content": f"Claim from evidence item {self.call_count}",
            "confidence": 0.85,
        }
        return _FakeResponse(content=json.dumps([claim], ensure_ascii=False))


class _SlowGateway(_MockGateway):
    """Gateway that simulates LLM latency (0.05s per call)."""

    def __init__(self) -> None:
        super().__init__(latency_s=0.05)


class _FastGateway(_MockGateway):
    """Gateway with near-zero latency."""

    def __init__(self) -> None:
        super().__init__(latency_s=0.0)


# ---------------------------------------------------------------------------
# Evidence factories
# ---------------------------------------------------------------------------


def _make_evidence(n: int) -> list[Evidence]:
    """Create n evidence items for extraction testing."""
    now = utc_now_iso()
    return [
        new_evidence(
            content=f"Evidence item {i}: Alice likes coffee and works at Google. "
            f"Today she went to the park with Bob.",
            source=f"test://perf/{i}",
            captured_at=now,
            ingested_at=now,
            type="text",
            metadata_json={"index": i},
        )
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# Tests: single extraction latency
# ---------------------------------------------------------------------------


class TestSingleExtractionLatency:
    """Measure time for a single evidence extraction."""

    def test_single_evidence_fast_gateway(self) -> None:
        gw = _FastGateway()
        extractor = MemoryExtractor(gw, min_confidence=0.5)
        evidence = _make_evidence(1)

        t0 = time.perf_counter()
        result = asyncio.run(extractor.extract(evidence[0]))
        elapsed = time.perf_counter() - t0

        assert len(result.claims) >= 1
        assert elapsed < 1.0  # Should be near-instant with mock
        assert gw.call_count == 1


# ---------------------------------------------------------------------------
# Tests: batch extraction throughput
# ---------------------------------------------------------------------------


class TestBatchExtractionThroughput:
    """Measure batch extraction at various sizes."""

    @pytest.mark.parametrize("batch_size", [10, 50, 100])
    def test_extract_many_latency(self, batch_size: int) -> None:
        gw = _SlowGateway()
        extractor = MemoryExtractor(gw, min_confidence=0.5, max_concurrency=5)
        evidence = _make_evidence(batch_size)

        t0 = time.perf_counter()
        results, _scores = asyncio.run(
            extractor.extract_many(evidence, min_score=0.0)
        )
        elapsed = time.perf_counter() - t0

        assert len(results) == batch_size
        assert gw.call_count == batch_size
        # With concurrency=5 and 0.05s latency per call:
        # 10 items -> ~0.1s, 50 items -> ~0.5s, 100 items -> ~1.0s
        # Allow generous margin for CI
        max_expected = batch_size * 0.05 / 5 * 3  # 3x safety margin
        assert elapsed < max(max_expected, 2.0), (
            f"Batch of {batch_size} took {elapsed:.2f}s, expected < {max_expected:.2f}s"
        )

    @pytest.mark.parametrize("batch_size", [10, 50])
    def test_extract_many_success_rate(self, batch_size: int) -> None:
        gw = _FastGateway()
        extractor = MemoryExtractor(gw, min_confidence=0.5, max_concurrency=10)
        evidence = _make_evidence(batch_size)

        results, _scores = asyncio.run(
            extractor.extract_many(evidence, min_score=0.0)
        )

        # All extractions should succeed with mock gateway
        successes = sum(1 for r in results if not r.parse_errors)
        assert successes == batch_size
        # Each should produce at least one claim
        total_claims = sum(len(r.claims) for r in results)
        assert total_claims == batch_size


# ---------------------------------------------------------------------------
# Tests: sequential vs concurrent comparison
# ---------------------------------------------------------------------------


class TestSequentialVsConcurrent:
    """Compare sequential (max_concurrency=1) vs concurrent extraction."""

    def test_concurrent_faster_than_sequential(self) -> None:
        """With a slow gateway, concurrent should be significantly faster."""
        n = 20
        evidence = _make_evidence(n)

        # Sequential: max_concurrency=1
        gw_seq = _SlowGateway()
        ext_seq = MemoryExtractor(gw_seq, min_confidence=0.5, max_concurrency=1)
        t0 = time.perf_counter()
        asyncio.run(
            ext_seq.extract_many(evidence, min_score=0.0)
        )
        seq_time = time.perf_counter() - t0

        # Concurrent: max_concurrency=10
        gw_conc = _SlowGateway()
        ext_conc = MemoryExtractor(gw_conc, min_confidence=0.5, max_concurrency=10)
        t0 = time.perf_counter()
        asyncio.run(
            ext_conc.extract_many(evidence, min_score=0.0)
        )
        conc_time = time.perf_counter() - t0

        # Concurrent should be at least 2x faster with 20 items and concurrency=10
        speedup = seq_time / conc_time if conc_time > 0 else float("inf")
        assert speedup >= 1.5, (
            f"Concurrent ({conc_time:.2f}s) should be faster than "
            f"sequential ({seq_time:.2f}s), speedup={speedup:.1f}x"
        )

    def test_concurrent_preserves_all_results(self) -> None:
        """Concurrent extraction should produce same count of results."""
        n = 30
        evidence = _make_evidence(n)

        gw = _FastGateway()
        ext = MemoryExtractor(gw, min_confidence=0.5, max_concurrency=10)
        results, _scores = asyncio.run(
            ext.extract_many(evidence, min_score=0.0)
        )

        assert len(results) == n
        total_claims = sum(len(r.claims) for r in results)
        assert total_claims == n


# ---------------------------------------------------------------------------
# Tests: scorer pre-filtering impact
# ---------------------------------------------------------------------------


class TestScorerFiltering:
    """Test that scorer pre-filtering reduces extraction work."""

    def test_scoring_overhead_is_bounded(self) -> None:
        """Scoring 100 items should complete in under 1 second."""
        from openeternal.core.evidence.scorer import EvidenceScorer

        evidence = _make_evidence(100)
        scorer = EvidenceScorer()

        t0 = time.perf_counter()
        scores, passing = scorer.score_many(evidence, min_score=0.0)
        elapsed = time.perf_counter() - t0

        assert len(scores) == 100
        assert elapsed < 1.0

    def test_min_score_reduces_extraction_load(self) -> None:
        """With a high min_score, fewer items should be extracted."""
        from openeternal.core.evidence.scorer import EvidenceScorer

        evidence = _make_evidence(50)
        scorer = EvidenceScorer()
        gw = _FastGateway()
        extractor = MemoryExtractor(gw, min_confidence=0.5, scorer=scorer)

        # All pass with min_score=0
        results_all, scores_all = asyncio.run(
            extractor.extract_many(evidence, min_score=0.0)
        )
        calls_all = gw.call_count

        # Reset
        gw.call_count = 0

        # Some may be filtered with higher min_score
        results_filtered, scores_filtered = asyncio.run(
            extractor.extract_many(evidence, min_score=0.5)
        )
        calls_filtered = gw.call_count

        # Filtered should make fewer or equal LLM calls
        assert calls_filtered <= calls_all


# ---------------------------------------------------------------------------
# Tests: throughput summary
# ---------------------------------------------------------------------------


class TestThroughputSummary:
    """Print a summary of extraction throughput for different batch sizes."""

    def test_print_throughput_summary(self, capsys: pytest.CaptureFixture) -> None:
        sizes = [10, 50, 100]
        results_summary: list[dict[str, Any]] = []

        for n in sizes:
            gw = _FastGateway()
            ext = MemoryExtractor(gw, min_confidence=0.5, max_concurrency=10)
            evidence = _make_evidence(n)

            t0 = time.perf_counter()
            batch_results, _scores = asyncio.run(
                ext.extract_many(evidence, min_score=0.0)
            )
            elapsed = time.perf_counter() - t0
            throughput = n / elapsed if elapsed > 0 else 0

            results_summary.append({
                "batch_size": n,
                "time_s": round(elapsed, 3),
                "throughput": round(throughput, 1),
                "llm_calls": gw.call_count,
            })

        # Print summary for CI output
        print("\n--- Extraction Throughput Summary ---")
        for r in results_summary:
            print(
                f"  batch={r['batch_size']:>3d}  "
                f"time={r['time_s']:.3f}s  "
                f"throughput={r['throughput']:.0f}/s  "
                f"llm_calls={r['llm_calls']}"
            )

        # Basic sanity: all should complete
        assert len(results_summary) == 3
        for r in results_summary:
            assert r["throughput"] > 0
