"""Unit tests for recall answer contract module."""

from __future__ import annotations

from openeternal.core.recall.answer_contract import (
    CONFLICT_DETECTED,
    DELETED_SUPPORT_ONLY,
    FLAGGED_SUPPORT_ONLY,
    INACTIVE_OR_INCORRECT_SUPPORT_ONLY,
    INFERRED_ONLY_SUPPORT,
    MISSING_PROVENANCE_EVIDENCE,
    NO_ACTIVE_CLAIM_SUPPORT,
    PARTIAL_CONFLICT,
    PARTIAL_SUPPORT,
    RecallAnswerMode,
    build_answer_contract,
    extend_answer_contract,
)

# ---------------------------------------------------------------------------
# RecallAnswerMode enum
# ---------------------------------------------------------------------------


def test_recall_answer_mode_values() -> None:
    assert RecallAnswerMode.GROUNDED.value == "grounded"
    assert RecallAnswerMode.SPECULATIVE.value == "speculative"
    assert RecallAnswerMode.REFUSED.value == "refused"


# ---------------------------------------------------------------------------
# build_answer_contract -- grounded
# ---------------------------------------------------------------------------


def test_build_grounded_contract() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        reason_codes=[NO_ACTIVE_CLAIM_SUPPORT],
        grounded_claim_ids=["c1", "c2"],
        grounded_evidence_ids=["e1"],
    )
    assert contract.mode == "grounded"
    assert NO_ACTIVE_CLAIM_SUPPORT in contract.reason_codes
    assert contract.grounded_claim_ids == ["c1", "c2"]
    assert contract.grounded_evidence_ids == ["e1"]
    assert contract.speculative_claim_ids == []
    assert contract.conflict_detected is False
    assert contract.conflict_receipt is None


# ---------------------------------------------------------------------------
# build_answer_contract -- speculative
# ---------------------------------------------------------------------------


def test_build_speculative_contract() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.SPECULATIVE,
        reason_codes=[INFERRED_ONLY_SUPPORT],
        speculative_claim_ids=["s1"],
        speculative_notes=["low evidence"],
    )
    assert contract.mode == "speculative"
    assert contract.speculative_claim_ids == ["s1"]
    assert contract.speculative_notes == ["low evidence"]


# ---------------------------------------------------------------------------
# build_answer_contract -- refused
# ---------------------------------------------------------------------------


def test_build_refused_contract() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.REFUSED,
        reason_codes=[MISSING_PROVENANCE_EVIDENCE],
    )
    assert contract.mode == "refused"
    assert contract.grounded_claim_ids == []
    assert contract.speculative_claim_ids == []


# ---------------------------------------------------------------------------
# Conflict fields
# ---------------------------------------------------------------------------


def test_build_contract_with_conflict() -> None:
    receipt = {"conflicting_claims": ["c3", "c4"], "resolution": "pending"}
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        reason_codes=[CONFLICT_DETECTED],
        conflict_detected=True,
        conflict_receipt=receipt,
    )
    assert contract.conflict_detected is True
    assert contract.conflict_receipt == receipt


def test_build_contract_with_none_conflict_receipt() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        conflict_receipt=None,
    )
    assert contract.conflict_receipt is None


def test_build_contract_strips_none_from_conflict_receipt() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        conflict_receipt={"a": 1, "b": None, "c": "val"},
    )
    assert contract.conflict_receipt is not None
    assert "a" in contract.conflict_receipt
    assert "b" not in contract.conflict_receipt
    assert contract.conflict_receipt["c"] == "val"


def test_build_contract_empty_receipt_becomes_none() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        conflict_receipt={},
    )
    assert contract.conflict_receipt is None


# ---------------------------------------------------------------------------
# Dedup and sorting
# ---------------------------------------------------------------------------


def test_sorted_unique_deduplicates_and_sorts() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        grounded_claim_ids=["c3", "c1", "c2", "c1"],
    )
    assert contract.grounded_claim_ids == ["c1", "c2", "c3"]


def test_sorted_unique_filters_empty_strings() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        reason_codes=["", "  ", "valid", ""],
    )
    assert contract.reason_codes == ["valid"]


def test_stable_unique_notes_preserves_insertion_order() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.SPECULATIVE,
        speculative_notes=["z first", "a second", "z first", "b third"],
    )
    assert contract.speculative_notes == ["z first", "a second", "b third"]


