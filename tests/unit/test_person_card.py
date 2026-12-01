"""Unit tests for person card module."""

from __future__ import annotations

from unittest.mock import MagicMock

from openeternal.core.recall.answer_contract import (
    RecallAnswerMode,
    build_answer_contract,
)
from openeternal.core.recall.person_card import (
    PersonCard,
    PersonCardService,
    PersonRecallSelection,
    SessionMemorySelection,
    resolve_person_key,
)

# ---------------------------------------------------------------------------
# resolve_person_key
# ---------------------------------------------------------------------------


def test_resolve_person_key_direct_person_prefix() -> None:
    result = resolve_person_key("person:mother", alias_map={})
    assert result == "person:mother"


def test_resolve_person_key_exact_match_in_alias_map() -> None:
    alias_map = {"person:mother": ["妈妈", "mom"]}
    result = resolve_person_key("person:mother", alias_map=alias_map)
    assert result == "person:mother"


def test_resolve_person_key_alias_lookup() -> None:
    alias_map = {"person:mother": ["妈妈", "mom"]}
    result = resolve_person_key("妈妈", alias_map=alias_map)
    assert result == "person:mother"


def test_resolve_person_key_alias_lookup_english() -> None:
    alias_map = {"person:mother": ["妈妈", "mom"]}
    result = resolve_person_key("mom", alias_map=alias_map)
    assert result == "person:mother"


def test_resolve_person_key_not_found() -> None:
    alias_map = {"person:mother": ["妈妈", "mom"]}
    result = resolve_person_key("unknown", alias_map=alias_map)
    assert result is None


def test_resolve_person_key_empty_string() -> None:
    result = resolve_person_key("", alias_map={"person:x": ["a"]})
    assert result is None


def test_resolve_person_key_whitespace_only() -> None:
    result = resolve_person_key("   ", alias_map={"person:x": ["a"]})
    assert result is None


def test_resolve_person_key_strips_whitespace() -> None:
    alias_map = {"person:mother": ["妈妈"]}
    result = resolve_person_key("  妈妈  ", alias_map=alias_map)
    assert result == "person:mother"


def test_resolve_person_key_none_name() -> None:
    result = resolve_person_key(None, alias_map={})  # type: ignore[arg-type]
    assert result is None


# ---------------------------------------------------------------------------
# PersonCard dataclass
# ---------------------------------------------------------------------------


def test_person_card_to_dict() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    card = PersonCard(
        person_key="person:mother",
        display_name="Mother",
        aliases=["妈妈", "mom"],
        evidence_count=5,
        claim_count=3,
        evidences=[{"id": "e1"}],
        claims=[{"id": "c1"}],
        answer_contract=contract,
    )
    d = card.to_dict()
    assert d["person_key"] == "person:mother"
    assert d["display_name"] == "Mother"
    assert d["aliases"] == ["妈妈", "mom"]
    assert d["evidence_count"] == 5
    assert d["claim_count"] == 3
    # memory_audit is None -> stripped from output by to_dict()
    assert "memory_audit" not in d


def test_person_card_to_dict_with_memory_audit() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    audit = {"level_counts": {"working": 2}}
    card = PersonCard(
        person_key="person:father",
        display_name="Father",
        aliases=[],
        evidence_count=0,
        claim_count=0,
        evidences=[],
        claims=[],
        answer_contract=contract,
        memory_audit=audit,
    )
    d = card.to_dict()
    assert "memory_audit" in d
    assert d["memory_audit"] == audit


def test_person_card_to_dict_without_memory_audit() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    card = PersonCard(
        person_key="person:father",
        display_name="Father",
        aliases=[],
        evidence_count=0,
        claim_count=0,
        evidences=[],
        claims=[],
        answer_contract=contract,
    )
    d = card.to_dict()
    assert "memory_audit" not in d


