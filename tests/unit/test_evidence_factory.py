from __future__ import annotations

from unittest.mock import patch

from openeternal.core.evidence.factory import generate_evidence_id, new_evidence
from openeternal.core.evidence.model import Evidence


class TestNewEvidence:
    """Tests for new_evidence factory function."""

    def test_creates_evidence_with_all_fields(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="User likes coffee",
                source="wechat",
                captured_at="2026-05-07T10:00:00Z",
                ingested_at="2026-05-07T10:01:00Z",
                type="text",
                metadata_json={"chat_id": "abc"},
            )
        assert ev.id == "test-uuid"
        assert ev.content == "User likes coffee"
        assert ev.source == "wechat"
        assert ev.captured_at == "2026-05-07T10:00:00Z"
        assert ev.ingested_at == "2026-05-07T10:01:00Z"
        assert ev.type == "text"
        assert ev.metadata_json == {"chat_id": "abc"}

    def test_is_deleted_defaults_false(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="text",
                source="chat",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at=None,
                type="text",
                metadata_json={},
            )
        assert ev.is_deleted is False
        assert ev.deleted_at is None

    def test_ingested_at_can_be_none(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="text",
                source="chat",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at=None,
                type="text",
                metadata_json={},
            )
        assert ev.ingested_at is None

    def test_returns_evidence_instance(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="text",
                source="chat",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at="2026-05-07T00:01:00Z",
                type="text",
                metadata_json={},
            )
        assert isinstance(ev, Evidence)

    def test_empty_metadata_json(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="text",
                source="chat",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at=None,
                type="text",
                metadata_json={},
            )
        assert ev.metadata_json == {}

    def test_metadata_json_with_nested_data(self) -> None:
        meta = {"tags": ["a", "b"], "extra": {"key": "value"}}
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content="text",
                source="obsidian",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at=None,
                type="markdown",
                metadata_json=meta,
            )
        assert ev.metadata_json["tags"] == ["a", "b"]
        assert ev.metadata_json["extra"]["key"] == "value"

    def test_content_preserved_exactly(self) -> None:
        content = "Multi\nline\ncontent with special chars: <>&\"'"
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="test-uuid"):
            ev = new_evidence(
                content=content,
                source="chat",
                captured_at="2026-05-07T00:00:00Z",
                ingested_at=None,
                type="text",
                metadata_json={},
            )
        assert ev.content == content


class TestGenerateEvidenceId:
    """Tests for generate_evidence_id."""

    def test_returns_string(self) -> None:
        with patch("openeternal.core.evidence.factory.uuid7_str", return_value="uuid-123"):
            result = generate_evidence_id()
        assert result == "uuid-123"

    @patch("openeternal.core.evidence.factory.uuid7_str", side_effect=["id-1", "id-2"])
    def test_each_call_returns_unique_id(self, mock_uuid: object) -> None:
        id1 = generate_evidence_id()
        id2 = generate_evidence_id()
        assert id1 != id2
