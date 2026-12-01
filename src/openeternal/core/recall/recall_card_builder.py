"""Recall card builder extracted from PersonCardService.

Handles answer contract construction and conflict receipt logic.
All methods are stateless — they receive stores as explicit parameters.
"""

from __future__ import annotations

from typing import Any

from openeternal.core.recall.answer_contract import (
    CONFLICT_DETECTED,
    DELETED_SUPPORT_ONLY,
    FLAGGED_SUPPORT_ONLY,
    INACTIVE_OR_INCORRECT_SUPPORT_ONLY,
    MISSING_PROVENANCE_EVIDENCE,
    NO_ACTIVE_CLAIM_SUPPORT,
    PARTIAL_CONFLICT,
    PARTIAL_SUPPORT,
    RecallAnswerContract,
    RecallAnswerMode,
    build_answer_contract,
)
from openeternal.core.recall.card_helpers import has_deleted_support_only, is_flagged_claim_state
from openeternal.infrastructure.db.graph_store import GraphStore


class RecallCardBuilder:
    """Stateless builder for answer contracts and conflict receipts."""

    @staticmethod
    def build_conflict_receipt(
        claim_ids: list[str],
        *,
        graph_store: GraphStore | None,
    ) -> dict[str, object] | None:
        if graph_store is None:
            return None
        for claim_id in sorted({str(value) for value in claim_ids if str(value).strip()}):
            summaries = graph_store.summarize_conflicts(claim_id)
            if not summaries:
                continue
            summary = summaries[0]
            return {
                "grounded_claim_id": claim_id,
                "counterparty_claim_id": summary.get("counterparty_claim_id", ""),
                "counterparty_claim": summary.get("counterparty_claim", {}),
                "relation_ids": summary.get("relation_ids", []),
                "distance": summary.get("distance"),
                "conflict_count": summary.get("conflict_count", 0),
                "max_confidence": summary.get("max_confidence", 0.0),
                "summary": summary.get("summary", ""),
            }
        return None

    @staticmethod
    def _partition_conflicting_claims(
        claim_ids: list[str],
        *,
        graph_store: GraphStore | None,
    ) -> tuple[list[str], list[str]]:
        """Split claim_ids into (conflicting, non_conflicting) lists."""
        if graph_store is None:
            return [], list(claim_ids)
        conflicting: list[str] = []
        non_conflicting: list[str] = []
        for claim_id in sorted({str(c) for c in claim_ids if str(c).strip()}):
            if graph_store.summarize_conflicts(claim_id):
                conflicting.append(claim_id)
            else:
                non_conflicting.append(claim_id)
        return conflicting, non_conflicting

    @staticmethod
    def build_answer_contract(
        *,
        relevant_claim_rows: list[Any],
        active_claim_rows: list[Any],
        matched_evidence_rows: list[Any],
        visible_evidence_ids: set[str],
        graph_store: GraphStore | None,
        fallback_active_claim_rows: list[Any] | None = None,
    ) -> RecallAnswerContract:
        grounded_rows = [
            row
            for row in active_claim_rows
            if any(evidence_id in visible_evidence_ids for evidence_id in row.evidence_ids_list())
        ]
        grounded_claim_ids = [row.id for row in grounded_rows]
        grounded_evidence_ids = sorted(
            {
                evidence_id
                for row in grounded_rows
                for evidence_id in row.evidence_ids_list()
                if evidence_id in visible_evidence_ids
            }
        )

        conflicting_claim_ids, non_conflicting_claim_ids = (
            RecallCardBuilder._partition_conflicting_claims(
                grounded_claim_ids,
                graph_store=graph_store,
            )
        )

        # ALL grounded claims have conflicts → REFUSED
        if conflicting_claim_ids and not non_conflicting_claim_ids:
            conflict_receipt = RecallCardBuilder.build_conflict_receipt(
                conflicting_claim_ids,
                graph_store=graph_store,
            )
            return build_answer_contract(
                mode=RecallAnswerMode.REFUSED,
                reason_codes=[CONFLICT_DETECTED],
                grounded_claim_ids=grounded_claim_ids,
                grounded_evidence_ids=grounded_evidence_ids,
                conflict_detected=True,
                conflict_receipt=conflict_receipt,
            )

        # SOME grounded claims have conflicts → GROUNDED with partial conflict info
        if conflicting_claim_ids and non_conflicting_claim_ids:
            conflict_receipt = RecallCardBuilder.build_conflict_receipt(
                conflicting_claim_ids,
                graph_store=graph_store,
            )
            return build_answer_contract(
                mode=RecallAnswerMode.GROUNDED,
                reason_codes=[PARTIAL_CONFLICT],
                grounded_claim_ids=non_conflicting_claim_ids,
                grounded_evidence_ids=grounded_evidence_ids,
                conflict_detected=True,
                conflict_receipt=conflict_receipt,
            )

        if grounded_claim_ids:
            return build_answer_contract(
                mode=RecallAnswerMode.GROUNDED,
                grounded_claim_ids=grounded_claim_ids,
                grounded_evidence_ids=grounded_evidence_ids,
            )

        # Fallback: evidence-linked non-person claims when person-keyed claims are empty
        if not grounded_claim_ids and fallback_active_claim_rows:
            fallback_grounded = [
                row
                for row in fallback_active_claim_rows
                if any(ev_id in visible_evidence_ids for ev_id in row.evidence_ids_list())
            ]
            if fallback_grounded:
                return build_answer_contract(
                    mode=RecallAnswerMode.SPECULATIVE,
                    reason_codes=[PARTIAL_SUPPORT],
                    speculative_claim_ids=[row.id for row in fallback_grounded],
                    speculative_notes=[
                        "当前没有 person-scoped claims，回退到 evidence-linked claims。"
                    ],
                )

        flagged_rows = [
            row
            for row in relevant_claim_rows
            if is_flagged_claim_state(getattr(row, "state", None))
        ]
        if flagged_rows:
            return build_answer_contract(
                mode=RecallAnswerMode.SPECULATIVE,
                reason_codes=[FLAGGED_SUPPORT_ONLY],
                speculative_claim_ids=[row.id for row in flagged_rows],
                speculative_notes=["当前只有 flagged claim 支撑该结果，不能作为可靠事实陈述。"],
            )

        if visible_evidence_ids and active_claim_rows:
            return build_answer_contract(
                mode=RecallAnswerMode.SPECULATIVE,
                reason_codes=[PARTIAL_SUPPORT],
                speculative_claim_ids=[row.id for row in active_claim_rows],
                speculative_notes=[
                    "当前有相关证据或活跃 claim，但不足以形成 provenance-backed grounded answer。"
                ],
            )

        if active_claim_rows:
            deleted_support_only = has_deleted_support_only(
                claim_rows=active_claim_rows,
                matched_evidence_rows=matched_evidence_rows,
            )
            reason_code = (
                DELETED_SUPPORT_ONLY if deleted_support_only else MISSING_PROVENANCE_EVIDENCE
            )
            return build_answer_contract(
                mode=RecallAnswerMode.REFUSED,
                reason_codes=[reason_code],
                speculative_claim_ids=[row.id for row in active_claim_rows],
                speculative_notes=[
                    "当前活跃 claim 缺少可见 provenance evidence，不能给出可靠结论。"
                ],
            )

        inactive_rows = [
            row
            for row in relevant_claim_rows
            if str(getattr(row, "state", "")).strip() in {"incorrect", "superseded", "outdated"}
        ]
        if inactive_rows:
            return build_answer_contract(
                mode=RecallAnswerMode.REFUSED,
                reason_codes=[INACTIVE_OR_INCORRECT_SUPPORT_ONLY],
                speculative_claim_ids=[row.id for row in inactive_rows],
            )

        return build_answer_contract(
            mode=RecallAnswerMode.REFUSED,
            reason_codes=[NO_ACTIVE_CLAIM_SUPPORT],
            speculative_notes=["当前记忆库没有足够的活跃 claim 支撑该结果。"],
        )