def test_person_card_default_fields() -> None:
    contract = build_answer_contract(mode=RecallAnswerMode.REFUSED)
    card = PersonCard(
        person_key="person:x",
        display_name="X",
        aliases=[],
        evidence_count=0,
        claim_count=0,
        evidences=[],
        claims=[],
        answer_contract=contract,
    )
    assert card.category_suggestions == []
    assert card.session_memory_count == 0
    assert card.session_memories == []
    assert card.timeline_bucket_count == 0
    assert card.timeline == []
    assert card.memory_audit is None


# ---------------------------------------------------------------------------
# PersonRecallSelection dataclass
# ---------------------------------------------------------------------------


def test_person_recall_selection_fields() -> None:
    selection = PersonRecallSelection(
        person_key="person:mother",
        aliases=["妈妈"],
        matched_evidence_rows=["e1", "e2"],
        visible_evidence_rows=["e1"],
        relevant_claim_rows=["c1", "c2"],
        active_claim_rows=["c1"],
        person_active_claim_rows=["c1"],
    )
    assert selection.person_key == "person:mother"
    assert len(selection.matched_evidence_rows) == 2
    assert len(selection.visible_evidence_rows) == 1
    assert len(selection.person_active_claim_rows) == 1


# ---------------------------------------------------------------------------
# SessionMemorySelection dataclass
# ---------------------------------------------------------------------------


def test_session_memory_selection_fields() -> None:
    selection = SessionMemorySelection(
        visible_memories=[{"content": "test"}],
        timeline_memories=[],
        total_count=1,
    )
    assert selection.total_count == 1
    assert len(selection.visible_memories) == 1


# ---------------------------------------------------------------------------
# PersonCardService -- _group_causal_chains (static)
# ---------------------------------------------------------------------------


def test_group_causal_chains_empty() -> None:
    chains = PersonCardService._group_causal_chains({}, set())
    assert chains == []


def test_group_causal_chains_single_node() -> None:
    chains = PersonCardService._group_causal_chains({"c1": []}, {"c1"})
    # Single node -> no chain (needs >= 2)
    assert chains == []


def test_group_causal_chains_two_connected() -> None:
    chains = PersonCardService._group_causal_chains(
        {"c1": ["c2"], "c2": []},
        {"c1", "c2"},
    )
    assert len(chains) == 1
    assert set(chains[0]) == {"c1", "c2"}


def test_group_causal_chains_disconnected() -> None:
    chains = PersonCardService._group_causal_chains(
        {"c1": [], "c2": []},
        {"c1", "c2"},
    )
    # Disconnected single nodes -> no chains
    assert chains == []


def test_group_causal_chains_three_connected() -> None:
    chains = PersonCardService._group_causal_chains(
        {"c1": ["c2"], "c2": ["c3"], "c3": []},
        {"c1", "c2", "c3"},
    )
    assert len(chains) == 1
    assert set(chains[0]) == {"c1", "c2", "c3"}


# ---------------------------------------------------------------------------
# PersonCardService -- _identify_root_causes (static)
# ---------------------------------------------------------------------------


def test_identify_root_causes_empty() -> None:
    roots = PersonCardService._identify_root_causes({}, set())
    assert roots == []


def test_identify_root_causes_single_chain() -> None:
    roots = PersonCardService._identify_root_causes(
        {"c1": ["c2"], "c2": []},
        {"c1", "c2"},
    )
    # c1 implies c2, c1 is not implied by anyone -> root cause
    assert roots == ["c1"]


def test_identify_root_causes_no_outgoing() -> None:
    roots = PersonCardService._identify_root_causes(
        {"c1": [], "c2": []},
        {"c1", "c2"},
    )
    # No outgoing edges -> no root causes
    assert roots == []


def test_identify_root_causes_two_roots() -> None:
    roots = PersonCardService._identify_root_causes(
        {"c1": ["c3"], "c2": ["c3"], "c3": []},
        {"c1", "c2", "c3"},
    )
    # c1 and c2 both imply c3, neither is implied -> both root causes
    assert set(roots) == {"c1", "c2"}


