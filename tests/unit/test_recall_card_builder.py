"""Unit tests for RecallCardBuilder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

from openeternal.core.recall.answer_contract import (
    CONFLICT_DETECTED,
    FLAGGED_SUPPORT_ONLY,
    INACTIVE_OR_INCORRECT_SUPPORT_ONLY,
    MISSING_PROVENANCE_EVIDENCE,
    NO_ACTIVE_CLAIM_SUPPORT,
    PARTIAL_CONFLICT,
    PARTIAL_SUPPORT,
    RecallAnswerMode,
)
from openeternal.core.recall.recall_card_builder import RecallCardBuilder

# ---------------------------------------------------------------------------
# Stub row types
# ---------------------------------------------------------------------------


@dataclass
class FakeClaimRow:
    id: str
    state: str = "active"
    entity_key: str = "person:test"
    evidence_ids: list[str] = field(default_factory=list)

    def evidence_ids_list(self) -> list[str]:
        return list(self.evidence_ids)


# ---------------------------------------------------------------------------
# build_conflict_receipt
# ---------------------------------------------------------------------------


def test_build_conflict_receipt_returns_none_when_no_graph_store() -> None:
    result = RecallCardBuilder.build_conflict_receipt(["c1"], graph_store=None)
    assert result is None


def test_build_conflict_receipt_returns_none_when_no_conflicts() -> None:
    store = MagicMock()
    store.summarize_conflicts.return_value = []
    result = RecallCardBuilder.build_conflict_receipt(["c1"], graph_store=store)
    assert result is None


def test_build_conflict_receipt_returns_first_conflict_summary() -> None:
    store = MagicMock()
    store.summarize_conflicts.return_value = [
        {
            "counterparty_claim_id": "c2",
            "counterparty_claim": {"content": "opposite"},
            "relation_ids": ["r1"],
            "distance": 1,
            "conflict_count": 2,
            "max_confidence": 0.8,
            "summary": "conflict summary",
        },
    ]
    result = RecallCardBuilder.build_conflict_receipt(["c1"], graph_store=store)
    assert result is not None
    assert result["grounded_claim_id"] == "c1"
    assert result["counterparty_claim_id"] == "c2"
    assert result["conflict_count"] == 2


def test_build_conflict_receipt_deduplicates_claim_ids() -> None:
    store = MagicMock()
    store.summarize_conflicts.return_value = []
    RecallCardBuilder.build_conflict_receipt(["c1", "c1", "c1"], graph_store=store)
    # Should only call once for deduplicated id
    store.summarize_conflicts.assert_called_once_with("c1")


def test_build_conflict_receipt_skips_empty_ids() -> None:
    store = MagicMock()
    store.summarize_conflicts.return_value = []
    RecallCardBuilder.build_conflict_receipt(["", "  ", "c1"], graph_store=store)
    store.summarize_conflicts.assert_called_once_with("c1")


# ---------------------------------------------------------------------------
# _partition_conflicting_claims
# ---------------------------------------------------------------------------


def test_partition_returns_all_non_conflicting_when_no_store() -> None:
    conflicting, non_conflicting = RecallCardBuilder._partition_conflicting_claims(
        ["c1", "c2"],
        graph_store=None,
    )
    assert conflicting == []
    assert sorted(non_conflicting) == ["c1", "c2"]


def test_partition_splits_conflicting_and_non_conflicting() -> None:
    store = MagicMock()

    def mock_summarize(claim_id: str) -> list[dict[str, Any]]:
        if claim_id == "c1":
            return [{"counterparty_claim_id": "c2"}]
        return []

    store.summarize_conflicts.side_effect = mock_summarize

    conflicting, non_conflicting = RecallCardBuilder._partition_conflicting_claims(
        ["c1", "c2"],
        graph_store=store,
    )
    assert conflicting == ["c1"]
    assert non_conflicting == ["c2"]


# ---------------------------------------------------------------------------
# build_answer_contract -- grounded path
# ---------------------------------------------------------------------------


def test_build_answer_contract_grounded_when_no_conflicts() -> None:
    """GROUNDED mode when active claims have visible evidence and no conflicts."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    row = FakeClaimRow(id="c1", evidence_ids=["e1"])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[row],
        active_claim_rows=[row],
        matched_evidence_rows=[],
        visible_evidence_ids={"e1"},
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.GROUNDED.value
    assert "c1" in contract.grounded_claim_ids
    assert "e1" in contract.grounded_evidence_ids


# ---------------------------------------------------------------------------
# build_answer_contract -- conflict paths
# ---------------------------------------------------------------------------


