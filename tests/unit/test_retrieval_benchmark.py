"""Tests for retrieval benchmark metric functions."""

from __future__ import annotations

import math

from scripts.run_retrieval_benchmark import ndcg, precision_at_k, recall_at_k


class TestPrecisionAtK:
    def test_empty_retrieved(self) -> None:
        assert precision_at_k([], {"a"}, 5) == 0.0

    def test_empty_k(self) -> None:
        assert precision_at_k(["a"], {"a"}, 0) == 0.0

    def test_all_relevant(self) -> None:
        assert precision_at_k(["a", "b"], {"a", "b"}, 2) == 1.0

    def test_none_relevant(self) -> None:
        assert precision_at_k(["x", "y"], {"a", "b"}, 2) == 0.0

    def test_partial_match(self) -> None:
        assert precision_at_k(["a", "x"], {"a", "b"}, 2) == 0.5

    def test_k_larger_than_retrieved(self) -> None:
        assert precision_at_k(["a"], {"a", "b"}, 5) == 0.2

    def test_k_smaller_than_retrieved(self) -> None:
        assert precision_at_k(["a", "b", "c"], {"a"}, 1) == 1.0


class TestRecallAtK:
    def test_empty_relevant(self) -> None:
        assert recall_at_k(["a"], set(), 5) == 1.0

    def test_empty_retrieved(self) -> None:
        assert recall_at_k([], {"a"}, 5) == 0.0

    def test_full_recall(self) -> None:
        assert recall_at_k(["a", "b"], {"a", "b"}, 2) == 1.0

    def test_partial_recall(self) -> None:
        assert recall_at_k(["a"], {"a", "b"}, 2) == 0.5

    def test_no_overlap(self) -> None:
        assert recall_at_k(["x", "y"], {"a", "b"}, 2) == 0.0

    def test_k_larger_than_retrieved(self) -> None:
        assert recall_at_k(["a"], {"a", "b"}, 5) == 0.5


class TestNDCG:
    def test_empty_relevant(self) -> None:
        assert ndcg(["a", "b"], set(), 5) == 1.0

    def test_empty_retrieved(self) -> None:
        assert ndcg([], {"a"}, 5) == 0.0

    def test_all_relevant_at_top(self) -> None:
        result = ndcg(["a", "b"], {"a", "b"}, 2)
        assert result == 1.0

    def test_relevant_at_bottom(self) -> None:
        # "a" is relevant but at position 1 (0-indexed), "x" is not relevant at position 0
        # DCG = 0/log2(2) + 1/log2(3) ≈ 0.631
        # ideal: 1/log2(2) + 0/log2(3) = 1.0
        result = ndcg(["x", "a"], {"a"}, 2)
        expected_dcg = 0 / math.log2(2) + 1 / math.log2(3)
        expected_ideal = 1 / math.log2(2) + 0 / math.log2(3)
        assert abs(result - expected_dcg / expected_ideal) < 1e-6

    def test_no_overlap(self) -> None:
        result = ndcg(["x", "y"], {"a", "b"}, 2)
        assert result == 0.0

    def test_single_relevant_first(self) -> None:
        result = ndcg(["a", "x", "y"], {"a"}, 3)
        assert result == 1.0

    def test_single_relevant_last(self) -> None:
        # "a" at position 2: DCG = 1/log2(4) = 0.5
        # ideal: 1/log2(2) = 1.0
        result = ndcg(["x", "y", "a"], {"a"}, 3)
        expected_dcg = 1 / math.log2(4)
        expected_ideal = 1 / math.log2(2)
        assert abs(result - expected_dcg / expected_ideal) < 1e-6