def test_identify_root_causes_all_implied() -> None:
    roots = PersonCardService._identify_root_causes(
        {"c1": ["c2"], "c2": ["c3"], "c3": ["c1"]},
        {"c1", "c2", "c3"},
    )
    # Every node is implied by another -> no root causes
    assert roots == []


# ---------------------------------------------------------------------------
# PersonCardService -- _compute_preference_trends (static)
# ---------------------------------------------------------------------------


def test_compute_preference_trends_empty() -> None:
    trends = PersonCardService._compute_preference_trends([])
    assert trends == []


def test_compute_preference_trends_single_entry_returns_empty() -> None:
    """With fewer than 2 entries, returns empty (early return)."""
    entries = [
        {
            "claim_id": "c1",
            "content": "likes coffee",
            "confidence": 0.8,
            "created_at": "2026-01-01",
        },
    ]
    trends = PersonCardService._compute_preference_trends(entries)
    assert trends == []


def test_compute_preference_trends_emerging_single_occurrence() -> None:
    """When two entries share the same topic key and one group has a single
    occurrence, it should be classified as 'emerging'."""
    entries = [
        {
            "claim_id": "c1",
            "content": "likes coffee",
            "confidence": 0.8,
            "created_at": "2026-01-01",
        },
        {
            "claim_id": "c2",
            "content": "enjoys hiking",
            "confidence": 0.7,
            "created_at": "2026-02-01",
        },
    ]
    trends = PersonCardService._compute_preference_trends(entries)
    # Each topic key appears once -> "emerging"
    emerging = [t for t in trends if t["trend_type"] == "emerging"]
    assert len(emerging) == 2


def test_compute_preference_trends_reinforced() -> None:
    entries = [
        {
            "claim_id": "c1",
            "content": "likes coffee",
            "confidence": 0.5,
            "created_at": "2026-01-01",
        },
        {
            "claim_id": "c2",
            "content": "likes coffee a lot",
            "confidence": 0.9,
            "created_at": "2026-06-01",
        },
    ]
    trends = PersonCardService._compute_preference_trends(entries)
    # "likes coffee" and "likes coffee" share first 2 words
    coffee_trends = [t for t in trends if "likes" in t["topic"]]
    assert len(coffee_trends) >= 1
    reinforced = [t for t in coffee_trends if t["trend_type"] == "reinforced"]
    assert len(reinforced) == 1


def test_compute_preference_trends_shifted() -> None:
    entries = [
        {
            "claim_id": "c1",
            "content": "likes coffee",
            "confidence": 0.9,
            "created_at": "2026-01-01",
        },
        {
            "claim_id": "c2",
            "content": "likes coffee less",
            "confidence": 0.3,
            "created_at": "2026-06-01",
        },
    ]
    trends = PersonCardService._compute_preference_trends(entries)
    coffee_trends = [t for t in trends if "likes" in t["topic"]]
    shifted = [t for t in coffee_trends if t["trend_type"] == "shifted"]
    assert len(shifted) == 1


def test_compute_preference_trends_stable() -> None:
    entries = [
        {
            "claim_id": "c1",
            "content": "likes coffee",
            "confidence": 0.7,
            "created_at": "2026-01-01",
        },
        {
            "claim_id": "c2",
            "content": "likes coffee daily",
            "confidence": 0.75,
            "created_at": "2026-06-01",
        },
    ]
    trends = PersonCardService._compute_preference_trends(entries)
    coffee_trends = [t for t in trends if "likes" in t["topic"]]
    stable = [t for t in coffee_trends if t["trend_type"] == "stable"]
    assert len(stable) == 1


# ---------------------------------------------------------------------------
# PersonCardService -- _build_unresolved_conflicts (static)
# ---------------------------------------------------------------------------


def test_build_unresolved_conflicts_empty() -> None:
    result = PersonCardService._build_unresolved_conflicts(claim_rows=[])
    assert result == []


