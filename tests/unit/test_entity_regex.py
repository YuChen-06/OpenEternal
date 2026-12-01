"""Tests for entity_regex pre-extraction module."""

from __future__ import annotations

from openeternal.core.evidence.entity_regex import (
    DetectedEntities,
    _extract_people_from_at_mentions,
    _extract_people_from_kinship,
    _extract_people_from_metadata,
    _extract_people_from_wikilinks,
    _extract_topics_from_wikilinks,
    _normalize_person_key,
    detect_entities,
    enrich_metadata,
)


class TestNormalizePersonKey:
    def test_person_colon_prefix(self) -> None:
        assert _normalize_person_key("person:alice") == "person:alice"

    def test_person_slash_prefix(self) -> None:
        assert _normalize_person_key("person/alice") == "person:alice"

    def test_people_slash_prefix(self) -> None:
        assert _normalize_person_key("people/alice") == "person:alice"

    def test_people_colon_prefix(self) -> None:
        assert _normalize_person_key("people:alice") == "person:alice"

    def test_no_prefix_returns_none(self) -> None:
        assert _normalize_person_key("alice") is None

    def test_empty_returns_none(self) -> None:
        assert _normalize_person_key("") is None
        assert _normalize_person_key("  ") is None

    def test_strips_whitespace(self) -> None:
        assert _normalize_person_key("  person:alice  ") == "person:alice"

    def test_empty_slug_returns_none(self) -> None:
        assert _normalize_person_key("person:") is None
        assert _normalize_person_key("person/") is None


class TestExtractPeopleFromWikilinks:
    def test_person_colon_wikilink(self) -> None:
        content = "See [[person:alice]] for details."
        assert _extract_people_from_wikilinks(content) == ["person:alice"]

    def test_people_slash_wikilink(self) -> None:
        content = "Met with [[people/alice]] and [[people/bob]]."
        result = _extract_people_from_wikilinks(content)
        assert result == ["person:alice", "person:bob"]

    def test_person_slash_wikilink(self) -> None:
        content = "[[person/carol]] is great."
        assert _extract_people_from_wikilinks(content) == ["person:carol"]

    def test_bare_wikilink_ignored(self) -> None:
        content = "See [[Note Title]] for more."
        assert _extract_people_from_wikilinks(content) == []

    def test_wikilink_with_alias(self) -> None:
        content = "[[person:alice|Alice]] said hello."
        assert _extract_people_from_wikilinks(content) == ["person:alice"]

    def test_no_wikilinks(self) -> None:
        assert _extract_people_from_wikilinks("plain text") == []

    def test_mixed_wikilinks(self) -> None:
        content = "[[person:alice]] and [[Some Note]] and [[people/bob]]"
        result = _extract_people_from_wikilinks(content)
        assert result == ["person:alice", "person:bob"]


class TestExtractPeopleFromAtMentions:
    def test_at_person_colon(self) -> None:
        content = "Hey @person:alice what do you think?"
        assert _extract_people_from_at_mentions(content) == ["person:alice"]

    def test_at_person_slash(self) -> None:
        content = "@person/bob is here."
        assert _extract_people_from_at_mentions(content) == ["person:bob"]

    def test_multiple_mentions(self) -> None:
        content = "@person:alice and @person:bob"
        result = _extract_people_from_at_mentions(content)
        assert result == ["person:alice", "person:bob"]

    def test_no_at_mentions(self) -> None:
        assert _extract_people_from_at_mentions("no mentions here") == []

    def test_at_without_person_prefix_ignored(self) -> None:
        assert _extract_people_from_at_mentions("@someone") == []


class TestExtractPeopleFromKinship:
    def test_mama(self) -> None:
        content = "妈妈说今天不来了"
        result = _extract_people_from_kinship(content)
        assert "person:妈妈" in result

    def test_baba(self) -> None:
        content = "爸爸出差了"
        result = _extract_people_from_kinship(content)
        assert "person:爸爸" in result

    def test_laoshi(self) -> None:
        content = "张老师讲课很好"
        result = _extract_people_from_kinship(content)
        assert "person:张老师" in result

    def test_xiansheng(self) -> None:
        content = "李先生是我们的邻居"
        result = _extract_people_from_kinship(content)
        assert "person:李先生" in result

    def test_no_kinship(self) -> None:
        assert _extract_people_from_kinship("今天天气很好") == []


