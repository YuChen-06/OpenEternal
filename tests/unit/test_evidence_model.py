"""Tests for openeternal.core.evidence.model"""

from __future__ import annotations

import pytest

from openeternal.core.evidence.model import Evidence


def test_evidence_creation() -> None:
    """Evidence can be created with all required fields."""
    ev = Evidence(
        id="ev-001",
        content="some content",
        source="test",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json={"key": "value"},
    )
    assert ev.id == "ev-001"
    assert ev.content == "some content"
    assert ev.source == "test"
    assert ev.type == "text"
    assert ev.metadata_json == {"key": "value"}


def test_evidence_defaults() -> None:
    """Optional fields have correct defaults."""
    ev = Evidence(
        id="ev-002",
        content="c",
        source="s",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json={},
    )
    assert ev.is_deleted is False
    assert ev.deleted_at is None


def test_evidence_frozen() -> None:
    """Evidence is a frozen dataclass -- mutation is forbidden."""
    ev = Evidence(
        id="ev-003",
        content="c",
        source="s",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json={},
    )
    with pytest.raises(AttributeError):
        ev.content = "changed"  # type: ignore[misc]


def test_evidence_with_all_fields() -> None:
    """Evidence created with all optional fields explicitly set."""
    ev = Evidence(
        id="ev-004",
        content="deleted content",
        source="src",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at="2024-01-02T00:00:00Z",
        type="note",
        metadata_json={"tags": ["a"]},
        is_deleted=True,
        deleted_at="2024-01-03T00:00:00Z",
    )
    assert ev.is_deleted is True
    assert ev.deleted_at == "2024-01-03T00:00:00Z"
    assert ev.ingested_at == "2024-01-02T00:00:00Z"


def test_evidence_equality_by_value() -> None:
    """Two Evidence instances with same field values are equal."""
    kwargs = {
        "id": "ev-005",
        "content": "same",
        "source": "src",
        "captured_at": "2024-01-01T00:00:00Z",
        "ingested_at": None,
        "type": "text",
        "metadata_json": {},
    }
    ev1 = Evidence(**kwargs)
    ev2 = Evidence(**kwargs)
    assert ev1 == ev2


def test_evidence_not_hashable_due_to_dict() -> None:
    """Evidence is not hashable because metadata_json is a mutable dict."""
    ev = Evidence(
        id="ev-005h",
        content="c",
        source="src",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json={},
    )
    with pytest.raises(TypeError, match="unhashable"):
        hash(ev)


def test_evidence_inequality_by_id() -> None:
    """Evidence with different ids are not equal."""
    base = {
        "content": "same",
        "source": "src",
        "captured_at": "2024-01-01T00:00:00Z",
        "ingested_at": None,
        "type": "text",
        "metadata_json": {},
    }
    ev1 = Evidence(id="ev-006a", **base)
    ev2 = Evidence(id="ev-006b", **base)
    assert ev1 != ev2


def test_evidence_empty_content() -> None:
    """Evidence allows empty content string."""
    ev = Evidence(
        id="ev-007",
        content="",
        source="src",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json={},
    )
    assert ev.content == ""


def test_evidence_nested_metadata() -> None:
    """Evidence metadata_json supports nested structures."""
    meta = {"tags": ["a", "b"], "extra": {"nested": True, "count": 42}}
    ev = Evidence(
        id="ev-008",
        content="c",
        source="src",
        captured_at="2024-01-01T00:00:00Z",
        ingested_at=None,
        type="text",
        metadata_json=meta,
    )
    assert ev.metadata_json["extra"]["nested"] is True
    assert ev.metadata_json["tags"] == ["a", "b"]


def test_evidence_type_variants() -> None:
    """Evidence type field accepts various source types."""
    for ev_type in ("text", "photo", "audio", "wechat", "obsidian"):
        ev = Evidence(
            id=f"ev-{ev_type}",
            content="c",
            source="src",
            captured_at="2024-01-01T00:00:00Z",
            ingested_at=None,
            type=ev_type,
            metadata_json={},
        )
        assert ev.type == ev_type