def test_build_unresolved_conflicts_no_flagged() -> None:
    row = MagicMock()
    row.state = "active"
    row.id = "c1"
    row.content = "test"
    row.confidence = 0.8
    row.created_at = "2026-01-01"
    row.evidence_ids = '["e1"]'
    result = PersonCardService._build_unresolved_conflicts(claim_rows=[row])
    assert result == []


def test_build_unresolved_conflicts_with_flagged() -> None:
    row = MagicMock()
    row.state = "flagged"
    row.id = "c1"
    row.content = "conflicting claim"
    row.confidence = 0.5
    row.created_at = "2026-01-01"
    row.evidence_ids = '["e1"]'
    result = PersonCardService._build_unresolved_conflicts(claim_rows=[row])
    assert len(result) == 1
    assert result[0]["claim_id"] == "c1"
    assert result[0]["content"] == "conflicting claim"
    assert result[0]["confidence"] == 0.5


# ---------------------------------------------------------------------------
# PersonCard cache (module-level functions)
# ---------------------------------------------------------------------------

import threading

from openeternal.core.recall.person_card import (
    get_cached_person_card,
    invalidate_person_card_cache,
    put_person_card_cache,
)


def _make_card(person_key: str = "person:test") -> PersonCard:
    contract = build_answer_contract(mode=RecallAnswerMode.GROUNDED)
    return PersonCard(
        person_key=person_key,
        display_name="Test",
        aliases=[],
        evidence_count=0,
        claim_count=0,
        evidences=[],
        claims=[],
        answer_contract=contract,
    )


def test_cache_put_and_get() -> None:
    invalidate_person_card_cache()
    card = _make_card()
    put_person_card_cache("k1", card)
    assert get_cached_person_card("k1") is card
    invalidate_person_card_cache()


def test_cache_miss_returns_none() -> None:
    invalidate_person_card_cache()
    assert get_cached_person_card("nonexistent") is None


def test_cache_invalidate_all() -> None:
    invalidate_person_card_cache()
    put_person_card_cache("a", _make_card("person:a"))
    put_person_card_cache("b", _make_card("person:b"))
    removed = invalidate_person_card_cache()
    assert removed == 2
    assert get_cached_person_card("a") is None
    assert get_cached_person_card("b") is None


def test_cache_invalidate_by_person_key() -> None:
    invalidate_person_card_cache()
    put_person_card_cache("person:a|x", _make_card("person:a"))
    put_person_card_cache("person:b|x", _make_card("person:b"))
    removed = invalidate_person_card_cache("person:a")
    assert removed == 1
    assert get_cached_person_card("person:a|x") is None
    assert get_cached_person_card("person:b|x") is not None
    invalidate_person_card_cache()


def test_cache_overwrite_entry() -> None:
    invalidate_person_card_cache()
    card1 = _make_card("person:v1")
    card2 = _make_card("person:v2")
    put_person_card_cache("same_key", card1)
    assert get_cached_person_card("same_key") is card1
    put_person_card_cache("same_key", card2)
    assert get_cached_person_card("same_key") is card2
    invalidate_person_card_cache()


def test_cache_invalidate_empty() -> None:
    invalidate_person_card_cache()
    removed = invalidate_person_card_cache()
    assert removed == 0


def test_cache_thread_safety_concurrent_access() -> None:
    """Smoke test: concurrent puts and gets should not raise."""
    invalidate_person_card_cache()
    errors: list[Exception] = []

    def writer(start: int) -> None:
        try:
            for i in range(start, start + 20):
                put_person_card_cache(f"k{i}", _make_card(f"person:{i}"))
        except Exception as exc:
            errors.append(exc)

    def reader() -> None:
        try:
            for i in range(100):
                get_cached_person_card(f"k{i % 20}")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i * 20,)) for i in range(5)]
    threads += [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    invalidate_person_card_cache()
