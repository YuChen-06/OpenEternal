"""Unit tests for recall CLI command and person_card module."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from openeternal.core.recall.answer_contract import RecallAnswerMode, build_answer_contract
from openeternal.core.recall.person_card import (
    PersonCard,
    PersonCardService,
    resolve_person_key,
)
from openeternal.interfaces.errors import NotFoundError


class TestResolvePersonKey:
    """Tests for person_key resolution logic."""

    def test_resolve_with_person_prefix(self) -> None:
        """Test direct resolution when name starts with 'person:'."""
        result = resolve_person_key("person:mother", alias_map={})
        assert result == "person:mother"

    def test_resolve_direct_hit_in_alias_map(self) -> None:
        """Test resolution when name is a direct key in alias_map."""
        alias_map = {"person:mother": ["mom", "mama"]}
        result = resolve_person_key("person:mother", alias_map=alias_map)
        assert result == "person:mother"

    def test_resolve_via_alias(self) -> None:
        """Test resolution when name matches an alias."""
        alias_map = {"person:mother": ["mom", "mama"]}
        result = resolve_person_key("mom", alias_map=alias_map)
        assert result == "person:mother"

    def test_resolve_not_found(self) -> None:
        """Test returns None when no match found."""
        alias_map = {"person:mother": ["mom"]}
        result = resolve_person_key("unknown", alias_map=alias_map)
        assert result is None

    def test_resolve_empty_name(self) -> None:
        """Test returns None for empty name."""
        result = resolve_person_key("", alias_map={})
        assert result is None

    def test_resolve_whitespace_only(self) -> None:
        """Test returns None for whitespace-only name."""
        result = resolve_person_key("   ", alias_map={})
        assert result is None


class TestPersonCard:
    """Tests for PersonCard dataclass."""

    def test_to_dict(self) -> None:
        """Test PersonCard serialization."""
        card = PersonCard(
            person_key="person:mother",
            display_name="妈妈",
            aliases=["mom", "mama"],
            evidence_count=5,
            claim_count=3,
            evidences=[{"id": "ev-001"}],
            claims=[{"id": "cl-001"}],
            answer_contract=build_answer_contract(mode=RecallAnswerMode.GROUNDED),
        )
        result = card.to_dict()

        assert result["person_key"] == "person:mother"
        assert result["display_name"] == "妈妈"
        assert result["aliases"] == ["mom", "mama"]
        assert result["evidence_count"] == 5
        assert result["claim_count"] == 3
        assert result["answer_contract"]["mode"] == "grounded"
        assert result["category_suggestions"] == []


class TestPersonCardService:
    """Tests for PersonCardService."""

    def _make_evidence_row(self, *, id: str, people: list[str] | None) -> MagicMock:
        """Create a mock evidence row."""
        row = MagicMock()
        row.id = id
        row.type = "text"
        row.captured_at = "2024-01-01T00:00:00Z"
        row.source = f"test://{id}"
        row.is_deleted = 0

        meta = {"people": people} if people is not None else {}
        row.metadata_dict.return_value = meta
        return row

    def _make_claim_row(
        self,
        *,
        id: str,
        evidence_ids: list[str],
        claim_type: str = "preference",
        entity_key: str | None = None,
    ) -> MagicMock:
        """Create a mock claim row."""
        row = MagicMock()
        row.id = id
        row.claim_type = claim_type
        row.entity_key = entity_key or f"entity.{id}"
        row.content = f"Content for {id}"
        row.confidence = 0.9
        row.state = "active"
        row.created_at = "2024-01-01T00:00:00Z"
        row.memory_level = "working"
        row.access_count = 0
        row.last_accessed_at = None
        row.expires_at = None
        row.promoted_from = None
        row.evidence_ids_list.return_value = evidence_ids
        row.metadata_dict.return_value = {}
        return row

    def test_build_person_card_success(self) -> None:
        """Test building a person card with matching evidence and claims."""
        # Setup evidence
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev2 = self._make_evidence_row(id="ev-002", people=["person:father"])
        ev3 = self._make_evidence_row(id="ev-003", people=["person:mother"])

        # Setup claims linked to ev-001
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"], entity_key="person:mother")

        service = PersonCardService(
            evidence_rows=[ev1, ev2, ev3],
            claim_rows=[cl1],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="person:mother")

        assert card.person_key == "person:mother"
        assert card.evidence_count == 2  # ev-001, ev-003
        assert card.claim_count == 1  # cl-001 linked to ev-001
        assert "_rerank_score" not in card.claims[0]
        assert card.claims[0]["memory_level"] == "working"
        assert card.claims[0]["access_count"] == 0
        assert "auto_promotion" not in card.claims[0]
        assert "memory_audit" not in card.to_dict()
        assert card.answer_contract.mode == "grounded"
        assert card.answer_contract.grounded_claim_ids == ["cl-001"]
        assert card.answer_contract.grounded_evidence_ids == ["ev-001"]

        card_scores = service.build_person_card(name="person:mother", show_scores=True)
        assert card_scores.claim_count == 1
        assert "_rerank_score" in card_scores.claims[0]
        assert "_rerank_debug" in card_scores.claims[0]

    def test_build_person_card_via_alias(self) -> None:
        """Test building person card using alias name."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        assert card.person_key == "person:mother"
        assert card.display_name == "mom"

    def test_build_person_card_not_found(self) -> None:
        """Test raises NotFoundError when person not found."""
        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
            alias_map={},
        )

        with pytest.raises(NotFoundError, match="person not found"):
            service.build_person_card(name="unknown")

    def test_build_person_card_respects_limits(self) -> None:
        """Test person card respects evidence and claim limits."""
        # Create 10 evidence rows
        evidence_rows = [
            self._make_evidence_row(id=f"ev-{i:03d}", people=["person:mother"]) for i in range(10)
        ]

        # Create 10 claims linked to first evidence
        claim_rows = [
            self._make_claim_row(
                id=f"cl-{i:03d}",
                evidence_ids=["ev-000"],
                entity_key="person:mother",
            )
            for i in range(10)
        ]

        service = PersonCardService(
            evidence_rows=evidence_rows,
            claim_rows=claim_rows,
            alias_map={"person:mother": []},
        )

        card = service.build_person_card(
            name="person:mother",
            limit_evidence=3,
            limit_claims=2,
        )

        assert len(card.evidences) == 3
        assert len(card.claims) == 2
        assert card.evidence_count == 10  # Total count
        assert card.claim_count == 10

    def test_build_person_card_answer_contract_ignores_truncated_claim_window(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        unsupported = self._make_claim_row(id="cl-visible", evidence_ids=["ev-missing"])
        unsupported.entity_key = "person:mother"
        unsupported.created_at = "2026-04-18T00:00:02Z"
        grounded = self._make_claim_row(id="cl-grounded", evidence_ids=["ev-001"])
        grounded.entity_key = "person:mother"
        grounded.created_at = "2026-04-18T00:00:01Z"

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[unsupported, grounded],
            alias_map={"person:mother": ["mom"]},
        )

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = service.build_person_card(name="mom", limit_claims=1)

        assert [claim["id"] for claim in card.claims] == ["cl-visible"]
        assert card.answer_contract.mode == "grounded"
        assert card.answer_contract.grounded_claim_ids == ["cl-grounded"]
        assert card.answer_contract.grounded_evidence_ids == ["ev-001"]

    def test_build_person_card_conflict_receipt_ignores_truncated_claim_window(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])
        visible = self._make_claim_row(id="cl-visible", evidence_ids=["ev-missing"])
        visible.entity_key = "person:mother"
        visible.created_at = "2026-04-18T00:00:03Z"
        grounded = self._make_claim_row(id="cl-grounded", evidence_ids=["ev-001"])
        grounded.entity_key = "person:mother"
        grounded.created_at = "2026-04-18T00:00:02Z"
        counterparty = self._make_claim_row(id="cl-conflict", evidence_ids=["ev-002"])
        counterparty.entity_key = "topic:tea"
        counterparty.created_at = "2026-04-18T00:00:01Z"

        graph_store = MagicMock()
        graph_store.summarize_conflicts.side_effect = lambda claim_id: (
            [
                {
                    "counterparty_claim_id": "cl-conflict",
                    "counterparty_claim": {
                        "id": "cl-conflict",
                        "claim_type": "person_attribute",
                        "entity_key": "topic:tea",
                        "content": "Mom dislikes tea",
                        "confidence": 0.8,
                        "state": "active",
                    },
                    "distance": 1,
                    "conflict_count": 1,
                    "max_confidence": 0.9,
                    "relation_ids": ["rel-conflict-001"],
                    "summary": ("cl-grounded conflicts with cl-conflict via 1 stored relation(s)"),
                }
            ]
            if claim_id == "cl-grounded"
            else []
        )

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[visible, grounded, counterparty],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
        )

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = service.build_person_card(name="mom", limit_claims=1)

        assert [claim["id"] for claim in card.claims] == ["cl-visible"]
        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["conflict_detected"]
        assert card.answer_contract.conflict_receipt == {
            "grounded_claim_id": "cl-grounded",
            "counterparty_claim_id": "cl-conflict",
            "counterparty_claim": {
                "id": "cl-conflict",
                "claim_type": "person_attribute",
                "entity_key": "topic:tea",
                "content": "Mom dislikes tea",
                "confidence": 0.8,
                "state": "active",
            },
            "relation_ids": ["rel-conflict-001"],
            "distance": 1,
            "conflict_count": 1,
            "max_confidence": 0.9,
            "summary": "cl-grounded conflicts with cl-conflict via 1 stored relation(s)",
        }

    def test_build_person_card_no_matching_evidence(self) -> None:
        """Test person card with no matching evidence."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:father"])

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[],
            alias_map={"person:mother": []},
        )

        card = service.build_person_card(name="person:mother")

        assert card.evidence_count == 0
        assert card.claim_count == 0
        assert card.evidences == []
        assert card.claims == []
        assert card.session_memory_count == 0
        assert card.session_memories == []
        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["no_active_claim_support"]

    def test_build_person_card_does_not_emit_auto_promotion_on_noop_store_result(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        claim_row = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        claim_row.entity_key = "person:mother"
        claim_row.created_at = "2026-03-01T00:00:00Z"
        claim_row.access_count = 4

        claim_store = MagicMock()
        claim_store.update_access_stats.return_value = True
        claim_store.set_memory_level.return_value = SimpleNamespace(
            found=True,
            changed=False,
            previous_level="working",
            current_level="long_term",
        )

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[claim_row],
            alias_map={"person:mother": []},
            claim_store=claim_store,
        )

        card = service.build_person_card(name="person:mother", track_access=True)

        assert card.claims[0]["access_count"] == 5
        assert card.claims[0]["memory_level"] == "long_term"
        assert "auto_promotion" not in card.claims[0]

    def test_build_person_card_opt_in_memory_audit_uses_visible_claim_state(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        claim_row = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        claim_row.entity_key = "person:mother"
        claim_row.created_at = "2026-03-01T00:00:00Z"
        claim_row.last_accessed_at = "2026-03-01T00:00:00Z"
        claim_row.access_count = 5
        claim_row.confidence = 0.9

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[claim_row],
            alias_map={"person:mother": []},
        )

        card = service.build_person_card(
            name="person:mother",
            include_memory_audit=True,
            track_access=False,
            now_iso="2026-05-01T00:00:00Z",
        )

        assert card.memory_audit == {
            "scope": "visible_claims_only",
            "visible_claim_count": 1,
            "level_counts": {"session": 0, "working": 1, "long_term": 0},
            "promote_eligible_count": 1,
            "demote_eligible_count": 1,
            "mixed_eligibility_count": 1,
            "auto_promoted_claim_count": 0,
        }
        assert card.claims[0]["memory_audit"] == {
            "eligible_actions": ["promote", "demote"],
            "actions": {
                "promote": {
                    "eligible": True,
                    "suggested_next_level": "long_term",
                    "decision_basis": {
                        "matched_on": "access_count",
                        "access_count": 5,
                        "promote_after_accesses": 3,
                        "days_since_created": 61,
                        "promote_after_days": 3,
                        "confidence": 0.9,
                        "min_confidence_for_promote": 0.55,
                    },
                },
                "demote": {
                    "eligible": True,
                    "suggested_next_level": "session",
                    "decision_basis": {
                        "matched_on": "stale_days",
                        "days_since_accessed": 61,
                        "demote_after_days_no_access": 30,
                        "last_seen_at": "2026-03-01T00:00:00Z",
                    },
                },
            },
        }

    def test_build_person_card_drops_claim_promoted_into_excluded_level(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        claim_row = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        claim_row.entity_key = "person:mother"
        claim_row.created_at = "2026-03-01T00:00:00Z"
        claim_row.access_count = 4

        claim_store = MagicMock()
        claim_store.update_access_stats.return_value = True
        claim_store.set_memory_level.return_value = SimpleNamespace(
            found=True,
            changed=True,
            previous_level="working",
            current_level="long_term",
        )

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[claim_row],
            alias_map={"person:mother": []},
            claim_store=claim_store,
        )

        card = service.build_person_card(
            name="person:mother",
            include_long_term=False,
            track_access=True,
        )

        assert card.claim_count == 0
        assert card.claims == []
        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["no_active_claim_support"]

    def test_build_person_card_drops_noop_race_claim_promoted_into_excluded_level(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        claim_row = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        claim_row.entity_key = "person:mother"
        claim_row.created_at = "2026-03-01T00:00:00Z"
        claim_row.access_count = 4

        claim_store = MagicMock()
        claim_store.update_access_stats.return_value = True
        claim_store.set_memory_level.return_value = SimpleNamespace(
            found=True,
            changed=False,
            previous_level="working",
            current_level="long_term",
        )

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[claim_row],
            alias_map={"person:mother": []},
            claim_store=claim_store,
        )

        card = service.build_person_card(
            name="person:mother",
            include_long_term=False,
            track_access=True,
        )

        assert card.claim_count == 0
        assert card.claims == []
        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["no_active_claim_support"]

    def test_build_person_card_filters_by_memory_level(self) -> None:
        """Test person card can exclude working memory claims."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        working = self._make_claim_row(
            id="cl-working", evidence_ids=["ev-001"], entity_key="person:mother"
        )
        working.memory_level = "working"
        long_term = self._make_claim_row(
            id="cl-long-term", evidence_ids=["ev-001"], entity_key="person:mother"
        )
        long_term.memory_level = "long_term"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[working, long_term],
            alias_map={"person:mother": []},
        )

        card = service.build_person_card(
            name="person:mother",
            include_working=False,
            include_long_term=True,
        )

        assert card.claim_count == 1
        assert [claim["id"] for claim in card.claims] == ["cl-long-term"]
        assert card.answer_contract.mode == "grounded"

    def test_person_card_defaults_session_fields(self) -> None:
        """Test session fields stay empty when no session context is provided."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[],
            alias_map={"person:mother": []},
        )

        card = service.build_person_card(name="person:mother")

        assert card.session_memory_count == 0
        assert card.session_memories == []
        assert card.answer_contract.mode == "refused"

    def test_build_person_card_flagged_only_support_is_speculative(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        flagged = self._make_claim_row(id="cl-flagged", evidence_ids=["ev-001"])
        flagged.state = "flagged"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[flagged],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        assert card.claim_count == 0
        assert card.answer_contract.mode == "speculative"
        assert card.answer_contract.reason_codes == ["flagged_support_only"]
        assert card.answer_contract.speculative_claim_ids == ["cl-flagged"]

    def test_build_person_card_conflict_refusal_includes_conflict_receipt(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        grounded = self._make_claim_row(id="cl-grounded", evidence_ids=["ev-001"])
        grounded.entity_key = "person:mother"

        graph_store = MagicMock()
        graph_store.summarize_conflicts.return_value = [
            {
                "counterparty_claim_id": "cl-conflict",
                "counterparty_claim": {
                    "id": "cl-conflict",
                    "claim_type": "person_attribute",
                    "entity_key": "topic:tea",
                    "content": "Mom dislikes tea",
                    "confidence": 0.8,
                    "state": "active",
                },
                "distance": 1,
                "conflict_count": 1,
                "max_confidence": 0.9,
                "relation_ids": ["rel-conflict-001"],
                "summary": "cl-grounded conflicts with cl-conflict via 1 stored relation(s)",
            }
        ]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[grounded],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
        )

        card = service.build_person_card(name="mom")

        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["conflict_detected"]
        assert card.answer_contract.conflict_detected is True
        assert card.answer_contract.conflict_receipt == {
            "grounded_claim_id": "cl-grounded",
            "counterparty_claim_id": "cl-conflict",
            "counterparty_claim": {
                "id": "cl-conflict",
                "claim_type": "person_attribute",
                "entity_key": "topic:tea",
                "content": "Mom dislikes tea",
                "confidence": 0.8,
                "state": "active",
            },
            "relation_ids": ["rel-conflict-001"],
            "distance": 1,
            "conflict_count": 1,
            "max_confidence": 0.9,
            "summary": "cl-grounded conflicts with cl-conflict via 1 stored relation(s)",
        }

    def test_build_person_card_partial_conflict_still_grounded(self) -> None:
        """Two grounded claims, one has conflict → GROUNDED + partial_conflict."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        grounded_clean = self._make_claim_row(
            id="cl-clean", evidence_ids=["ev-001"], entity_key="person:mother"
        )
        grounded_conflict = self._make_claim_row(
            id="cl-conflict", evidence_ids=["ev-001"], entity_key="person:mother"
        )

        graph_store = MagicMock()

        def _summarize_conflicts(claim_id):
            if claim_id == "cl-conflict":
                return [
                    {
                        "counterparty_claim_id": "cl-opposing",
                        "counterparty_claim": {
                            "id": "cl-opposing",
                            "claim_type": "person_attribute",
                            "entity_key": "person:mother",
                            "content": "Opposing claim",
                            "confidence": 0.8,
                            "state": "active",
                        },
                        "distance": 1,
                        "conflict_count": 1,
                        "max_confidence": 0.9,
                        "relation_ids": ["rel-conflict-001"],
                        "summary": "cl-conflict conflicts with cl-opposing",
                    }
                ]
            return []

        graph_store.summarize_conflicts.side_effect = _summarize_conflicts

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[grounded_clean, grounded_conflict],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
        )

        card = service.build_person_card(name="mom")

        assert card.answer_contract.mode == "grounded"
        assert card.answer_contract.reason_codes == ["partial_conflict"]
        assert card.answer_contract.conflict_detected is True
        assert card.answer_contract.grounded_claim_ids == ["cl-clean"]
        assert card.answer_contract.conflict_receipt is not None

    def test_build_person_card_all_grounded_conflicts_refused(self) -> None:
        """Two grounded claims, both have conflicts → REFUSED."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        grounded1 = self._make_claim_row(
            id="cl-conflict-1", evidence_ids=["ev-001"], entity_key="person:mother"
        )
        grounded2 = self._make_claim_row(
            id="cl-conflict-2", evidence_ids=["ev-001"], entity_key="person:mother"
        )

        graph_store = MagicMock()
        graph_store.summarize_conflicts.return_value = [
            {
                "counterparty_claim_id": "cl-opposing",
                "counterparty_claim": {
                    "id": "cl-opposing",
                    "claim_type": "person_attribute",
                    "entity_key": "person:mother",
                    "content": "Opposing claim",
                    "confidence": 0.8,
                    "state": "active",
                },
                "distance": 1,
                "conflict_count": 1,
                "max_confidence": 0.9,
                "relation_ids": ["rel-conflict-001"],
                "summary": "conflict detected",
            }
        ]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[grounded1, grounded2],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
        )

        card = service.build_person_card(name="mom")

        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["conflict_detected"]
        assert card.answer_contract.conflict_detected is True
        assert len(card.answer_contract.grounded_claim_ids) == 2

    def test_build_person_card_generates_timeline_buckets(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev1.captured_at = "2026-04-18T08:00:00Z"
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])
        ev2.captured_at = "2026-04-18T20:00:00Z"
        ev3 = self._make_evidence_row(id="ev-003", people=["person:mother"])
        ev3.captured_at = "2026-04-17T09:00:00Z"

        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001", "ev-002"])
        cl1.content = "Mom handled tea shopping"
        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-003"])
        cl2.content = "Mom visited the market"

        service = PersonCardService(
            evidence_rows=[ev1, ev2, ev3],
            claim_rows=[cl1, cl2],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(
            name="mom",
            include_timeline=True,
            timeline_bucket_limit=5,
        )

        assert card.timeline_bucket_count == 2
        assert card.timeline[0] == {
            "bucket": "2026-04-18",
            "granularity": "day",
            "first_captured_at": "2026-04-18T08:00:00Z",
            "last_captured_at": "2026-04-18T20:00:00Z",
            "evidence_count": 2,
            "evidence_ids": ["ev-001", "ev-002"],
            "claim_ids": ["cl-001"],
            "claim_highlights": ["Mom handled tea shopping"],
            "session_memory_count": 0,
            "session_memory_ids": [],
        }
        assert card.timeline[1]["bucket"] == "2026-04-17"
        assert card.timeline[1]["claim_ids"] == ["cl-002"]
        assert card.timeline[1]["claim_highlights"] == ["Mom visited the market"]

    def test_build_person_card_timeline_keeps_claim_anchors_from_full_active_support(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev1.captured_at = "2026-04-18T08:00:00Z"

        visible_claim = self._make_claim_row(id="cl-visible", evidence_ids=["ev-missing"])
        visible_claim.entity_key = "person:mother"
        visible_claim.content = "Visible but unsupported claim"
        visible_claim.confidence = 0.99
        visible_claim.created_at = "2026-04-18T09:00:00Z"

        hidden_timeline_claim = self._make_claim_row(id="cl-hidden", evidence_ids=["ev-001"])
        hidden_timeline_claim.entity_key = "person:mother"
        hidden_timeline_claim.content = "Mom handled tea shopping"
        hidden_timeline_claim.confidence = 0.95
        hidden_timeline_claim.created_at = "2026-04-18T08:00:00Z"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[visible_claim, hidden_timeline_claim],
            alias_map={"person:mother": ["mom"]},
        )

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = service.build_person_card(
                name="mom",
                limit_claims=1,
                include_timeline=True,
                timeline_bucket_limit=5,
            )

        assert [claim["id"] for claim in card.claims] == ["cl-visible"]
        assert card.timeline_bucket_count == 1
        assert card.timeline[0]["claim_ids"] == ["cl-hidden"]
        assert card.timeline[0]["claim_highlights"] == ["Mom handled tea shopping"]

    def test_build_person_card_timeline_keeps_session_buckets_from_full_session_support(
        self,
    ) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev1.captured_at = "2026-04-18T08:00:00Z"

        session_memory_store = MagicMock()
        session_memory_store.list_by_session.return_value = [
            SimpleNamespace(
                id="sm-new",
                session_id="sess-001",
                user_id="user:default",
                content="Newest context",
                memory_type="context",
                created_at="2026-04-18T10:00:00Z",
                expires_at="2099-04-18T12:00:00Z",
            ),
            SimpleNamespace(
                id="sm-old",
                session_id="sess-001",
                user_id="user:default",
                content="Older context",
                memory_type="context",
                created_at="2026-04-17T10:00:00Z",
                expires_at="2099-04-18T12:00:00Z",
            ),
        ]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[],
            alias_map={"person:mother": ["mom"]},
            session_memory_store=session_memory_store,
        )

        card = service.build_person_card(
            name="mom",
            include_session=True,
            session_id="sess-001",
            user_id="user:default",
            limit_session_memories=1,
            include_timeline=True,
            timeline_bucket_limit=5,
        )

        assert card.session_memory_count == 2
        assert [memory["id"] for memory in card.session_memories] == ["sm-new"]
        assert card.timeline_bucket_count == 2
        assert card.timeline[0]["bucket"] == "2026-04-18"
        assert card.timeline[0]["session_memory_ids"] == ["sm-new"]
        assert card.timeline[1]["bucket"] == "2026-04-17"
        assert card.timeline[1]["session_memory_count"] == 1
        assert card.timeline[1]["session_memory_ids"] == ["sm-old"]

    def test_build_person_card_generates_supported_category_suggestions(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])
        ev3 = self._make_evidence_row(id="ev-003", people=["person:mother"])

        project_claim = self._make_claim_row(id="cl-project", evidence_ids=["ev-001", "ev-002"])
        project_claim.entity_key = "user.project.openeternal"
        topic_claim = self._make_claim_row(id="cl-topic", evidence_ids=["ev-002"])
        topic_claim.entity_key = "topic:wechat"
        preference_claim = self._make_claim_row(id="cl-preference", evidence_ids=["ev-003"])
        preference_claim.entity_key = "user.preference.green_tea"
        noisy_claim = self._make_claim_row(id="cl-noisy", evidence_ids=["ev-001"])
        noisy_claim.entity_key = "user.relation.friendship"

        service = PersonCardService(
            evidence_rows=[ev1, ev2, ev3],
            claim_rows=[project_claim, topic_claim, preference_claim, noisy_claim],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom", include_category_suggestions=True)

        assert card.category_suggestions == [
            {
                "entity_key": "user.project.openeternal",
                "category_type": "project",
                "label": "openeternal",
                "support_claim_ids": ["cl-project"],
                "support_evidence_ids": ["ev-001", "ev-002"],
                "reason": (
                    "Supported by active project claims included in this person recall support."
                ),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 2,
            },
            {
                "entity_key": "user.preference.green_tea",
                "category_type": "preference",
                "label": "green tea",
                "support_claim_ids": ["cl-preference"],
                "support_evidence_ids": ["ev-003"],
                "reason": (
                    "Supported by active preference claims included in this person recall support."
                ),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            },
            {
                "entity_key": "topic:wechat",
                "category_type": "topic",
                "label": "wechat",
                "support_claim_ids": ["cl-topic"],
                "support_evidence_ids": ["ev-002"],
                "reason": (
                    "Supported by active topic claims included in this person recall support."
                ),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            },
        ]

    def test_build_person_card_category_suggestions_keep_support_from_full_active_claims(
        self,
    ) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])

        visible_claim = self._make_claim_row(id="cl-visible", evidence_ids=["ev-missing"])
        visible_claim.entity_key = "person:mother"
        visible_claim.content = "Visible but unsupported claim"
        visible_claim.confidence = 0.99
        visible_claim.created_at = "2026-04-18T09:00:00Z"

        hidden_project_claim = self._make_claim_row(id="cl-project", evidence_ids=["ev-001"])
        hidden_project_claim.entity_key = "user.project.openeternal"
        hidden_project_claim.content = "Mom is working on OpenEternal"
        hidden_project_claim.confidence = 0.95
        hidden_project_claim.created_at = "2026-04-18T08:00:00Z"

        hidden_topic_claim = self._make_claim_row(id="cl-topic", evidence_ids=["ev-002"])
        hidden_topic_claim.entity_key = "topic:wechat"
        hidden_topic_claim.content = "Mom discussed WeChat cleanup"
        hidden_topic_claim.confidence = 0.94
        hidden_topic_claim.created_at = "2026-04-18T08:30:00Z"

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[visible_claim, hidden_project_claim, hidden_topic_claim],
            alias_map={"person:mother": ["mom"]},
        )

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = service.build_person_card(
                name="mom",
                limit_claims=1,
                include_category_suggestions=True,
            )

        assert [claim["id"] for claim in card.claims] == ["cl-visible"]
        assert card.category_suggestions == [
            {
                "entity_key": "user.project.openeternal",
                "category_type": "project",
                "label": "openeternal",
                "support_claim_ids": ["cl-project"],
                "support_evidence_ids": ["ev-001"],
                "reason": (
                    "Supported by active project claims included in this person recall support."
                ),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            },
            {
                "entity_key": "topic:wechat",
                "category_type": "topic",
                "label": "wechat",
                "support_claim_ids": ["cl-topic"],
                "support_evidence_ids": ["ev-002"],
                "reason": (
                    "Supported by active topic claims included in this person recall support."
                ),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            },
        ]

    def test_build_person_card_does_not_emit_category_suggestions_by_default(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        claim = self._make_claim_row(id="cl-project", evidence_ids=["ev-001"])
        claim.entity_key = "user.project.openeternal"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[claim],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        assert card.category_suggestions == []

    def test_build_person_card_missing_provenance_is_refused(self) -> None:
        claim = self._make_claim_row(id="cl-missing", evidence_ids=["ev-missing"])
        claim.entity_key = "person:mother"

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[claim],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        assert card.claim_count == 1
        assert card.claims[0]["id"] == "cl-missing"
        assert card.answer_contract.mode == "refused"
        assert card.answer_contract.reason_codes == ["missing_provenance_evidence"]

    def test_build_person_card_excludes_other_person_claims_that_only_share_evidence(self) -> None:
        shared_evidence = self._make_evidence_row(
            id="ev-001",
            people=["person:mother", "person:friend"],
        )
        target_claim = self._make_claim_row(id="cl-target", evidence_ids=["ev-001"])
        target_claim.entity_key = "person:mother"
        target_claim.content = "Mom likes tea"

        other_person_claim = self._make_claim_row(id="cl-other", evidence_ids=["ev-001"])
        other_person_claim.entity_key = "person:friend"
        other_person_claim.content = "Friend is learning guitar"

        service = PersonCardService(
            evidence_rows=[shared_evidence],
            claim_rows=[target_claim, other_person_claim],
            alias_map={"person:mother": ["mom"], "person:friend": ["friend"]},
        )

        card = service.build_person_card(name="mom")

        assert [claim["id"] for claim in card.claims] == ["cl-target"]
        assert card.answer_contract.grounded_claim_ids == ["cl-target"]

    def test_from_session_for_person_uses_scoped_store_queries(self) -> None:
        session = MagicMock()
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])

        with (
            patch("openeternal.core.recall.person_card.IdentityStore") as identity_store_cls,
            patch("openeternal.core.recall.person_card.EvidenceStore") as evidence_store_cls,
            patch("openeternal.core.recall.person_card.ClaimStore") as claim_store_cls,
            patch("openeternal.core.recall.person_card.GraphStore") as graph_store_cls,
            patch("openeternal.core.recall.person_card.SessionMemoryStore") as _,
        ):
            identity_store = identity_store_cls.return_value
            identity_store.list_alias_map.return_value = {"person:mother": ["mom"]}
            identity_store.list_person_display_names.return_value = {"person:mother": "Mother"}
            evidence_store = evidence_store_cls.return_value
            evidence_store.list_for_person.return_value = [ev1]
            claim_store = claim_store_cls.return_value
            claim_store.list_for_person_recall.return_value = [cl1]

            service = PersonCardService.from_session_for_person(session=session, name="mom")

        evidence_store.list_for_person.assert_called_once_with(person_key="person:mother")
        claim_store.list_for_person_recall.assert_called_once_with(
            person_key="person:mother",
            evidence_ids={"ev-001"},
        )
        assert service._evidence_rows == [ev1]
        assert service._claim_rows == [cl1]
        assert service._claim_store is claim_store
        assert service._graph_store is graph_store_cls.return_value

    def test_answer_contract_ignores_truncated_evidence_window(self) -> None:
        """answer_contract.grounded_evidence_ids uses ALL non-deleted evidence,
        not the truncated evidences[] display list."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])
        # Claim grounded by ev-002, which will be hidden by limit_evidence=1
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-002"])
        cl1.entity_key = "person:mother"

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[cl1],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom", limit_evidence=1)

        # Display window should be truncated
        assert len(card.evidences) == 1
        # But answer_contract should still be grounded with the hidden evidence
        assert card.answer_contract.mode == "grounded"
        assert card.answer_contract.grounded_evidence_ids == ["ev-002"]

    def test_answer_contract_unaffected_by_limit_session_memories(self) -> None:
        """answer_contract has no dependency on session memories."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "person:mother"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[cl1],
            alias_map={"person:mother": ["mom"]},
        )

        # limit_session_memories has no effect on answer_contract
        card_high = service.build_person_card(name="mom", limit_session_memories=100)
        card_low = service.build_person_card(name="mom", limit_session_memories=0)

        assert card_high.answer_contract.mode == card_low.answer_contract.mode
        high = card_high.answer_contract
        low = card_low.answer_contract
        assert high.grounded_claim_ids == low.grounded_claim_ids
        assert high.grounded_evidence_ids == low.grounded_evidence_ids

    def test_timeline_keeps_evidence_from_full_visible_set_not_truncated_window(self) -> None:
        """Timeline evidence_ids come from all non-deleted evidence,
        not the truncated evidences[] display list."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        ev1.captured_at = "2026-04-18T08:00:00Z"
        ev2 = self._make_evidence_row(id="ev-002", people=["person:mother"])
        ev2.captured_at = "2026-04-18T09:00:00Z"

        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-002"])
        cl1.entity_key = "person:mother"
        cl1.content = "Mom went shopping"
        cl1.created_at = "2026-04-18T09:00:00Z"

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[cl1],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(
            name="mom",
            limit_evidence=1,
            include_timeline=True,
        )

        # Display window truncated
        assert len(card.evidences) == 1
        # Timeline should include evidence from the full visible set
        all_timeline_ev_ids = [eid for bucket in card.timeline for eid in bucket["evidence_ids"]]
        assert "ev-002" in all_timeline_ev_ids

    def test_period_summary_aggregates_timeline_data(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:alice"])
        ev1.captured_at = "2026-03-15T10:00:00Z"
        ev2 = self._make_evidence_row(id="ev-002", people=["person:alice"])
        ev2.captured_at = "2026-04-20T10:00:00Z"

        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "person:alice"
        cl1.content = "Alice visited Paris"
        cl1.created_at = "2026-03-15T10:00:00Z"

        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-002"])
        cl2.entity_key = "person:alice"
        cl2.content = "Alice started a new project"
        cl2.created_at = "2026-04-20T10:00:00Z"

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[cl1, cl2],
            alias_map={"person:alice": ["Alice"]},
        )

        summary = service.build_period_summary(name="Alice")

        assert summary["person_name"] == "Alice"
        assert summary["evidence_count"] == 2
        assert summary["claim_count"] == 2
        assert summary["bucket_count"] >= 1
        assert "ev-001" in summary["evidence_ids"]
        assert "ev-002" in summary["evidence_ids"]
        assert "cl-001" in summary["claim_ids"]
        assert "cl-002" in summary["claim_ids"]
        assert len(summary["claim_highlights"]) >= 1
        assert "answer_contract" in summary

    def test_period_summary_respects_since_until_filter(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:bob"])
        ev1.captured_at = "2026-01-15T10:00:00Z"
        ev2 = self._make_evidence_row(id="ev-002", people=["person:bob"])
        ev2.captured_at = "2026-03-15T10:00:00Z"

        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "person:bob"
        cl1.content = "Bob was in January"
        cl1.created_at = "2026-01-15T10:00:00Z"

        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-002"])
        cl2.entity_key = "person:bob"
        cl2.content = "Bob was in March"
        cl2.created_at = "2026-03-15T10:00:00Z"

        service = PersonCardService(
            evidence_rows=[ev1, ev2],
            claim_rows=[cl1, cl2],
            alias_map={"person:bob": ["Bob"]},
        )

        summary = service.build_period_summary(
            name="Bob",
            since="2026-02-01",
            until="2026-04-01",
        )

        assert summary["bucket_count"] >= 1
        timeline_buckets = [b["bucket"] for b in summary["timeline"]]
        assert all(b >= "2026-02" for b in timeline_buckets)
        assert all(b <= "2026-04" for b in timeline_buckets)

    def test_period_summary_includes_causal_links(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:alice"])
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"], entity_key="person:alice")
        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-001"], entity_key="person:alice")

        mock_rel = MagicMock()
        mock_rel.source_claim_id = "cl-001"
        mock_rel.target_claim_id = "cl-002"
        mock_rel.relation_type = "IMPLIES"
        mock_rel.confidence = 0.9
        mock_rel.evidence_ids = '["ev-001"]'

        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [mock_rel]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[cl1, cl2],
            alias_map={"person:alice": ["Alice"]},
            graph_store=graph_store,
        )

        summary = service.build_period_summary(name="Alice")
        assert len(summary["causal_links"]) == 1
        link = summary["causal_links"][0]
        assert link["source_claim_id"] == "cl-001"
        assert link["target_claim_id"] == "cl-002"
        assert link["relation_type"] == "IMPLIES"
        assert link["confidence"] == 0.9
        assert "ev-001" in link["evidence_ids"]

    def test_period_summary_includes_preference_evolution(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:bob"])
        pref1 = self._make_claim_row(
            id="cl-pref-1",
            evidence_ids=["ev-001"],
            claim_type="preference",
            entity_key="person:bob",
        )
        pref1.content = "likes coffee"
        pref1.created_at = "2026-01-15T00:00:00Z"
        pref2 = self._make_claim_row(
            id="cl-pref-2",
            evidence_ids=["ev-001"],
            claim_type="preference",
            entity_key="person:bob",
        )
        pref2.content = "likes tea"
        pref2.created_at = "2026-03-20T00:00:00Z"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[pref1, pref2],
            alias_map={"person:bob": ["Bob"]},
        )

        summary = service.build_period_summary(name="Bob")
        assert len(summary["preference_evolution"]) == 2
        assert summary["preference_evolution"][0]["claim_id"] == "cl-pref-1"
        assert summary["preference_evolution"][0]["content"] == "likes coffee"
        assert summary["preference_evolution"][1]["claim_id"] == "cl-pref-2"
        assert summary["preference_evolution"][1]["content"] == "likes tea"

    def test_period_summary_includes_unresolved_conflicts(self) -> None:
        ev1 = self._make_evidence_row(id="ev-001", people=["person:carol"])
        flagged = self._make_claim_row(
            id="cl-flagged",
            evidence_ids=["ev-001"],
            entity_key="person:carol",
        )
        flagged.state = "flagged"
        flagged.content = "disputed claim"
        normal = self._make_claim_row(
            id="cl-normal",
            evidence_ids=["ev-001"],
            entity_key="person:carol",
        )
        normal.state = "active"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[flagged, normal],
            alias_map={"person:carol": ["Carol"]},
        )

        summary = service.build_period_summary(name="Carol")
        assert len(summary["unresolved_conflicts"]) == 1
        assert summary["unresolved_conflicts"][0]["claim_id"] == "cl-flagged"

    def test_period_summary_includes_causal_chains(self) -> None:
        """BFS groups IMPLIES-connected claims into causal chains."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:dave"])
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"], entity_key="person:dave")
        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-001"], entity_key="person:dave")
        cl3 = self._make_claim_row(id="cl-003", evidence_ids=["ev-001"], entity_key="person:dave")

        # cl-001 -> cl-002 (chain)
        mock_rel = MagicMock()
        mock_rel.source_claim_id = "cl-001"
        mock_rel.target_claim_id = "cl-002"
        mock_rel.relation_type = "IMPLIES"
        mock_rel.confidence = 0.9
        mock_rel.evidence_ids = "[]"

        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [mock_rel]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[cl1, cl2, cl3],
            alias_map={"person:dave": ["Dave"]},
            graph_store=graph_store,
        )

        summary = service.build_period_summary(name="Dave")
        assert "causal_chains" in summary
        assert isinstance(summary["causal_chains"], list)

    def test_period_summary_includes_root_cause_claims(self) -> None:
        """Claims that IMPLY others but are never implied → root causes."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:eve"])
        cl1 = self._make_claim_row(id="cl-root", evidence_ids=["ev-001"], entity_key="person:eve")
        cl2 = self._make_claim_row(id="cl-leaf", evidence_ids=["ev-001"], entity_key="person:eve")

        mock_rel = MagicMock()
        mock_rel.source_claim_id = "cl-root"
        mock_rel.target_claim_id = "cl-leaf"
        mock_rel.relation_type = "IMPLIES"
        mock_rel.confidence = 0.9
        mock_rel.evidence_ids = "[]"

        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [mock_rel]

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[cl1, cl2],
            alias_map={"person:eve": ["Eve"]},
            graph_store=graph_store,
        )

        summary = service.build_period_summary(name="Eve")
        assert "root_cause_claims" in summary
        assert "cl-root" in summary["root_cause_claims"]
        assert "cl-leaf" not in summary["root_cause_claims"]

    def test_period_summary_includes_preference_trends(self) -> None:
        """Preference evolution includes trend classification."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:frank"])
        pref1 = self._make_claim_row(
            id="cl-pref-1",
            evidence_ids=["ev-001"],
            claim_type="preference",
            entity_key="person:frank",
        )
        pref1.content = "likes running"
        pref1.created_at = "2026-01-15T00:00:00Z"
        pref1.confidence = 0.6
        pref2 = self._make_claim_row(
            id="cl-pref-2",
            evidence_ids=["ev-001"],
            claim_type="preference",
            entity_key="person:frank",
        )
        pref2.content = "likes running a lot"
        pref2.created_at = "2026-05-01T00:00:00Z"
        pref2.confidence = 0.9

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[pref1, pref2],
            alias_map={"person:frank": ["Frank"]},
        )

        summary = service.build_period_summary(name="Frank")
        assert "preference_trends" in summary
        assert isinstance(summary["preference_trends"], list)

    def test_build_person_card_fallback_to_evidence_linked_claims(self) -> None:
        """When person-keyed claims are empty, card should show evidence-linked claims."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        # Claim with user.* entity_key but linked via evidence overlap
        user_claim = self._make_claim_row(
            id="cl-user-001",
            evidence_ids=["ev-001"],
            entity_key="user.activity.technical_work",
        )
        user_claim.state = "active"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[user_claim],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        # Should show evidence-linked claims via fallback
        assert card.claim_count == 1
        assert len(card.claims) == 1
        assert card.claims[0]["id"] == "cl-user-001"
        # Answer contract should be speculative with partial_support
        assert card.answer_contract.mode == "speculative"
        assert "partial_support" in card.answer_contract.reason_codes

    def test_build_person_card_prefers_person_scoped_over_fallback(self) -> None:
        """When person-keyed claims exist, card should show them, not fallback."""
        ev1 = self._make_evidence_row(id="ev-001", people=["person:mother"])
        person_claim = self._make_claim_row(
            id="cl-person-001",
            evidence_ids=["ev-001"],
            entity_key="person:mother",
        )
        person_claim.state = "active"
        user_claim = self._make_claim_row(
            id="cl-user-001",
            evidence_ids=["ev-001"],
            entity_key="user.activity.technical_work",
        )
        user_claim.state = "active"

        service = PersonCardService(
            evidence_rows=[ev1],
            claim_rows=[person_claim, user_claim],
            alias_map={"person:mother": ["mom"]},
        )

        card = service.build_person_card(name="mom")

        # Should show person-scoped claims, not fallback
        assert card.claim_count == 1
        assert card.claims[0]["id"] == "cl-person-001"
        assert card.answer_contract.mode == "grounded"

    def test_build_overview_returns_person_activity(self) -> None:
        """Overview should group claims by person_key."""
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "person:alice"
        cl1.content = "Alice visited Paris"
        cl1.state = "active"
        cl1.created_at = "2026-03-15T10:00:00Z"

        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-002"])
        cl2.entity_key = "person:bob"
        cl2.content = "Bob started a project"
        cl2.state = "active"
        cl2.created_at = "2026-04-20T10:00:00Z"

        mock_store = MagicMock()
        mock_store.search.return_value = [cl1, cl2]

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[cl1, cl2],
            claim_store=mock_store,
        )
        overview = service.build_overview(since="2026-01-01", until="2026-12-31")

        assert overview["person_count"] == 2
        assert overview["claim_count"] == 2
        assert overview["answer_contract"]["mode"] == "grounded"
        person_keys = [pa["person_key"] for pa in overview["person_activity"]]
        assert "person:alice" in person_keys
        assert "person:bob" in person_keys

    def test_build_overview_groups_topics(self) -> None:
        """Overview should group topic/project claims under top_topics."""
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "person:alice"
        cl1.content = "Alice is working"
        cl1.state = "active"
        cl1.created_at = "2026-03-15T10:00:00Z"

        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-002"])
        cl2.entity_key = "topic:python"
        cl2.content = "User learned Python"
        cl2.state = "active"
        cl2.created_at = "2026-03-20T10:00:00Z"

        mock_store = MagicMock()
        mock_store.search.return_value = [cl1, cl2]

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[cl1, cl2],
            claim_store=mock_store,
        )
        overview = service.build_overview(since="2026-01-01", until="2026-12-31")

        assert len(overview["top_topics"]) == 1
        assert overview["top_topics"][0]["topic_key"] == "topic:python"
        assert overview["top_topics"][0]["claim_count"] == 1

    def test_build_overview_returns_key_events(self) -> None:
        """Overview should surface event claims as key_events."""
        ev_row = self._make_claim_row(id="cl-ev-001", evidence_ids=["ev-001"])
        ev_row.entity_key = "person:alice"
        ev_row.claim_type = "event"
        ev_row.content = "Alice got a promotion"
        ev_row.state = "active"
        ev_row.created_at = "2026-03-15T10:00:00Z"

        mock_store = MagicMock()
        mock_store.search.return_value = [ev_row]

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[ev_row],
            claim_store=mock_store,
        )
        overview = service.build_overview(since="2026-01-01", until="2026-12-31")

        assert len(overview["key_events"]) == 1
        assert overview["key_events"][0]["content"] == "Alice got a promotion"
        assert overview["key_events"][0]["person_key"] == "person:alice"

    def test_build_overview_empty_returns_refused(self) -> None:
        """Overview with no claims in time window should return refused."""
        mock_store = MagicMock()
        mock_store.search.return_value = []

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
            claim_store=mock_store,
        )
        overview = service.build_overview(since="2020-01-01", until="2020-12-31")

        assert overview["answer_contract"]["mode"] == "refused"
        assert overview["person_count"] == 0
        assert overview["claim_count"] == 0

    def test_build_overview_no_store_returns_refused(self) -> None:
        """Overview without ClaimStore should return refused."""
        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
        )
        overview = service.build_overview(since="2026-01-01", until="2026-12-31")

        assert overview["answer_contract"]["mode"] == "refused"
        assert overview["answer_contract"]["reason_codes"] == ["no_backend"]

    def test_build_overview_no_time_window_is_speculative(self) -> None:
        """Overview without time filter and no claims should return speculative."""
        mock_store = MagicMock()
        mock_store.search.return_value = []

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
            claim_store=mock_store,
        )
        overview = service.build_overview()

        assert overview["answer_contract"]["mode"] == "speculative"

    def test_build_topic_recall_returns_matching_claims(self) -> None:
        """Topic recall should find claims matching topic entity_key."""
        cl1 = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        cl1.entity_key = "user.project.corn_disease"
        cl1.content = "User is working on corn disease"
        cl1.state = "active"
        cl1.claim_type = "event"

        cl2 = self._make_claim_row(id="cl-002", evidence_ids=["ev-002"])
        cl2.entity_key = "topic:python"
        cl2.content = "User learned Python"
        cl2.state = "active"
        cl2.claim_type = "fact"

        mock_store = MagicMock()
        mock_store.search.return_value = [cl1, cl2]

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[cl1, cl2],
            claim_store=mock_store,
        )
        result = service.build_topic_recall(topic="python")

        assert result["answer_contract"]["mode"] == "grounded"
        assert result["claim_count"] == 1
        assert result["claims"][0]["entity_key"] == "topic:python"

    def test_build_topic_recall_no_store_returns_refused(self) -> None:
        """Topic recall without ClaimStore should return refused."""
        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
        )
        result = service.build_topic_recall(topic="anything")

        assert result["answer_contract"]["mode"] == "refused"
        assert result["answer_contract"]["reason_codes"] == ["no_backend"]

    def test_build_topic_recall_empty_query_returns_refused(self) -> None:
        """Topic recall with empty topic should return refused."""
        mock_store = MagicMock()
        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
            claim_store=mock_store,
        )
        result = service.build_topic_recall(topic="")

        assert result["answer_contract"]["mode"] == "refused"
        assert result["answer_contract"]["reason_codes"] == ["empty_query"]

    def test_build_topic_recall_no_match_returns_refused(self) -> None:
        """Topic recall with no matching claims should return refused."""
        mock_store = MagicMock()
        mock_store.search.return_value = []

        service = PersonCardService(
            evidence_rows=[],
            claim_rows=[],
            claim_store=mock_store,
        )
        result = service.build_topic_recall(topic="nonexistent")

        assert result["answer_contract"]["mode"] == "refused"
        assert result["claim_count"] == 0


