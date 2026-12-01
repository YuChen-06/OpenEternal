"""Unit tests for tag CLI command."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.models import EvidenceORM


def _make_evidence(*, id: str, source: str, metadata_json: str) -> MagicMock:
    """Create a mock evidence with proper metadata_dict() behavior."""
    ev = MagicMock(spec=EvidenceORM)
    ev.id = id
    ev.source = source
    ev.metadata_json = metadata_json
    # metadata_dict() should parse the JSON
    try:
        ev.metadata_dict.return_value = json.loads(metadata_json)
    except json.JSONDecodeError:
        ev.metadata_dict.return_value = {"_parse_error": True, "raw": metadata_json}
    return ev


class TestTagEvidence:
    """Tests for tag evidence command logic."""

    def test_update_people_add_success(self, tmp_path: Path) -> None:
        """Test adding person_key to evidence."""
        evidence = _make_evidence(
            id="test-uuid-001",
            source="test://source",
            metadata_json='{"people": ["person:father"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                mock_session.execute.return_value.rowcount = 1
                result = store.update_people(
                    evidence_id="test-uuid-001",
                    person_key="person:mother",
                    remove=False,
                )

        assert result is not None
        assert result.changed is True
        assert result.people == ["person:father", "person:mother"]

    def test_update_people_remove_success(self, tmp_path: Path) -> None:
        """Test removing person_key from evidence."""
        evidence = _make_evidence(
            id="test-uuid-002",
            source="test://source2",
            metadata_json='{"people": ["person:father", "person:mother"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                mock_session.execute.return_value.rowcount = 1
                result = store.update_people(
                    evidence_id="test-uuid-002",
                    person_key="person:mother",
                    remove=True,
                )

        assert result is not None
        assert result.changed is True
        assert result.people == ["person:father"]

    def test_update_people_not_found(self, tmp_path: Path) -> None:
        """Test update_people returns False when evidence not found."""
        session = MagicMock()
        store = EvidenceStore(session)

        with patch.object(store, "get_by_id", return_value=None):
            result = store.update_people(
                evidence_id="nonexistent-uuid",
                person_key="person:mother",
                remove=False,
            )

        assert result is None

    def test_update_people_parse_error(self, tmp_path: Path) -> None:
        """Test update_people raises ValueError on parse error."""
        evidence = _make_evidence(
            id="test-uuid-003",
            source="test://source3",
            metadata_json="invalid json",
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            pytest.raises(ValueError, match="parse error"),
        ):
                store.update_people(
                    evidence_id="test-uuid-003",
                    person_key="person:mother",
                    remove=False,
                )

    def test_update_people_invalid_people_field(self, tmp_path: Path) -> None:
        """Test update_people raises ValueError when people is not list[str]."""
        evidence = _make_evidence(
            id="test-uuid-004",
            source="test://source4",
            metadata_json='{"people": {"not": "a list"}}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            pytest.raises(ValueError, match="must be list\\[str\\]"),
        ):
                store.update_people(
                    evidence_id="test-uuid-004",
                    person_key="person:mother",
                    remove=False,
                )

    def test_update_people_no_change_needed(self, tmp_path: Path) -> None:
        """Test update_people returns True when person_key already present."""
        evidence = _make_evidence(
            id="test-uuid-005",
            source="test://source5",
            metadata_json='{"people": ["person:mother"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with patch.object(store, "get_by_id", return_value=evidence):
            result = store.update_people(
                evidence_id="test-uuid-005",
                person_key="person:mother",
                remove=False,
            )

        assert result is not None
        assert result.changed is False
        assert result.people == ["person:mother"]

    def test_update_people_concurrent_modification_retry(self, tmp_path: Path) -> None:
        """Test update_people retries on concurrent modification."""
        evidence = _make_evidence(
            id="test-uuid-006",
            source="test://source6",
            metadata_json='{"people": []}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        # First attempt fails (rowcount=0), second succeeds
        mock_result = MagicMock()
        mock_result.rowcount = 0

        mock_result_success = MagicMock()
        mock_result_success.rowcount = 1

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                # First call returns 0 (concurrent mod), second returns 1
                mock_session.execute.side_effect = [mock_result, mock_result_success]

                result = store.update_people(
                    evidence_id="test-uuid-006",
                    person_key="person:mother",
                    remove=False,
                    retry=3,
                )

        assert result is not None
        assert result.changed is True
        assert result.people == ["person:mother"]
        # Production code uses savepoint rollback (begin_nested), not session rollback
        assert mock_session.begin_nested().rollback.call_count == 1

    def test_update_people_concurrent_modification_exhausted(self, tmp_path: Path) -> None:
        """Test update_people raises RuntimeError after retries exhausted."""
        evidence = _make_evidence(
            id="test-uuid-007",
            source="test://source7",
            metadata_json='{"people": []}',
        )

        # Ensure metadata_dict returns a fresh dict each call.
        # EvidenceStore.update_people mutates the parsed dict in-place before update,
        # so reusing the same dict would cause the retry loop to mistakenly treat the
        # second attempt as "no change needed".
        evidence.metadata_dict.side_effect = lambda: json.loads(evidence.metadata_json)

        session = MagicMock()
        store = EvidenceStore(session)

        # Mock result with rowcount=0 for each execute call
        mock_result = MagicMock()
        mock_result.rowcount = 0

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                mock_session.execute.return_value = mock_result
                mock_session.rollback = MagicMock()

                with pytest.raises(RuntimeError, match="Concurrent modification"):
                    store.update_people(
                        evidence_id="test-uuid-007",
                        person_key="person:mother",
                        remove=False,
                        retry=2,
                    )

    def test_update_people_remove_nonexistent_is_noop(self, tmp_path: Path) -> None:
        """Test removing a person not in the list is a no-op."""
        evidence = _make_evidence(
            id="test-uuid-008",
            source="test://source8",
            metadata_json='{"people": ["person:father"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with patch.object(store, "get_by_id", return_value=evidence):
            result = store.update_people(
                evidence_id="test-uuid-008",
                person_key="person:mother",
                remove=True,
            )

        assert result is not None
        assert result.changed is False
        assert result.people == ["person:father"]

    def test_update_people_no_people_key_creates_list(self, tmp_path: Path) -> None:
        """Test adding person when metadata has no 'people' key."""
        evidence = _make_evidence(
            id="test-uuid-009",
            source="test://source9",
            metadata_json='{"platform": "wechat"}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                mock_session.execute.return_value.rowcount = 1
                result = store.update_people(
                    evidence_id="test-uuid-009",
                    person_key="person:mother",
                    remove=False,
                )

        assert result is not None
        assert result.changed is True
        assert result.people == ["person:mother"]

    def test_update_people_remove_last_person(self, tmp_path: Path) -> None:
        """Test removing the last person yields empty list."""
        evidence = _make_evidence(
            id="test-uuid-010",
            source="test://source10",
            metadata_json='{"people": ["person:mother"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with (
            patch.object(store, "get_by_id", return_value=evidence),
            patch.object(store, "_session") as mock_session,
        ):
                mock_session.execute.return_value.rowcount = 1
                result = store.update_people(
                    evidence_id="test-uuid-010",
                    person_key="person:mother",
                    remove=True,
                )

        assert result is not None
        assert result.changed is True
        assert result.people == []

    def test_update_people_add_duplicate_is_idempotent(self, tmp_path: Path) -> None:
        """Test adding a person already in the list is a no-op."""
        evidence = _make_evidence(
            id="test-uuid-011",
            source="test://source11",
            metadata_json='{"people": ["person:mother", "person:father"]}',
        )

        session = MagicMock()
        store = EvidenceStore(session)

        with patch.object(store, "get_by_id", return_value=evidence):
            result = store.update_people(
                evidence_id="test-uuid-011",
                person_key="person:mother",
                remove=False,
            )

        assert result is not None
        assert result.changed is False
        assert result.people == ["person:father", "person:mother"]