def test_build_answer_contract_refused_when_all_conflicting() -> None:
    """REFUSED with CONFLICT_DETECTED when all grounded claims conflict."""
    store = MagicMock()
    store.summarize_conflicts.return_value = [
        {
            "counterparty_claim_id": "c2",
            "counterparty_claim": {},
            "relation_ids": [],
            "distance": 1,
            "conflict_count": 1,
            "max_confidence": 0.5,
            "summary": "",
        },
    ]

    row = FakeClaimRow(id="c1", evidence_ids=["e1"])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[row],
        active_claim_rows=[row],
        matched_evidence_rows=[],
        visible_evidence_ids={"e1"},
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.REFUSED.value
    assert CONFLICT_DETECTED in contract.reason_codes
    assert contract.conflict_detected is True


def test_build_answer_contract_grounded_with_partial_conflict() -> None:
    """GROUNDED with PARTIAL_CONFLICT when some claims conflict."""
    store = MagicMock()

    def mock_summarize(claim_id: str) -> list[dict[str, Any]]:
        if claim_id == "c1":
            return [
                {
                    "counterparty_claim_id": "cX",
                    "counterparty_claim": {},
                    "relation_ids": [],
                    "distance": 1,
                    "conflict_count": 1,
                    "max_confidence": 0.5,
                    "summary": "",
                }
            ]
        return []

    store.summarize_conflicts.side_effect = mock_summarize

    row1 = FakeClaimRow(id="c1", evidence_ids=["e1"])
    row2 = FakeClaimRow(id="c2", evidence_ids=["e1"])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[row1, row2],
        active_claim_rows=[row1, row2],
        matched_evidence_rows=[],
        visible_evidence_ids={"e1"},
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.GROUNDED.value
    assert PARTIAL_CONFLICT in contract.reason_codes
    assert contract.conflict_detected is True


# ---------------------------------------------------------------------------
# build_answer_contract -- fallback speculative paths
# ---------------------------------------------------------------------------


def test_build_answer_contract_speculative_with_fallback_claims() -> None:
    """SPECULATIVE when no grounded claims but fallback rows match."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    row = FakeClaimRow(id="fb1", evidence_ids=["e1"])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[],
        active_claim_rows=[],
        matched_evidence_rows=[],
        visible_evidence_ids={"e1"},
        graph_store=store,
        fallback_active_claim_rows=[row],
    )
    assert contract.mode == RecallAnswerMode.SPECULATIVE.value
    assert PARTIAL_SUPPORT in contract.reason_codes


def test_build_answer_contract_speculative_flagged_only() -> None:
    """SPECULATIVE with FLAGGED_SUPPORT_ONLY when only flagged claims exist."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    row = FakeClaimRow(id="c1", state="flagged", evidence_ids=[])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[row],
        active_claim_rows=[],
        matched_evidence_rows=[],
        visible_evidence_ids=set(),
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.SPECULATIVE.value
    assert FLAGGED_SUPPORT_ONLY in contract.reason_codes


def test_build_answer_contract_refused_inactive_claims() -> None:
    """REFUSED with INACTIVE_OR_INCORRECT_SUPPORT_ONLY for inactive rows."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    row = FakeClaimRow(id="c1", state="incorrect", evidence_ids=[])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[row],
        active_claim_rows=[],
        matched_evidence_rows=[],
        visible_evidence_ids=set(),
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.REFUSED.value
    assert INACTIVE_OR_INCORRECT_SUPPORT_ONLY in contract.reason_codes


def test_build_answer_contract_refused_no_active_support() -> None:
    """REFUSED with NO_ACTIVE_CLAIM_SUPPORT when nothing matches."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[],
        active_claim_rows=[],
        matched_evidence_rows=[],
        visible_evidence_ids=set(),
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.REFUSED.value
    assert NO_ACTIVE_CLAIM_SUPPORT in contract.reason_codes


def test_build_answer_contract_refused_missing_provenance() -> None:
    """REFUSED with MISSING_PROVENANCE_EVIDENCE when active claims lack visible evidence."""
    store = MagicMock()
    store.summarize_conflicts.return_value = []

    row = FakeClaimRow(id="c1", evidence_ids=["e_hidden"])
    contract = RecallCardBuilder.build_answer_contract(
        relevant_claim_rows=[],
        active_claim_rows=[row],
        matched_evidence_rows=[],
        visible_evidence_ids=set(),  # no visible evidence
        graph_store=store,
    )
    assert contract.mode == RecallAnswerMode.REFUSED.value
    assert MISSING_PROVENANCE_EVIDENCE in contract.reason_codes