class TestNeighborExpansion:
    """Tests for 1-hop graph neighbor claim expansion."""

    @staticmethod
    def _make_claim_row(
        *,
        id: str,
        evidence_ids: list[str],
        entity_key: str = "person:mother",
        content: str | None = None,
        state: str = "active",
    ) -> MagicMock:
        row = MagicMock()
        row.id = id
        row.claim_type = "preference"
        row.entity_key = entity_key
        row.content = content or f"Content for {id}"
        row.confidence = 0.9
        row.state = state
        row.created_at = "2024-01-01T00:00:00Z"
        row.evidence_ids = str(evidence_ids)
        row.evidence_ids_list.return_value = evidence_ids
        row.metadata_dict.return_value = {}
        row.memory_level = "working"
        row.access_count = 0
        row.last_accessed_at = None
        row.expires_at = None
        row.promoted_from = None
        return row

    @staticmethod
    def _make_evidence_row(*, id: str, people: list[str]) -> MagicMock:
        row = MagicMock()
        row.id = id
        row.type = "text"
        row.captured_at = "2024-01-01T00:00:00Z"
        row.source = f"test://{id}"
        row.is_deleted = 0
        row.metadata_dict.return_value = {"people": people}
        return row

    @staticmethod
    def _make_relation(
        *, source: str, target: str, relation_type: str = "RELATED_TO",
    ) -> MagicMock:
        rel = MagicMock()
        rel.source_claim_id = source
        rel.target_claim_id = target
        rel.relation_type = relation_type
        rel.confidence = 0.8
        return rel

    def test_disabled_by_default(self) -> None:
        """limit_neighbor_claims=0 means no neighbor expansion."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        graph_store = MagicMock()
        claim_store = MagicMock()

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
            claim_store=claim_store,
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=0)

        graph_store.get_neighbors_batch.assert_not_called()
        assert len(card.claims) == 1
        assert card.claims[0]["id"] == "cl-001"

    def test_appends_neighbor_claims(self) -> None:
        """Neighbor claims are appended after person's own claims."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        neighbor_claim = self._make_claim_row(
            id="cl-neighbor", evidence_ids=["ev-002"], entity_key="person:friend",
        )

        rel = self._make_relation(source="cl-001", target="cl-neighbor")
        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [rel]

        claim_store = MagicMock()
        claim_store.get_by_ids.return_value = [neighbor_claim]

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
            claim_store=claim_store,
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=5)

        assert len(card.claims) == 2
        assert card.claims[0]["id"] == "cl-001"
        assert card.claims[0].get("_source") is None
        assert card.claims[1]["id"] == "cl-neighbor"
        assert card.claims[1]["_source"] == "neighbor"

    def test_respects_neighbor_budget(self) -> None:
        """Neighbor claims are truncated to limit_neighbor_claims."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        n1 = self._make_claim_row(id="cl-n1", evidence_ids=[], entity_key="person:a")
        n2 = self._make_claim_row(id="cl-n2", evidence_ids=[], entity_key="person:b")
        n3 = self._make_claim_row(id="cl-n3", evidence_ids=[], entity_key="person:c")

        rels = [
            self._make_relation(source="cl-001", target="cl-n1"),
            self._make_relation(source="cl-001", target="cl-n2"),
            self._make_relation(source="cl-001", target="cl-n3"),
        ]
        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = rels

        def _get_by_ids(cids: list[str]) -> list[MagicMock]:
            mapping = {"cl-n1": n1, "cl-n2": n2, "cl-n3": n3}
            return [mapping[cid] for cid in cids if cid in mapping]

        claim_store = MagicMock()
        claim_store.get_by_ids.side_effect = _get_by_ids

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
            claim_store=claim_store,
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=2)

        # 1 person claim + 2 neighbor claims (budget=2)
        assert len(card.claims) == 3
        neighbor_ids = [c["id"] for c in card.claims if c.get("_source") == "neighbor"]
        assert len(neighbor_ids) == 2

    def test_skips_non_active_neighbor_claims(self) -> None:
        """Neighbor claims in non-active state are excluded."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        superseded = self._make_claim_row(
            id="cl-dead", evidence_ids=[], entity_key="person:friend", state="superseded",
        )

        rel = self._make_relation(source="cl-001", target="cl-dead")
        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [rel]

        claim_store = MagicMock()
        claim_store.get_by_ids.return_value = [superseded]

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
            claim_store=claim_store,
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=5)

        assert len(card.claims) == 1
        assert card.claims[0]["id"] == "cl-001"

    def test_no_graph_store_returns_unchanged(self) -> None:
        """Without graph_store, neighbor expansion is a no-op."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=None,
            claim_store=MagicMock(),
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=5)

        assert len(card.claims) == 1
        assert card.claims[0]["id"] == "cl-001"

    def test_person_claim_count_unchanged(self) -> None:
        """card.claim_count reflects person's own claims, not neighbors."""
        person_claim = self._make_claim_row(id="cl-001", evidence_ids=["ev-001"])
        neighbor = self._make_claim_row(
            id="cl-n1", evidence_ids=[], entity_key="person:friend",
        )

        rel = self._make_relation(source="cl-001", target="cl-n1")
        graph_store = MagicMock()
        graph_store.get_neighbors_batch.return_value = [rel]

        claim_store = MagicMock()
        claim_store.get_by_ids.return_value = [neighbor]

        service = PersonCardService(
            evidence_rows=[self._make_evidence_row(id="ev-001", people=["person:mother"])],
            claim_rows=[person_claim],
            alias_map={"person:mother": ["mom"]},
            graph_store=graph_store,
            claim_store=claim_store,
        )

        card = service.build_person_card(name="mom", limit_neighbor_claims=5)

        assert card.claim_count == 1  # only person's own claim
        assert len(card.claims) == 2  # person + neighbor