class TestExtractPeopleFromMetadata:
    def test_direct_people_field(self) -> None:
        metadata = {"people": ["person:alice", "person:bob"]}
        result = _extract_people_from_metadata(metadata)
        assert result == ["person:alice", "person:bob"]

    def test_frontmatter_people(self) -> None:
        metadata = {"frontmatter": {"people": ["person:carol"]}}
        result = _extract_people_from_metadata(metadata)
        assert result == ["person:carol"]

    def test_frontmatter_person_string(self) -> None:
        metadata = {"frontmatter": {"person": "person:dave"}}
        result = _extract_people_from_metadata(metadata)
        assert result == ["person:dave"]

    def test_frontmatter_person_slash_prefix(self) -> None:
        metadata = {"frontmatter": {"people": ["people/alice"]}}
        result = _extract_people_from_metadata(metadata)
        assert result == ["person:alice"]

    def test_frontmatter_tags(self) -> None:
        metadata = {"frontmatter": {"tags": ["person:alice", "topic:cooking", "general"]}}
        result = _extract_people_from_metadata(metadata)
        assert result == ["person:alice"]

    def test_empty_metadata(self) -> None:
        assert _extract_people_from_metadata({}) == []

    def test_non_list_people_ignored(self) -> None:
        metadata = {"people": "not_a_list"}
        assert _extract_people_from_metadata(metadata) == []


class TestExtractTopicsFromWikilinks:
    def test_bare_wikilink_is_topic(self) -> None:
        content = "Related to [[Machine Learning]] and [[Python]]."
        result = _extract_topics_from_wikilinks(content)
        assert "Machine Learning" in result
        assert "Python" in result

    def test_person_wikilink_not_topic(self) -> None:
        content = "[[person:alice]] and [[Machine Learning]]"
        result = _extract_topics_from_wikilinks(content)
        assert result == ["Machine Learning"]

    def test_path_wikilink_ignored(self) -> None:
        content = "[[Folder/Note Title]] is not a topic."
        assert _extract_topics_from_wikilinks(content) == []

    def test_no_wikilinks(self) -> None:
        assert _extract_topics_from_wikilinks("plain text") == []


class TestDetectEntities:
    def test_combined_detection(self) -> None:
        content = "妈妈说[[person:alice]]很好，@person:bob也来了。[[Machine Learning]]是重点。"
        metadata = {"people": ["person:carol"]}
        result = detect_entities(content, metadata)
        assert isinstance(result, DetectedEntities)
        # People from kinship, wikilinks, at-mentions, and metadata
        assert "person:妈妈" in result.people
        assert "person:alice" in result.people
        assert "person:bob" in result.people
        assert "person:carol" in result.people
        # Topics
        assert "Machine Learning" in result.topics

    def test_deduplication(self) -> None:
        content = "[[person:alice]] and @person:alice"
        result = detect_entities(content)
        assert result.people == ("person:alice",)

    def test_sorted_output(self) -> None:
        content = "[[person:carol]] [[person:alice]] [[person:bob]]"
        result = detect_entities(content)
        assert result.people == ("person:alice", "person:bob", "person:carol")

    def test_empty_content(self) -> None:
        result = detect_entities("")
        assert result.people == ()
        assert result.topics == ()
        assert result.raw_mentions == ()

    def test_no_metadata(self) -> None:
        result = detect_entities("plain text no entities")
        assert result.people == ()

    def test_raw_mentions_populated(self) -> None:
        content = "[[person:alice]] @person:bob 妈妈说"
        result = detect_entities(content)
        assert len(result.raw_mentions) > 0


class TestEnrichMetadata:
    def test_adds_people_to_empty_metadata(self) -> None:
        detected = DetectedEntities(people=("person:alice",))
        result = enrich_metadata({}, detected)
        assert result["people"] == ["person:alice"]

    def test_merges_with_existing_people(self) -> None:
        metadata = {"people": ["person:alice"]}
        detected = DetectedEntities(people=("person:bob",))
        result = enrich_metadata(metadata, detected)
        assert "person:alice" in result["people"]
        assert "person:bob" in result["people"]

    def test_no_duplicate_when_already_present(self) -> None:
        metadata = {"people": ["person:alice"]}
        detected = DetectedEntities(people=("person:alice",))
        result = enrich_metadata(metadata, detected)
        assert result["people"] == ["person:alice"]

    def test_adds_topics(self) -> None:
        detected = DetectedEntities(topics=("Python",))
        result = enrich_metadata({}, detected)
        assert result["detected_topics"] == ["Python"]

    def test_no_mutation(self) -> None:
        metadata = {"people": ["person:alice"]}
        detected = DetectedEntities(people=("person:bob",))
        result = enrich_metadata(metadata, detected)
        assert metadata["people"] == ["person:alice"]  # original unchanged
        assert "person:bob" in result["people"]

    def test_no_enrichment_when_no_entities(self) -> None:
        metadata = {"source": "test"}
        detected = DetectedEntities()
        result = enrich_metadata(metadata, detected)
        assert result == metadata

    def test_preserves_existing_metadata_fields(self) -> None:
        metadata = {"source": "test", "chat_name": "group1"}
        detected = DetectedEntities(people=("person:alice",))
        result = enrich_metadata(metadata, detected)
        assert result["source"] == "test"
        assert result["chat_name"] == "group1"
        assert "person:alice" in result["people"]
