from __future__ import annotations

from openeternal.core.graph import ClaimRelationCandidateGenerator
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


def test_candidate_generator_matches_same_entity_key_and_shared_tokens() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes hand-brew coffee every morning",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice buys coffee beans every morning",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    candidates = generator.generate(claims)
    assert len(candidates) == 1
    assert candidates[0].left_claim_id == "claim-001"
    assert candidates[0].right_claim_id == "claim-002"
    assert candidates[0].entity_key == "person:alice"
    assert "coffee" in candidates[0].shared_tokens


def test_candidate_generator_rejects_cross_entity_pairs() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="prefers coffee at work",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:bob",
            content="prefers coffee at work",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    assert generator.generate(claims) == []


def test_candidate_generator_allows_boundary_preference_pair() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="boundary",
            entity_key="person:alice",
            content="needs quiet evenings after work",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="prefers quiet dinners after work",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    candidates = generator.generate(claims)
    assert len(candidates) == 1
    assert candidates[0].left_claim_type == "boundary"
    assert candidates[0].right_claim_type == "preference"


def test_candidate_generator_rejects_incompatible_claim_types() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="event",
            entity_key="person:alice",
            content="joined the design team in April",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="identity",
            entity_key="person:alice",
            content="is a product designer",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    assert generator.generate(claims) == []


def test_candidate_generator_respects_time_window() -> None:
    generator = ClaimRelationCandidateGenerator(lookback_days=30)
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="likes coffee before meetings",
            created_at="2026-01-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="likes coffee before standup",
            created_at="2026-03-15T00:00:00Z",
        ),
    ]

    assert generator.generate(claims) == []


def test_candidate_generator_requires_token_overlap() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="likes coffee before meetings",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="preference",
            entity_key="person:alice",
            content="runs every morning in the park",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    assert generator.generate(claims) == []


def test_candidate_generator_returns_stable_deduped_order() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-010",
            claim_type="preference",
            entity_key="person:alice",
            content="coffee at work with local oat milk",
            created_at="2026-04-02T00:00:00Z",
        ),
        _claim(
            "claim-009",
            claim_type="preference",
            entity_key="person:alice",
            content="coffee after work with local friends",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-011",
            claim_type="preference",
            entity_key="person:alice",
            content="coffee beans from local shops",
            created_at="2026-04-03T00:00:00Z",
        ),
    ]

    candidates = generator.generate(claims)
    assert [(candidate.left_claim_id, candidate.right_claim_id) for candidate in candidates] == [
        ("claim-009", "claim-010"),
    ]


def test_candidate_generator_allows_relation_sibling_scope_pairing() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="relation",
            entity_key="user.relation.xiaoli.history",
            content="User and Xiaoli were close university classmates",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="relation",
            entity_key="user.relation.xiaoli.current",
            content="User and Xiaoli are now close business partners",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    candidates = generator.generate(claims)
    assert len(candidates) == 1
    assert candidates[0].entity_key == "user.relation.xiaoli"
    assert candidates[0].left_entity_key == "user.relation.xiaoli.history"
    assert candidates[0].right_entity_key == "user.relation.xiaoli.current"
    assert "xiaoli" in candidates[0].shared_tokens


def test_candidate_generator_keeps_relation_scope_pairing_narrow() -> None:
    generator = ClaimRelationCandidateGenerator()
    claims = [
        _claim(
            "claim-001",
            claim_type="relation",
            entity_key="user.relation.xiaoli.history",
            content="User and Xiaoli were close university classmates",
            created_at="2026-04-01T00:00:00Z",
        ),
        _claim(
            "claim-002",
            claim_type="relation",
            entity_key="user.relation.xiaowang.current",
            content="User and Xiaowang are now business partners",
            created_at="2026-04-02T00:00:00Z",
        ),
    ]

    assert generator.generate(claims) == []
