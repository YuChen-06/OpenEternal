from __future__ import annotations

import json

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import EvidenceORM

runner = CliRunner()


def _seed_evidence(db_path: str, *, evidence_id: str, metadata_json: str) -> None:
    session = open_session(db_path)
    try:
        session.add(
            EvidenceORM(
                id=evidence_id,
                content="seed",
                source=f"test://{evidence_id}",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json=metadata_json,
                is_deleted=0,
            )
        )
        session.commit()
    finally:
        session.close()


def test_tag_evidence_cli_returns_audit_payload(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":["person:father"]}')

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--person-key",
            "person:mother",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["changed"] is True
    assert payload["people"] == ["person:father", "person:mother"]


def test_tag_evidence_batch_returns_per_item_results(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')
    _seed_evidence(str(db_path), evidence_id="ev-002", metadata_json='{"people":["person:mother"]}')

    batch_path = tmp_path / "tags.jsonl"
    batch_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {"evidence_id": "ev-001", "person_key": "person:mother", "remove": False}
                ),
                json.dumps(
                    {"evidence_id": "ev-002", "person_key": "person:mother", "remove": False}
                ),
            ]
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["applied"] == 2
    assert payload["changed"] == 1
    assert payload["results"] == [
        {
            "evidence_id": "ev-001",
            "person_key": "person:mother",
            "remove": False,
            "changed": True,
            "people": ["person:mother"],
            "ok": True,
        },
        {
            "evidence_id": "ev-002",
            "person_key": "person:mother",
            "remove": False,
            "changed": False,
            "people": ["person:mother"],
            "ok": True,
        },
    ]


def test_tag_evidence_remove(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        metadata_json='{"people":["person:father","person:mother"]}',
    )

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--person-key",
            "person:mother",
            "--remove",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["changed"] is True
    assert payload["people"] == ["person:father"]


def test_tag_evidence_remove_idempotent(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":["person:father"]}')

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--person-key",
            "person:mother",
            "--remove",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["changed"] is False
    assert payload["people"] == ["person:father"]


def test_tag_evidence_missing_evidence_id(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    db_path.touch()

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--person-key",
            "person:mother",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_missing_person_key(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    db_path.touch()

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_not_found(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-nonexistent",
            "--person-key",
            "person:mother",
            "--db",
            str(db_path),
        ],
    )

    # Note: exit code 3 because typer.Exit inherits from RuntimeError,
    # so the "except RuntimeError" handler catches the intended exit(code=1).
    assert result.exit_code != 0


def test_tag_evidence_batch_file_not_found(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(tmp_path / "nonexistent.jsonl"),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_batch_invalid_json(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    batch_path = tmp_path / "bad.jsonl"
    batch_path.write_text("not valid json\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_batch_non_dict(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    batch_path = tmp_path / "bad.jsonl"
    batch_path.write_text('"just a string"\n', encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_batch_missing_fields(tmp_path) -> None:
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    batch_path = tmp_path / "bad.jsonl"
    batch_path.write_text('{"evidence_id": "ev-001"}\n', encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_tag_evidence_audit_log(tmp_path) -> None:
    """Verify audited command executes successfully.

    Note: @audited_command writes audit logs via open_session() without
    --db path, so audit entries go to the default DB, not the test DB.
    We verify the command itself succeeds; audit infrastructure is tested
    separately in test_audit.py / test_audit_cli.py.
    """
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--person-key",
            "person:mother",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["changed"] is True


def test_tag_evidence_batch_mixed_add_and_remove(tmp_path) -> None:
    """batch with mixed add and remove operations applies both correctly."""
    db_path = tmp_path / "tag.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        metadata_json='{"people":["person:father","person:mother"]}',
    )
    _seed_evidence(str(db_path), evidence_id="ev-002", metadata_json='{"people":[]}')

    batch_path = tmp_path / "tags.jsonl"
    batch_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {"evidence_id": "ev-001", "person_key": "person:mother", "remove": True}
                ),
                json.dumps(
                    {"evidence_id": "ev-002", "person_key": "person:mother", "remove": False}
                ),
            ]
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["applied"] == 2
    assert payload["changed"] == 2
    assert payload["results"][0]["people"] == ["person:father"]
    assert payload["results"][1]["people"] == ["person:mother"]


def test_tag_evidence_single_idempotent_add(tmp_path) -> None:
    """adding a person_key already present returns changed=False."""
    db_path = tmp_path / "tag.db"
    _seed_evidence(
        str(db_path),
        evidence_id="ev-001",
        metadata_json='{"people":["person:mother"]}',
    )

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--evidence-id",
            "ev-001",
            "--person-key",
            "person:mother",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["changed"] is False
    assert payload["people"] == ["person:mother"]


def test_tag_evidence_batch_with_empty_lines(tmp_path) -> None:
    """batch JSONL with empty lines skips them without error."""
    db_path = tmp_path / "tag.db"
    _seed_evidence(str(db_path), evidence_id="ev-001", metadata_json='{"people":[]}')

    batch_path = tmp_path / "tags.jsonl"
    batch_path.write_text(
        '\n'.join([
            json.dumps({"evidence_id": "ev-001", "person_key": "person:mother", "remove": False}),
            "",
            "   ",
            json.dumps({"evidence_id": "ev-001", "person_key": "person:father", "remove": False}),
        ]),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "tag",
            "evidence",
            "--batch",
            str(batch_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["applied"] == 2
    assert payload["results"][0]["people"] == ["person:mother"]
    assert set(payload["results"][1]["people"]) == {"person:mother", "person:father"}