class TestPersonCardServiceConfidenceFilter:
    """Tests for --min-confidence and --claim-type filtering in PersonCardService."""

    def _make_claim_row(
        self,
        *,
        id: str,
        evidence_ids: list[str],
        claim_type: str = "fact",
        entity_key: str = "person:test",
        confidence: float = 0.9,
        state: str = "active",
    ) -> MagicMock:
        row = MagicMock()
        row.id = id
        row.claim_type = claim_type
        row.entity_key = entity_key
        row.content = f"Content for {id}"
        row.confidence = confidence
        row.state = state
        row.created_at = "2024-01-01T00:00:00Z"
        row.memory_level = "working"
        row.access_count = 0
        row.last_accessed_at = None
        row.expires_at = None
        row.promoted_from = None
        row.evidence_ids_list.return_value = evidence_ids
        row.metadata_dict.return_value = {}
        return row

    def _make_evidence_row(self, *, id: str, people: list[str]) -> MagicMock:
        row = MagicMock()
        row.id = id
        row.type = "text"
        row.captured_at = "2024-01-01T00:00:00Z"
        row.source = f"test://{id}"
        row.is_deleted = 0
        row.metadata_dict.return_value = {"people": people}
        return row

    def _make_service(
        self,
        claim_rows: list,
        *,
        min_confidence: float | None = None,
        claim_type: str | None = None,
    ) -> PersonCardService:
        """Simulate from_session_for_person filtering logic."""
        filtered = claim_rows
        if min_confidence is not None:
            filtered = [
                r for r in filtered if float(getattr(r, "confidence", 0) or 0) >= min_confidence
            ]
        if claim_type is not None:
            filtered = [
                r for r in filtered if str(getattr(r, "claim_type", "") or "") == claim_type
            ]
        ev = self._make_evidence_row(id="ev-001", people=["person:test"])
        return PersonCardService(
            evidence_rows=[ev],
            claim_rows=filtered,
            alias_map={"person:test": ["test"]},
        )

    def test_min_confidence_filters_low_confidence_claims(self) -> None:
        """Claims below min_confidence should be excluded."""
        cl_high = self._make_claim_row(id="cl-high", evidence_ids=["ev-001"], confidence=0.9)
        cl_low = self._make_claim_row(id="cl-low", evidence_ids=["ev-001"], confidence=0.3)
        svc = self._make_service([cl_high, cl_low], min_confidence=0.5)
        card = svc.build_person_card(name="person:test")
        claim_ids = [c["id"] for c in card.claims]
        assert "cl-high" in claim_ids
        assert "cl-low" not in claim_ids

    def test_min_confidence_at_boundary_included(self) -> None:
        """Claim at exact boundary should be included."""
        cl = self._make_claim_row(id="cl-boundary", evidence_ids=["ev-001"], confidence=0.5)
        svc = self._make_service([cl], min_confidence=0.5)
        card = svc.build_person_card(name="person:test")
        assert card.claim_count == 1
        assert card.claims[0]["id"] == "cl-boundary"

    def test_claim_type_filters_non_matching(self) -> None:
        """Only claims matching the specified type should be included."""
        cl_fact = self._make_claim_row(id="cl-fact", evidence_ids=["ev-001"], claim_type="fact")
        cl_pref = self._make_claim_row(
            id="cl-pref", evidence_ids=["ev-001"], claim_type="preference"
        )
        svc = self._make_service([cl_fact, cl_pref], claim_type="fact")
        card = svc.build_person_card(name="person:test")
        claim_ids = [c["id"] for c in card.claims]
        assert "cl-fact" in claim_ids
        assert "cl-pref" not in claim_ids

    def test_combined_confidence_and_type_filter(self) -> None:
        """Both filters should apply simultaneously."""
        cl1 = self._make_claim_row(
            id="cl-1", evidence_ids=["ev-001"], confidence=0.9, claim_type="fact"
        )
        cl2 = self._make_claim_row(
            id="cl-2", evidence_ids=["ev-001"], confidence=0.2, claim_type="fact"
        )
        cl3 = self._make_claim_row(
            id="cl-3", evidence_ids=["ev-001"], confidence=0.8, claim_type="preference"
        )
        svc = self._make_service([cl1, cl2, cl3], min_confidence=0.5, claim_type="fact")
        card = svc.build_person_card(name="person:test")
        claim_ids = [c["id"] for c in card.claims]
        assert claim_ids == ["cl-1"]

    def test_no_filters_returns_all(self) -> None:
        """Without filters, all claims should be returned."""
        cl1 = self._make_claim_row(
            id="cl-1", evidence_ids=["ev-001"], confidence=0.1, claim_type="fact"
        )
        cl2 = self._make_claim_row(
            id="cl-2", evidence_ids=["ev-001"], confidence=0.9, claim_type="preference"
        )
        svc = self._make_service([cl1, cl2])
        card = svc.build_person_card(name="person:test")
        assert card.claim_count == 2

    def test_filter_all_excluded_returns_empty(self) -> None:
        """When all claims are filtered out, result should be empty."""
        cl = self._make_claim_row(
            id="cl-1", evidence_ids=["ev-001"], confidence=0.1, claim_type="fact"
        )
        svc = self._make_service([cl], min_confidence=0.9, claim_type="preference")
        card = svc.build_person_card(name="person:test")
        assert card.claim_count == 0
        assert card.claims == []


