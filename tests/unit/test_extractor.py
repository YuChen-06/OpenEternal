"""Unit tests for openeternal.core.memory.extractor"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.extractor import (
    PROMPT_CONTENT_CHAR_LIMIT,
    PROMPT_METADATA_CHAR_LIMIT,
    ExtractionResult,
    MemoryExtractor,
    _canonicalize_person_entity_key,
    _normalize_entity_key,
    _serialize_metadata_for_prompt,
)
from openeternal.core.memory.model import ClaimState

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_evidence(
    *,
    content: str = "test content",
    source: str = "test_source",
    type: str = "text",
    metadata: dict[str, Any] | None = None,
) -> Evidence:
    return Evidence(
        id="ev-001",
        content=content,
        source=source,
        captured_at="2026-01-01T00:00:00Z",
        ingested_at="2026-01-01T00:00:00Z",
        type=type,
        metadata_json=metadata or {},
    )


def _make_extractor(**kwargs: Any) -> MemoryExtractor:
    gateway = MagicMock()
    return MemoryExtractor(gateway=gateway, **kwargs)


# ===========================================================================
# _normalize_entity_key
# ===========================================================================


class TestNormalizeEntityKey:
    def test_empty_string(self) -> None:
        normalized, original = _normalize_entity_key("")
        assert normalized == ""
        assert original is None

    def test_none_input(self) -> None:
        normalized, original = _normalize_entity_key(None)
        assert normalized == ""
        assert original is None

    def test_dotted_person_key_converted(self) -> None:
        normalized, original = _normalize_entity_key("person.alice")
        assert normalized == "person:alice"
        assert original == "person.alice"

    def test_already_normalized_key_unchanged(self) -> None:
        normalized, original = _normalize_entity_key("person:bob")
        assert normalized == "person:bob"
        assert original is None

    def test_user_dot_key_unchanged(self) -> None:
        normalized, original = _normalize_entity_key("user.food.preference")
        assert normalized == "user.food.preference"
        assert original is None

    def test_whitespace_stripped(self) -> None:
        normalized, original = _normalize_entity_key("  person.alice  ")
        assert normalized == "person:alice"
        assert original == "  person.alice  "

    def test_person_dot_empty_suffix(self) -> None:
        normalized, original = _normalize_entity_key("person.")
        # suffix is empty after strip, so no conversion
        assert normalized == "person."
        assert original is None

    def test_person_dot_dot_suffix(self) -> None:
        normalized, original = _normalize_entity_key("person.alice.smith")
        assert normalized == "person:alice.smith"
        assert original == "person.alice.smith"


# ===========================================================================
# _canonicalize_person_entity_key
# ===========================================================================


class TestCanonicalizePersonEntityKey:
    def test_non_person_key_passes_through(self) -> None:
        ev = _make_evidence(metadata={"people": ["person:alice"]})
        result, original = _canonicalize_person_entity_key("user.food.pizza", ev)
        assert result == "user.food.pizza"
        assert original is None

    def test_no_metadata_passes_through(self) -> None:
        ev = _make_evidence(metadata={})
        result, original = _canonicalize_person_entity_key("person:llm_invented", ev)
        assert result == "person:llm_invented"
        assert original is None

    def test_no_people_in_metadata(self) -> None:
        ev = _make_evidence(metadata={"other": "data"})
        result, original = _canonicalize_person_entity_key("person:llm_invented", ev)
        assert result == "person:llm_invented"
        assert original is None

    def test_empty_people_list(self) -> None:
        ev = _make_evidence(metadata={"people": []})
        result, original = _canonicalize_person_entity_key("person:llm_invented", ev)
        assert result == "person:llm_invented"
        assert original is None

    def test_matching_canonical_key_unchanged(self) -> None:
        ev = _make_evidence(metadata={"people": ["person:alice", "person:bob"]})
        result, original = _canonicalize_person_entity_key("person:alice", ev)
        assert result == "person:alice"
        assert original is None

    def test_llm_slug_rewritten_to_first_canonical(self) -> None:
        ev = _make_evidence(metadata={"people": ["person:alice", "person:bob"]})
        result, original = _canonicalize_person_entity_key("person:al", ev)
        assert result == "person:alice"
        assert original == "person:al"

    def test_non_string_people_ignored(self) -> None:
        ev = _make_evidence(metadata={"people": [123, None, "person:alice"]})
        result, original = _canonicalize_person_entity_key("person:llm_slug", ev)
        assert result == "person:alice"
        assert original == "person:llm_slug"

    def test_no_person_prefix_items_in_people(self) -> None:
        ev = _make_evidence(metadata={"people": ["alice", "bob"]})
        result, original = _canonicalize_person_entity_key("person:llm_slug", ev)
        # No canonical keys found
        assert result == "person:llm_slug"
        assert original is None


# ===========================================================================
# _serialize_metadata_for_prompt
# ===========================================================================


class TestSerializeMetadataForPrompt:
    def test_small_metadata_returned_as_json(self) -> None:
        meta = {"people": ["person:alice"], "sender": "alice"}
        result = _serialize_metadata_for_prompt(meta, prompt_profile="current")
        parsed = json.loads(result)
        assert parsed == meta

    def test_truncation_current_profile(self) -> None:
        # Create metadata that exceeds limit
        large_meta = {f"key_{i}": "x" * 200 for i in range(50)}
        result = _serialize_metadata_for_prompt(large_meta, prompt_profile="current")
        assert len(result) <= PROMPT_METADATA_CHAR_LIMIT

    def test_truncation_person_targeted_prioritizes_people(self) -> None:
        large_meta: dict[str, Any] = {
            "people": ["person:alice"],
            "sender": "alice",
            "is_self": False,
        }
        # Add many extra keys to exceed limit
        for i in range(100):
            large_meta[f"extra_{i}"] = "x" * 100

        result = _serialize_metadata_for_prompt(
            large_meta,
            prompt_profile="person_targeted",
        )
        # Result is char-truncated, may break JSON; just check prioritized keys appear
        assert '"people"' in result
        assert '"sender"' in result
        assert '"is_self"' in result
        assert len(result) <= PROMPT_METADATA_CHAR_LIMIT

    def test_person_targeted_adds_truncated_keys(self) -> None:
        large_meta: dict[str, Any] = {
            "people": ["person:alice"],
            "sender": "alice",
        }
        for i in range(100):
            large_meta[f"extra_{i}"] = "x" * 100

        result = _serialize_metadata_for_prompt(
            large_meta,
            prompt_profile="person_targeted",
        )
        # Result is char-truncated, may break JSON; check truncated_keys marker
        assert "_truncated_keys" in result
        assert len(result) <= PROMPT_METADATA_CHAR_LIMIT

    def test_non_dict_metadata_current_profile(self) -> None:
        result = _serialize_metadata_for_prompt(["a", "b"], prompt_profile="current")
        assert json.loads(result) == ["a", "b"]


# ===========================================================================
# MemoryExtractor._build_prompt
# ===========================================================================


class TestBuildPrompt:
    def test_current_profile_uses_standard_template(self) -> None:
        ext = _make_extractor(prompt_profile="current", use_system_prompt=False)
        ev = _make_evidence(
            content="I love pizza",
            source="note.txt",
            type="text",
            metadata={"tags": ["food"]},
        )
        _, prompt = ext._build_prompt(ev)
        assert "Type: text" in prompt
        assert "Source: note.txt" in prompt
        assert "I love pizza" in prompt
        assert "memory extraction assistant" in prompt

    def test_person_targeted_profile_uses_targeted_template(self) -> None:
        ext = _make_extractor(prompt_profile="person_targeted", use_system_prompt=False)
        ev = _make_evidence(content="Alice said hello")
        _, prompt = ext._build_prompt(ev)
        assert "grounded claims" in prompt
        assert "canonical" in prompt.lower()

    def test_content_truncated_at_limit(self) -> None:
        ext = _make_extractor(use_system_prompt=False)
        long_content = "x" * (PROMPT_CONTENT_CHAR_LIMIT + 500)
        ev = _make_evidence(content=long_content)
        _, prompt = ext._build_prompt(ev)
        # The prompt should contain truncated content
        assert "x" * PROMPT_CONTENT_CHAR_LIMIT in prompt
        assert "x" * (PROMPT_CONTENT_CHAR_LIMIT + 500) not in prompt

    def test_empty_content_uses_placeholder(self) -> None:
        ext = _make_extractor(use_system_prompt=False)
        ev = _make_evidence(content="")
        _, prompt = ext._build_prompt(ev)
        assert "(no text content - media file)" in prompt

    def test_system_user_split_current(self) -> None:
        ext = _make_extractor(prompt_profile="current", use_system_prompt=True)
        ev = _make_evidence(content="I love pizza")
        system, user = ext._build_prompt(ev)
        assert "memory extraction assistant" in system
        assert "Claim Schema" in system
        assert "I love pizza" in user
        assert "memory extraction assistant" not in user

    def test_system_user_split_person_targeted(self) -> None:
        ext = _make_extractor(prompt_profile="person_targeted", use_system_prompt=True)
        ev = _make_evidence(content="Alice said hello")
        system, user = ext._build_prompt(ev)
        assert "Person-Binding Rules" in system
        assert "Alice said hello" in user


# ===========================================================================
# MemoryExtractor._parse_response
# ===========================================================================


class TestParseResponse:
    def test_valid_json_array(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        response = json.dumps(
            [
                {
                    "claim_type": "event",
                    "entity_key": "user.test",
                    "content": "test",
                    "confidence": 0.9,
                },
            ]
        )
        claims, errors = ext._parse_response(response, ev)
        assert len(claims) == 1
        assert len(errors) == 0
        assert claims[0].entity_key == "user.test"

    def test_no_json_array(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        claims, errors = ext._parse_response("no json here", ev)
        assert len(claims) == 0
        assert len(errors) == 1
        assert "No JSON array" in errors[0]

    def test_invalid_json(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        claims, errors = ext._parse_response("[invalid json]", ev)
        assert len(claims) == 0
        assert any("JSON parse error" in e for e in errors)

    def test_non_array_json(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        # Object without any brackets — regex won't match
        claims, errors = ext._parse_response('{"key": "value"}', ev)
        assert len(claims) == 0
        assert len(errors) >= 1

    def test_non_object_items_skipped(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        response = json.dumps(["not_an_object", 42, None])
        claims, errors = ext._parse_response(response, ev)
        assert len(claims) == 0
        assert len(errors) == 3  # each item triggers an error

    def test_mixed_valid_and_invalid_items(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        response = json.dumps(
            [
                {
                    "claim_type": "event",
                    "entity_key": "user.test",
                    "content": "ok",
                    "confidence": 0.9,
                },
                {
                    "claim_type": "event",
                    "entity_key": "",
                    "content": "",
                    "confidence": 0.9,
                },  # missing required
            ]
        )
        claims, errors = ext._parse_response(response, ev)
        assert len(claims) == 1
        assert len(errors) == 1

    def test_json_with_markdown_fences(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        response = '```json\n[{"claim_type": "event", "entity_key": "user.test", "content": "test", "confidence": 0.9}]\n```'
        claims, errors = ext._parse_response(response, ev)
        assert len(claims) == 1


# ===========================================================================
# MemoryExtractor._create_claim
# ===========================================================================


class TestCreateClaim:
    def test_basic_claim_creation(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence(type="text")
        data = {
            "claim_type": "event",
            "entity_key": "user.test",
            "content": "User went to Paris",
            "confidence": 0.9,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-001"):
            claim = ext._create_claim(data, ev)
        assert claim.id == "claim-001"
        assert claim.claim_type == "event"
        assert claim.entity_key == "user.test"
        assert claim.content == "User went to Paris"
        assert claim.confidence == 0.9
        assert claim.evidence_ids == ("ev-001",)
        assert claim.state == ClaimState.ACTIVE.value  # 0.9 >= 0.8 (event PASS threshold)

    def test_low_confidence_claim_flagged(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "boundary",
            "entity_key": "user.boundary",
            "content": "User dislikes cats",
            "confidence": 0.75,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-002"):
            claim = ext._create_claim(data, ev)
        # boundary PASS=0.9, REVIEW=0.7; 0.75 is between REVIEW and PASS → FLAGGED
        assert claim.state == ClaimState.FLAGGED.value

    def test_below_min_confidence_rejected(self) -> None:
        ext = _make_extractor(min_confidence=0.6)
        ev = _make_evidence()
        data = {
            "claim_type": "boundary",
            "entity_key": "user.boundary",
            "content": "User dislikes cats",
            "confidence": 0.5,
        }
        with pytest.raises(ValueError, match="below min_confidence"):
            ext._create_claim(data, ev)

    def test_default_claim_type_is_event(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {"entity_key": "user.test", "content": "test", "confidence": 0.9}
        with patch.object(ext, "_generate_claim_id", return_value="claim-003"):
            claim = ext._create_claim(data, ev)
        assert claim.claim_type == "event"

    def test_invalid_claim_type_defaults_to_event(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "invalid_type",
            "entity_key": "user.test",
            "content": "test",
            "confidence": 0.9,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-004"):
            claim = ext._create_claim(data, ev)
        assert claim.claim_type == "event"

    def test_missing_entity_key_raises(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {"claim_type": "event", "content": "test", "confidence": 0.9}
        with pytest.raises(ValueError, match="entity_key is required"):
            ext._create_claim(data, ev)

    def test_missing_content_raises(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {"claim_type": "event", "entity_key": "user.test", "confidence": 0.9}
        with pytest.raises(ValueError, match="content is required"):
            ext._create_claim(data, ev)

    def test_span_from_evidence_span_dict(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "event",
            "entity_key": "user.test",
            "content": "test",
            "confidence": 0.9,
            "evidence_span": {"start": 10, "end": 20},
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-005"):
            claim = ext._create_claim(data, ev)
        assert claim.metadata_json["span_start"] == 10
        assert claim.metadata_json["span_end"] == 20

    def test_span_from_data_level_keys(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "event",
            "entity_key": "user.test",
            "content": "test",
            "confidence": 0.9,
            "span_start": 5,
            "span_end": 15,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-006"):
            claim = ext._create_claim(data, ev)
        assert claim.metadata_json["span_start"] == 5
        assert claim.metadata_json["span_end"] == 15

    def test_entity_key_normalization_recorded(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "event",
            "entity_key": "person.alice",
            "content": "test",
            "confidence": 0.9,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-007"):
            claim = ext._create_claim(data, ev)
        assert claim.entity_key == "person:alice"
        assert claim.metadata_json["entity_key_normalized_from"] == "person.alice"

    def test_person_canonicalization_recorded(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence(metadata={"people": ["person:alice"]})
        data = {
            "claim_type": "relation",
            "entity_key": "person:al",
            "content": "Alice is a friend",
            "confidence": 0.8,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-008"):
            claim = ext._create_claim(data, ev)
        assert claim.entity_key == "person:alice"
        assert claim.metadata_json["entity_key_normalized_from"] == "person:al"

    def test_extraction_tier_in_metadata(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence()
        data = {
            "claim_type": "opinion",
            "entity_key": "user.test",
            "content": "test",
            "confidence": 0.7,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-009"):
            claim = ext._create_claim(data, ev)
        # opinion PASS=0.6; 0.7 >= 0.6 → PASS
        assert claim.metadata_json["extraction_tier"] == "PASS"

    def test_source_type_in_metadata(self) -> None:
        ext = _make_extractor()
        ev = _make_evidence(type="wechat_message")
        data = {
            "claim_type": "event",
            "entity_key": "user.test",
            "content": "test",
            "confidence": 0.9,
        }
        with patch.object(ext, "_generate_claim_id", return_value="claim-010"):
            claim = ext._create_claim(data, ev)
        assert claim.metadata_json["source_type"] == "wechat_message"


# ===========================================================================
# MemoryExtractor.__init__
# ===========================================================================


class TestExtractorInit:
    def test_invalid_profile_raises(self) -> None:
        gateway = MagicMock()
        with pytest.raises(ValueError, match="Unsupported prompt_profile"):
            MemoryExtractor(gateway=gateway, prompt_profile="invalid")  # type: ignore[arg-type]

    def test_default_values(self) -> None:
        ext = _make_extractor()
        assert ext._default_confidence == 0.7
        assert ext._min_confidence == 0.6
        assert ext._prompt_profile == "current"


# ===========================================================================
# MemoryExtractor.extract (async, mock gateway)
# ===========================================================================


class TestExtractAsync:
    @pytest.mark.asyncio
    async def test_extract_success(self) -> None:
        gateway = MagicMock()
        response = MagicMock()
        response.content = json.dumps(
            [
                {
                    "claim_type": "event",
                    "entity_key": "user.test",
                    "content": "ok",
                    "confidence": 0.9,
                },
            ]
        )
        gateway.generate = AsyncMock(return_value=response)
        ext = MemoryExtractor(gateway=gateway)
        ev = _make_evidence()
        with patch.object(ext, "_generate_claim_id", return_value="claim-async"):
            result = await ext.extract(ev)
        assert isinstance(result, ExtractionResult)
        assert len(result.claims) == 1
        assert len(result.parse_errors) == 0

    @pytest.mark.asyncio
    async def test_extract_llm_failure_returns_empty(self) -> None:
        gateway = MagicMock()
        gateway.generate = AsyncMock(side_effect=RuntimeError("LLM down"))
        ext = MemoryExtractor(gateway=gateway)
        ev = _make_evidence()
        result = await ext.extract(ev)
        assert result.claims == []
        assert any("LLM call failed" in e for e in result.parse_errors)

    @pytest.mark.asyncio
    async def test_extract_many(self) -> None:
        gateway = MagicMock()
        response = MagicMock()
        response.content = json.dumps(
            [
                {
                    "claim_type": "event",
                    "entity_key": "user.test",
                    "content": "ok",
                    "confidence": 0.9,
                },
            ]
        )
        gateway.generate = AsyncMock(return_value=response)
        ext = MemoryExtractor(gateway=gateway)
        ev1 = _make_evidence(content="first")
        ev2 = _make_evidence(content="second")
        with patch.object(ext, "_generate_claim_id", return_value="claim-multi"):
            results = await ext.extract_many([ev1, ev2])
        assert len(results) == 2