def test_stable_unique_notes_strips_whitespace() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.SPECULATIVE,
        speculative_notes=["  note  ", "note", "other"],
    )
    assert contract.speculative_notes == ["note", "other"]


# ---------------------------------------------------------------------------
# extend_answer_contract
# ---------------------------------------------------------------------------


def test_extend_answer_contract_merges_reason_codes() -> None:
    base = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        reason_codes=[NO_ACTIVE_CLAIM_SUPPORT],
        grounded_claim_ids=["c1"],
    )
    extended = extend_answer_contract(
        base,
        reason_codes=[PARTIAL_SUPPORT],
        speculative_notes=["extra note"],
    )
    assert extended.mode == "grounded"
    assert NO_ACTIVE_CLAIM_SUPPORT in extended.reason_codes
    assert PARTIAL_SUPPORT in extended.reason_codes
    assert extended.grounded_claim_ids == ["c1"]
    assert extended.speculative_notes == ["extra note"]


def test_extend_answer_contract_preserves_existing_notes() -> None:
    base = build_answer_contract(
        mode=RecallAnswerMode.SPECULATIVE,
        speculative_notes=["old note"],
    )
    extended = extend_answer_contract(base, speculative_notes=["new note"])
    assert "old note" in extended.speculative_notes
    assert "new note" in extended.speculative_notes


def test_extend_answer_contract_with_no_new_data() -> None:
    base = build_answer_contract(
        mode=RecallAnswerMode.REFUSED,
        reason_codes=[MISSING_PROVENANCE_EVIDENCE],
    )
    extended = extend_answer_contract(base)
    assert extended.mode == base.mode
    assert extended.reason_codes == base.reason_codes


# ---------------------------------------------------------------------------
# to_dict serialization
# ---------------------------------------------------------------------------


def test_to_dict_roundtrip() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.GROUNDED,
        reason_codes=[CONFLICT_DETECTED],
        grounded_claim_ids=["c1"],
        grounded_evidence_ids=["e1"],
        conflict_detected=True,
        conflict_receipt={"key": "value"},
    )
    d = contract.to_dict()
    assert d["mode"] == "grounded"
    assert d["conflict_detected"] is True
    assert d["conflict_receipt"] == {"key": "value"}
    assert isinstance(d["grounded_claim_ids"], list)


# ---------------------------------------------------------------------------
# Frozen dataclass
# ---------------------------------------------------------------------------


def test_contract_is_frozen() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    try:
        contract.mode = "speculative"  # type: ignore[misc]
        raise AssertionError("Should have raised FrozenInstanceError")
    except AttributeError:
        pass


# ---------------------------------------------------------------------------
# Reason code constants
# ---------------------------------------------------------------------------


def test_reason_code_constants_are_strings() -> None:
    codes = [
        NO_ACTIVE_CLAIM_SUPPORT,
        MISSING_PROVENANCE_EVIDENCE,
        DELETED_SUPPORT_ONLY,
        INACTIVE_OR_INCORRECT_SUPPORT_ONLY,
        FLAGGED_SUPPORT_ONLY,
        INFERRED_ONLY_SUPPORT,
        CONFLICT_DETECTED,
        PARTIAL_SUPPORT,
        PARTIAL_CONFLICT,
    ]
    for code in codes:
        assert isinstance(code, str)
        assert len(code) > 0


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_build_contract_all_none_lists() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    assert contract.reason_codes == []
    assert contract.grounded_claim_ids == []
    assert contract.grounded_evidence_ids == []
    assert contract.speculative_claim_ids == []
    assert contract.speculative_notes == []


def test_build_contract_all_reason_codes() -> None:
    contract = build_answer_contract(
        mode=RecallAnswerMode.REFUSED,
        reason_codes=[
            NO_ACTIVE_CLAIM_SUPPORT,
            MISSING_PROVENANCE_EVIDENCE,
            DELETED_SUPPORT_ONLY,
            INACTIVE_OR_INCORRECT_SUPPORT_ONLY,
            FLAGGED_SUPPORT_ONLY,
            INFERRED_ONLY_SUPPORT,
            CONFLICT_DETECTED,
            PARTIAL_SUPPORT,
            PARTIAL_CONFLICT,
        ],
    )
    assert len(contract.reason_codes) == 9