# ---------------------------------------------------------------------------
# _normalize_ts / _filter_topic_recall_by_time
# ---------------------------------------------------------------------------


class TestFilterTopicRecallByTime:
    """Tests for _filter_topic_recall_by_time with Z-suffix timestamps."""

    def test_filters_claims_with_z_suffix(self) -> None:
        from openeternal.cli.commands.recall import _filter_topic_recall_by_time
        result = {
            "claims": [
                {"id": "c1", "created_at": "2026-01-10T00:00:00Z", "evidence_ids": ["ev1"]},
                {"id": "c2", "created_at": "2026-01-20T00:00:00Z", "evidence_ids": ["ev2"]},
            ],
            "claim_count": 2,
            "evidence_ids": ["ev1", "ev2"],
            "evidence_count": 2,
        }
        filtered = _filter_topic_recall_by_time(result, since="2026-01-15", until=None)
        assert len(filtered["claims"]) == 1
        assert filtered["claims"][0]["id"] == "c2"

    def test_until_with_z_suffix(self) -> None:
        from openeternal.cli.commands.recall import _filter_topic_recall_by_time
        result = {
            "claims": [
                {"id": "c1", "created_at": "2026-01-10T00:00:00Z", "evidence_ids": ["ev1"]},
                {"id": "c2", "created_at": "2026-01-20T00:00:00Z", "evidence_ids": ["ev2"]},
            ],
            "claim_count": 2,
            "evidence_ids": ["ev1", "ev2"],
            "evidence_count": 2,
        }
        filtered = _filter_topic_recall_by_time(result, since=None, until="2026-01-15")
        assert len(filtered["claims"]) == 1
        assert filtered["claims"][0]["id"] == "c1"
