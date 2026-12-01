"""Unit tests for conflict detection and resolution module."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from openeternal.core.memory.conflict import (
    ConflictInfo,
    ConflictResolver,
    ResolutionResult,
    ResolutionStrategy,
)
from openeternal.core.memory.model import Claim, ClaimState, ClaimType

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_claim(
    *,
    id: str = "claim-001",
    content: str = "likes coffee",
    claim_type: str = ClaimType.PREFERENCE.value,
    entity_key: str = "user.preference.food",
    confidence: float = 0.8,
    state: str = ClaimState.ACTIVE.value,
    evidence_ids: list[str] | None = None,
) -> Claim:
    return Claim(
        id=id,
        claim_type=claim_type,
        entity_key=entity_key,
        content=content,
        confidence=confidence,
        evidence_ids=evidence_ids or ["ev-001"],
        state=state,
        created_at="2026-01-01T00:00:00Z",
    )


def _make_orm_claim(
    *,
    id: str = "claim-old",
    content: str = "likes coffee",
    claim_type: str = ClaimType.PREFERENCE.value,
    entity_key: str = "user.preference.food",
    confidence: float = 0.8,
    state: str = ClaimState.ACTIVE.value,
    evidence_ids: str = '["ev-001"]',
    memory_level: str = "working",
    last_accessed_at: str | None = None,
    access_count: int = 0,
    expires_at: str | None = None,
    promoted_from: str | None = None,
) -> MagicMock:
    """Create a mock ClaimORM object."""
    orm = MagicMock()
    orm.id = id
    orm.claim_type = claim_type
    orm.entity_key = entity_key
    orm.content = content
    orm.confidence = confidence
    orm.state = state
    orm.evidence_ids = evidence_ids
    orm.evidence_ids_list.return_value = eval(evidence_ids)
    orm.created_at = "2026-01-01T00:00:00Z"
    orm.superseded_by = None
    orm.metadata_json = None
    orm.metadata_dict.return_value = {}
    orm.memory_level = memory_level
    orm.last_accessed_at = last_accessed_at
    orm.access_count = access_count
    orm.expires_at = expires_at
    orm.promoted_from = promoted_from
    return orm


def _make_store(existing_orms: list | None = None) -> MagicMock:
    """Create a mock ClaimStore."""
    store = MagicMock()
    store.get_active_by_entity_key.return_value = existing_orms or []
    return store


# ---------------------------------------------------------------------------
# ResolutionStrategy enum
# ---------------------------------------------------------------------------


def test_resolution_strategy_values() -> None:
    assert ResolutionStrategy.REINFORCE.value == "REINFORCE"
    assert ResolutionStrategy.UPDATE.value == "UPDATE"
    assert ResolutionStrategy.ANNOTATE.value == "ANNOTATE"
    assert ResolutionStrategy.FLAG.value == "FLAG"
    assert ResolutionStrategy.REJECT.value == "REJECT"


# ---------------------------------------------------------------------------
# detect_conflict -- no existing claims
# ---------------------------------------------------------------------------


def test_detect_conflict_no_existing_claims() -> None:
    store = _make_store([])
    resolver = ConflictResolver(store)
    new_claim = _make_claim()
    result = resolver.detect_conflict(new_claim)
    assert result is None


# ---------------------------------------------------------------------------
# detect_conflict -- non-contradictory similar content
# ---------------------------------------------------------------------------


def test_detect_conflict_similar_content_returns_reinforce() -> None:
    old_orm = _make_orm_claim(
        content="likes coffee with sugar",
        claim_type=ClaimType.EVENT.value,
    )
    store = _make_store([old_orm])
    resolver = ConflictResolver(store)
    new_claim = _make_claim(
        content="likes coffee with sugar",
        claim_type=ClaimType.EVENT.value,
    )
    result = resolver.detect_conflict(new_claim)
    assert result is not None
    assert result.suggested_strategy == ResolutionStrategy.REINFORCE
    assert result.is_contradictory is False


# ---------------------------------------------------------------------------
# detect_conflict -- complementary content
# ---------------------------------------------------------------------------


def test_detect_conflict_complementary_content_returns_annotate() -> None:
    old_orm = _make_orm_claim(content="enjoys hiking on weekends")
    store = _make_store([old_orm])
    resolver = ConflictResolver(store)
    new_claim = _make_claim(content="prefers reading books at night")
    result = resolver.detect_conflict(new_claim)
    assert result is not None
    assert result.suggested_strategy == ResolutionStrategy.ANNOTATE
    assert result.is_contradictory is False


# ---------------------------------------------------------------------------
# detect_conflict -- contradictory claims
# ---------------------------------------------------------------------------


def test_detect_conflict_contradictory_high_new_confidence() -> None:
    old_orm = _make_orm_claim(content="likes coffee", confidence=0.5)
    store = _make_store([old_orm])
    resolver = ConflictResolver(store)
    new_claim = _make_claim(content="does not like coffee", confidence=0.9)
    result = resolver.detect_conflict(new_claim)
    assert result is not None
    assert result.is_contradictory is True
    assert result.suggested_strategy == ResolutionStrategy.UPDATE


def test_detect_conflict_contradictory_low_new_confidence() -> None:
    old_orm = _make_orm_claim(content="likes coffee", confidence=0.9)
    store = _make_store([old_orm])
    resolver = ConflictResolver(store)
    new_claim = _make_claim(content="does not like coffee", confidence=0.5)
    result = resolver.detect_conflict(new_claim)
    assert result is not None
    assert result.is_contradictory is True
    assert result.suggested_strategy == ResolutionStrategy.FLAG


def test_detect_conflict_contradictory_equal_confidence() -> None:
    old_orm = _make_orm_claim(content="likes coffee", confidence=0.7)
    store = _make_store([old_orm])
    resolver = ConflictResolver(store)
    new_claim = _make_claim(content="does not like coffee", confidence=0.7)
    result = resolver.detect_conflict(new_claim)
    assert result is not None
    assert result.is_contradictory is True
    # Equal confidence -> FLAG
    assert result.suggested_strategy == ResolutionStrategy.FLAG


# ---------------------------------------------------------------------------
# _is_contradictory
# ---------------------------------------------------------------------------


def test_is_contradictory_different_claim_type() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(claim_type=ClaimType.EVENT.value, content="went to Paris")
    new = _make_claim(claim_type=ClaimType.PREFERENCE.value, content="does not like Paris")
    assert resolver._is_contradictory(old, new) is False


def test_is_contradictory_one_has_negation() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(content="likes coffee")
    new = _make_claim(content="does not like coffee")
    assert resolver._is_contradictory(old, new) is True


def test_is_contradictory_neither_has_negation() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(content="likes coffee")
    new = _make_claim(content="likes tea")
    assert resolver._is_contradictory(old, new) is False


def test_is_contradictory_both_have_negation() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(content="does not like coffee")
    new = _make_claim(content="does not like tea")
    assert resolver._is_contradictory(old, new) is False


def test_is_contradictory_chinese_negation() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(content="喜欢咖啡")
    new = _make_claim(content="不喜欢咖啡")
    assert resolver._is_contradictory(old, new) is True


# ---------------------------------------------------------------------------
# _is_similar
# ---------------------------------------------------------------------------


def test_is_similar_high_overlap() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("likes coffee with sugar", "likes coffee with milk") is True


def test_is_similar_low_overlap() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("likes coffee", "enjoys hiking on weekends") is False


def test_is_similar_empty_strings() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("", "") is False


def test_is_similar_identical() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("hello world", "hello world") is True


# ---------------------------------------------------------------------------
# _suggest_strategy -- no old claim
# ---------------------------------------------------------------------------


def test_suggest_strategy_no_old_claim() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    new = _make_claim()
    strategy = resolver._suggest_strategy(None, new, False)
    assert strategy == ResolutionStrategy.REINFORCE


# ---------------------------------------------------------------------------
# resolve -- REINFORCE
# ---------------------------------------------------------------------------


def test_resolve_reinforce() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1", confidence=0.7)
    new = _make_claim(id="new-1", confidence=0.8)
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=False,
        suggested_strategy=ResolutionStrategy.REINFORCE,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.REINFORCE
    assert result.success is True
    store.insert.assert_called_once()


# ---------------------------------------------------------------------------
# resolve -- UPDATE
# ---------------------------------------------------------------------------


def test_resolve_update() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1")
    new = _make_claim(id="new-1")
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=True,
        suggested_strategy=ResolutionStrategy.UPDATE,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.UPDATE
    assert result.success is True
    store.update_state.assert_called_once()
    store.insert.assert_called_once()


# ---------------------------------------------------------------------------
# resolve -- ANNOTATE
# ---------------------------------------------------------------------------


def test_resolve_annotate() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1")
    new = _make_claim(id="new-1")
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=False,
        suggested_strategy=ResolutionStrategy.ANNOTATE,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.ANNOTATE
    assert result.success is True


# ---------------------------------------------------------------------------
# resolve -- FLAG
# ---------------------------------------------------------------------------


def test_resolve_flag() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1")
    new = _make_claim(id="new-1")
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=True,
        suggested_strategy=ResolutionStrategy.FLAG,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.FLAG
    assert result.success is True


# ---------------------------------------------------------------------------
# resolve -- REJECT
# ---------------------------------------------------------------------------


def test_resolve_reject() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1")
    new = _make_claim(id="new-1")
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=True,
        suggested_strategy=ResolutionStrategy.REJECT,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.REJECT
    assert result.success is False
    # REJECT should not insert the new claim
    store.insert.assert_not_called()


# ---------------------------------------------------------------------------
# ConflictInfo and ResolutionResult dataclasses
# ---------------------------------------------------------------------------


def test_conflict_info_fields() -> None:
    old = _make_claim(id="old")
    new = _make_claim(id="new")
    info = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=True,
        suggested_strategy=ResolutionStrategy.FLAG,
    )
    assert info.entity_key == "user.preference.food"
    assert info.old_claim is old
    assert info.new_claim is new
    assert info.is_contradictory is True
    assert info.suggested_strategy == ResolutionStrategy.FLAG


def test_resolution_result_fields() -> None:
    result = ResolutionResult(
        strategy=ResolutionStrategy.UPDATE,
        old_claim_id="old",
        new_claim_id="new",
        reason="updated",
        success=True,
    )
    assert result.strategy == ResolutionStrategy.UPDATE
    assert result.old_claim_id == "old"
    assert result.new_claim_id == "new"
    assert result.success is True


# ---------------------------------------------------------------------------
# Chinese text similarity (bigram tokenization)
# ---------------------------------------------------------------------------


def test_is_similar_chinese_high_overlap() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("喜欢喝咖啡加糖", "喜欢喝咖啡加奶") is True


def test_is_similar_chinese_low_overlap() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("喜欢喝咖啡", "周末去爬山远足") is False


def test_is_similar_chinese_identical() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("今天天气不错", "今天天气不错") is True


def test_is_similar_mixed_language() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    assert resolver._is_similar("Alice 喜欢 coffee", "Alice 喜欢 tea") is True


def test_tokenize_english_words() -> None:
    tokens = ConflictResolver._tokenize("hello world")
    assert "hello" in tokens
    assert "world" in tokens


def test_tokenize_chinese_bigrams() -> None:
    tokens = ConflictResolver._tokenize("喜欢咖啡")
    # Should contain individual chars and bigrams
    assert "喜" in tokens
    assert "欢" in tokens
    assert "喜欢" in tokens
    assert "咖啡" in tokens


# ---------------------------------------------------------------------------
# REINFORCE supersede behavior
# ---------------------------------------------------------------------------


def test_resolve_reinforce_marks_old_superseded() -> None:
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1", confidence=0.7)
    new = _make_claim(id="new-1", confidence=0.8)
    conflict = ConflictInfo(
        entity_key="user.preference.food",
        old_claim=old,
        new_claim=new,
        is_contradictory=False,
        suggested_strategy=ResolutionStrategy.REINFORCE,
    )
    with patch.object(resolver, "_log_audit"):
        result = resolver.resolve(conflict)
    assert result.strategy == ResolutionStrategy.REINFORCE
    # Old claim should be marked as superseded
    store.update_state.assert_called_once_with(
        "old-1", ClaimState.SUPERSEDED.value, new.id
    )


# ---------------------------------------------------------------------------
# Preference/opinion evolution: UPDATE instead of REINFORCE
# ---------------------------------------------------------------------------


def test_suggest_strategy_preference_evolution_uses_update() -> None:
    """Preference claims with similar content should UPDATE, not REINFORCE."""
    store = _make_store()
    resolver = ConflictResolver(store)
    # Content must be similar (Jaccard > 0.5) to trigger the similar branch
    old = _make_claim(id="old-1", content="likes drinking coffee every morning", claim_type=ClaimType.PREFERENCE.value)
    new = _make_claim(id="new-1", content="likes drinking tea every morning", claim_type=ClaimType.PREFERENCE.value)
    strategy = resolver._suggest_strategy(old, new, is_contradictory=False)
    assert strategy == ResolutionStrategy.UPDATE


def test_suggest_strategy_opinion_evolution_uses_update() -> None:
    """Opinion claims with similar content should UPDATE, not REINFORCE."""
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1", content="thinks AI is helpful", claim_type="opinion")
    new = _make_claim(id="new-1", content="thinks AI is dangerous", claim_type="opinion")
    strategy = resolver._suggest_strategy(old, new, is_contradictory=False)
    assert strategy == ResolutionStrategy.UPDATE


def test_suggest_strategy_non_preference_still_reinforces() -> None:
    """Non-preference/opinion claims with similar content should still REINFORCE."""
    store = _make_store()
    resolver = ConflictResolver(store)
    old = _make_claim(id="old-1", content="works at Google", claim_type=ClaimType.EVENT.value)
    new = _make_claim(id="new-1", content="works at Google", claim_type=ClaimType.EVENT.value)
    strategy = resolver._suggest_strategy(old, new, is_contradictory=False)
    assert strategy == ResolutionStrategy.REINFORCE
