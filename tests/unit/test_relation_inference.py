from __future__ import annotations

import asyncio

from openeternal.core.graph import (
    ClaimRelationCandidate,
    ClaimRelationInferencer,
    LLMClaimRelationInferencer,
    RelationInferenceFailureReason,
)
from openeternal.core.memory import Claim


def _claim(
    claim_id: str,
    *,
    claim_type: str,
    entity_key: str,
    content: str,
    created_at: str,
) -> Claim:
    return Claim(
        id=claim_id,
        claim_type=claim_type,
        entity_key=entity_key,
        content=content,
        confidence=0.9,
        evidence_ids=["ev-001"],
        created_at=created_at,
    )


def test_relation_inferencer_proposes_implies_for_boundary_preference_pair() -> None:
    inferencer = ClaimRelationInferencer()
    claims = [
        _claim(
            "claim-001",
            claim_type="boundary",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice prefers quiet dinners after work",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = inferencer.infer(claims)

    assert len(batch.candidates) == 1
    assert len(batch.proposals) == 1
    proposal = batch.proposals[0]
    assert proposal.relation_type == "IMPLIES"
    assert proposal.source_claim_id == "claim-001"
    assert proposal.target_claim_id == "claim-002"
    assert "boundary and preference" in proposal.reason


def test_relation_inferencer_proposes_contradicts_for_negation_mismatch() -> None:
    inferencer = ClaimRelationInferencer()
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice drinks coffee every morning",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice does not drink coffee every morning",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = inferencer.infer(claims)

    assert len(batch.proposals) == 1
    proposal = batch.proposals[0]
    assert proposal.relation_type == "CONTRADICTS"
    assert proposal.source_claim_id == "claim-001"
    assert proposal.target_claim_id == "claim-002"
    assert "negation polarity" in proposal.reason


def test_relation_inferencer_records_skip_audit_for_unsupported_pairs() -> None:
    inferencer = ClaimRelationInferencer()
    claims = {
        "claim-001": _claim(
            "claim-001",
            claim_type="identity",
            entity_key="person:alice",
            content="Alice is a designer",
            created_at="2026-04-02T00:00:00Z",
        ),
        "claim-002": _claim(
            "claim-002",
            claim_type="event",
            entity_key="person:alice",
            content="Alice joined the design team",
            created_at="2026-04-02T00:01:00Z",
        ),
    }
    candidates = [
        ClaimRelationCandidate(
            left_claim_id="claim-001",
            right_claim_id="claim-002",
            entity_key="person:alice",
            shared_tokens=("alice", "design"),
            left_claim_type="identity",
            right_claim_type="event",
        )
    ]

    batch = inferencer.infer_candidates(claims, candidates)
    audit = batch.audit().to_dict()

    assert audit["candidate_count"] == 1
    assert audit["proposal_count"] == 0
    assert audit["skipped_count"] == 1
    assert audit["failed_count"] == 0
    assert audit["failure_preview"][0]["failure_reason"] == (
        RelationInferenceFailureReason.UNSUPPORTED_PAIR.value
    )


def test_relation_inferencer_supports_relation_sibling_scope_candidates() -> None:
    inferencer = ClaimRelationInferencer()
    claims = [
        _claim(
            "claim-001",
            claim_type="relation",
            entity_key="user.relation.xiaoli.history",
            content="User and Xiaoli were close university classmates",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="relation",
            entity_key="user.relation.xiaoli.current",
            content="User and Xiaoli are now close business partners",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = inferencer.infer(claims)

    assert len(batch.candidates) == 1
    assert len(batch.proposals) == 1
    proposal = batch.proposals[0]
    assert proposal.relation_type == "RELATED_TO"
    assert proposal.source_claim_id == "claim-001"
    assert proposal.target_claim_id == "claim-002"
    assert "same candidate scope" in proposal.reason


class _FakeGatewayResponse:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeGateway:
    def __init__(self, response_content: str) -> None:
        self._response_content = response_content

    async def generate(self, prompt: str, **_: object) -> _FakeGatewayResponse:
        assert "Return only one JSON object" in prompt
        return _FakeGatewayResponse(self._response_content)


class _RaisingGateway:
    async def generate(self, prompt: str, **_: object) -> _FakeGatewayResponse:
        raise RuntimeError("provider offline")


def test_llm_relation_inferencer_proposes_relation_from_provider_json() -> None:
    inferencer = LLMClaimRelationInferencer(
        _FakeGateway(
            """
            {
              "has_relation": true,
              "relation_type": "IMPLIES",
              "confidence": 0.91,
              "reason": "boundary implies preference",
              "source_claim_id": "claim-001",
              "target_claim_id": "claim-002"
            }
            """
        )
    )
    claims = [
        _claim(
            "claim-001",
            claim_type="boundary",
            entity_key="person:alice",
            content="Alice needs quiet evenings after work",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice prefers quiet dinners after work",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = asyncio.run(inferencer.infer(claims))

    assert len(batch.proposals) == 1
    proposal = batch.proposals[0]
    assert proposal.relation_type == "IMPLIES"
    assert proposal.confidence == 0.91
    assert proposal.inferred_by == "llm"
    assert proposal.evidence_ids == ("ev-001",)


def test_llm_relation_inferencer_marks_no_relation_as_skipped() -> None:
    inferencer = LLMClaimRelationInferencer(
        _FakeGateway(
            """
            {
              "has_relation": false,
              "relation_type": null,
              "confidence": 0.0,
              "reason": "same person but unrelated facts",
              "source_claim_id": "claim-001",
              "target_claim_id": "claim-002"
            }
            """
        )
    )
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee in the morning",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes tea in the evening",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = asyncio.run(inferencer.infer(claims))

    assert len(batch.proposals) == 0
    audit = batch.audit().to_dict()
    assert audit["skipped_count"] == 1
    assert audit["failure_preview"][0]["failure_reason"] == (
        RelationInferenceFailureReason.NO_RELATION.value
    )


def test_llm_relation_inferencer_marks_malformed_json_as_parse_error() -> None:
    inferencer = LLMClaimRelationInferencer(_FakeGateway("not json at all"))
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee every morning",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice buys coffee beans every morning",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = asyncio.run(inferencer.infer(claims))

    assert len(batch.proposals) == 0
    audit = batch.audit().to_dict()
    assert audit["failed_count"] == 1
    assert audit["failure_preview"][0]["failure_reason"] == (
        RelationInferenceFailureReason.PARSE_ERROR.value
    )


def test_llm_relation_inferencer_maps_provider_exception_to_provider_error() -> None:
    inferencer = LLMClaimRelationInferencer(_RaisingGateway())
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes coffee every morning",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice buys coffee beans every morning",
            created_at="2026-04-02T00:01:00Z",
        ),
    ]

    batch = asyncio.run(inferencer.infer(claims))

    assert len(batch.proposals) == 0
    audit = batch.audit().to_dict()
    assert audit["failed_count"] == 1
    assert audit["failure_preview"][0]["failure_reason"] == (
        RelationInferenceFailureReason.PROVIDER_ERROR.value
    )


def test_llm_relation_inferencer_keeps_rule_protocol_for_unsupported_pairs() -> None:
    inferencer = LLMClaimRelationInferencer(_FakeGateway("{}"))
    claims = {
        "claim-001": _claim(
            "claim-001",
            claim_type="identity",
            entity_key="person:alice",
            content="Alice is a designer",
            created_at="2026-04-02T00:00:00Z",
        ),
        "claim-002": _claim(
            "claim-002",
            claim_type="event",
            entity_key="person:alice",
            content="Alice joined the design team",
            created_at="2026-04-02T00:01:00Z",
        ),
    }
    candidates = [
        ClaimRelationCandidate(
            left_claim_id="claim-001",
            right_claim_id="claim-002",
            entity_key="person:alice",
            shared_tokens=("alice", "design"),
            left_claim_type="identity",
            right_claim_type="event",
        )
    ]

    batch = asyncio.run(inferencer.infer_candidates(claims, candidates))

    assert len(batch.proposals) == 0
    audit = batch.audit().to_dict()
    assert audit["skipped_count"] == 1
    assert audit["failure_preview"][0]["failure_reason"] == (
        RelationInferenceFailureReason.UNSUPPORTED_PAIR.value
    )
