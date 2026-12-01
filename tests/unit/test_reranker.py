"""Unit tests for rule-based reranker."""

from __future__ import annotations

from openeternal.core.recall.reranker import RuleBasedReranker


def test_rule_based_reranker_adds_score_field() -> None:
    r = RuleBasedReranker()
    out = r.rerank(
        query="妈妈",
        candidates=[
            {
                "id": "c1",
                "entity_key": "person:mother.preference",
                "content": "妈妈喜欢喝咖啡",
                "confidence": 0.8,
                "created_at": "2026-01-01T00:00:00Z",
            }
        ],
    )
    assert len(out) == 1
    assert "_rerank_score" in out[0]
    assert isinstance(out[0]["_rerank_score"], float)
    assert "_rerank_debug" in out[0]
    debug = out[0]["_rerank_debug"]
    assert "weights" in debug
    assert "components" in debug


def test_rule_based_reranker_prefers_higher_confidence_when_other_features_equal() -> None:
    r = RuleBasedReranker(weight_exact_match=0.0, weight_recency=0.0, weight_confidence=1.0)

    out = r.rerank(
        query="",
        candidates=[
            {
                "id": "low",
                "entity_key": "k",
                "content": "x",
                "confidence": 0.2,
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": "high",
                "entity_key": "k",
                "content": "x",
                "confidence": 0.9,
                "created_at": "2026-01-01T00:00:00Z",
            },
        ],
    )

    scores = {x["id"]: x["_rerank_score"] for x in out}
    assert scores["high"] > scores["low"]


def test_rule_based_reranker_exact_match_boosts_content_hit() -> None:
    r = RuleBasedReranker(weight_exact_match=1.0, weight_recency=0.0, weight_confidence=0.0)

    out = r.rerank(
        query="coffee",
        candidates=[
            {
                "id": "hit",
                "entity_key": "k",
                "content": "I like coffee",
                "confidence": 0.0,
                "created_at": "",
            },
            {
                "id": "miss",
                "entity_key": "k",
                "content": "I like tea",
                "confidence": 0.0,
                "created_at": "",
            },
        ],
    )

    scores = {x["id"]: x["_rerank_score"] for x in out}
    assert scores["hit"] > scores["miss"]


def test_rule_based_reranker_from_env_overrides_weights(monkeypatch) -> None:
    monkeypatch.setenv("OPENETERNAL_RERANK_WEIGHT_EXACT_MATCH", "0")
    monkeypatch.setenv("OPENETERNAL_RERANK_WEIGHT_CONFIDENCE", "1")
    monkeypatch.setenv("OPENETERNAL_RERANK_WEIGHT_RECENCY", "0")
    monkeypatch.setenv("OPENETERNAL_RERANK_RECENCY_HALF_LIFE_DAYS", "30")

    r = RuleBasedReranker.from_env()
    out = r.rerank(
        query="coffee",
        candidates=[
            {
                "id": "low",
                "entity_key": "k",
                "content": "coffee",
                "confidence": 0.1,
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": "high",
                "entity_key": "k",
                "content": "tea",
                "confidence": 0.9,
                "created_at": "2026-01-01T00:00:00Z",
            },
        ],
    )

    scores = {x["id"]: x["_rerank_score"] for x in out}
    assert scores["high"] > scores["low"]


def test_rule_based_reranker_recency_boost() -> None:
    """Recent items score higher than old items when recency weight is dominant."""
    r = RuleBasedReranker(weight_exact_match=0.0, weight_confidence=0.0, weight_recency=1.0)

    out = r.rerank(
        query="",
        candidates=[
            {
                "id": "old",
                "entity_key": "k",
                "content": "x",
                "confidence": 0.5,
                "created_at": "2020-01-01T00:00:00Z",
            },
            {
                "id": "recent",
                "entity_key": "k",
                "content": "x",
                "confidence": 0.5,
                "created_at": "2026-05-09T00:00:00Z",
            },
        ],
    )

    scores = {x["id"]: x["_rerank_score"] for x in out}
    assert scores["recent"] > scores["old"]


def test_rule_based_reranker_empty_query_no_exact_match() -> None:
    """Empty query yields zero exact_match component."""
    r = RuleBasedReranker(weight_exact_match=1.0, weight_confidence=0.0, weight_recency=0.0)

    out = r.rerank(
        query="",
        candidates=[
            {
                "id": "c1",
                "entity_key": "coffee",
                "content": "coffee beans",
                "confidence": 0.5,
                "created_at": "",
            },
        ],
    )

    assert out[0]["_rerank_score"] == 0.0
    assert out[0]["_rerank_debug"]["components"]["exact_match"] == 0.0


def test_rule_based_reranker_entity_key_match() -> None:
    """Matching entity_key counts as an exact hit."""
    r = RuleBasedReranker(weight_exact_match=1.0, weight_recency=0.0, weight_confidence=0.0)

    out = r.rerank(
        query="mother",
        candidates=[
            {
                "id": "key_hit",
                "entity_key": "person:mother.preference",
                "content": "no match here",
                "confidence": 0.0,
                "created_at": "",
            },
            {
                "id": "miss",
                "entity_key": "person:father.preference",
                "content": "no match here either",
                "confidence": 0.0,
                "created_at": "",
            },
        ],
    )

    scores = {x["id"]: x["_rerank_score"] for x in out}
    assert scores["key_hit"] > scores["miss"]
