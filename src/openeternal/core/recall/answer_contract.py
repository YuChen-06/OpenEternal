from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class RecallAnswerMode(str, Enum):
    GROUNDED = "grounded"
    SPECULATIVE = "speculative"
    REFUSED = "refused"


NO_ACTIVE_CLAIM_SUPPORT = "no_active_claim_support"
MISSING_PROVENANCE_EVIDENCE = "missing_provenance_evidence"
DELETED_SUPPORT_ONLY = "deleted_support_only"
INACTIVE_OR_INCORRECT_SUPPORT_ONLY = "inactive_or_incorrect_support_only"
FLAGGED_SUPPORT_ONLY = "flagged_support_only"
INFERRED_ONLY_SUPPORT = "inferred_only_support"
CONFLICT_DETECTED = "conflict_detected"
PARTIAL_SUPPORT = "partial_support"
PARTIAL_CONFLICT = "partial_conflict"


@dataclass(frozen=True)
class RecallAnswerContract:
    mode: str
    reason_codes: list[str] = field(default_factory=list)
    grounded_claim_ids: list[str] = field(default_factory=list)
    grounded_evidence_ids: list[str] = field(default_factory=list)
    speculative_claim_ids: list[str] = field(default_factory=list)
    speculative_notes: list[str] = field(default_factory=list)
    conflict_detected: bool = False
    conflict_receipt: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_answer_contract(
    *,
    mode: RecallAnswerMode,
    reason_codes: list[str] | None = None,
    grounded_claim_ids: list[str] | None = None,
    grounded_evidence_ids: list[str] | None = None,
    speculative_claim_ids: list[str] | None = None,
    speculative_notes: list[str] | None = None,
    conflict_detected: bool = False,
    conflict_receipt: dict[str, object] | None = None,
) -> RecallAnswerContract:
    return RecallAnswerContract(
        mode=mode.value,
        reason_codes=_sorted_unique(reason_codes or []),
        grounded_claim_ids=_sorted_unique(grounded_claim_ids or []),
        grounded_evidence_ids=_sorted_unique(grounded_evidence_ids or []),
        speculative_claim_ids=_sorted_unique(speculative_claim_ids or []),
        speculative_notes=_stable_unique_notes(speculative_notes or []),
        conflict_detected=conflict_detected,
        conflict_receipt=_normalized_conflict_receipt(conflict_receipt),
    )


def extend_answer_contract(
    contract: RecallAnswerContract,
    *,
    reason_codes: list[str] | None = None,
    speculative_notes: list[str] | None = None,
) -> RecallAnswerContract:
    return build_answer_contract(
        mode=RecallAnswerMode(contract.mode),
        reason_codes=[*contract.reason_codes, *(reason_codes or [])],
        grounded_claim_ids=contract.grounded_claim_ids,
        grounded_evidence_ids=contract.grounded_evidence_ids,
        speculative_claim_ids=contract.speculative_claim_ids,
        speculative_notes=[*contract.speculative_notes, *(speculative_notes or [])],
        conflict_detected=contract.conflict_detected,
        conflict_receipt=contract.conflict_receipt,
    )


def _sorted_unique(values: list[str]) -> list[str]:
    return sorted({str(value) for value in values if str(value).strip()})


def _stable_unique_notes(values: list[str]) -> list[str]:
    seen: set[str] = set()
    notes: list[str] = []
    for value in values:
        note = str(value).strip()
        if not note or note in seen:
            continue
        seen.add(note)
        notes.append(note)
    return notes


def _normalized_conflict_receipt(
    conflict_receipt: dict[str, object] | None,
) -> dict[str, object] | None:
    if not conflict_receipt:
        return None
    return {key: value for key, value in conflict_receipt.items() if value is not None}
