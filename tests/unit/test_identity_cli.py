from __future__ import annotations

import json

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import (
    EvidenceORM,
    PersonORM,
    PlatformIdentityORM,
)

runner = CliRunner()


def test_identity_set_self_creates_platform_identity(tmp_path) -> None:
    db_path = tmp_path / "identity.db"

    result = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    session = open_session(str(db_path))
    try:
        self_ids = IdentityStore(session).get_self_platform_user_ids("wechat")
        assert self_ids == {"wxid_me"}
    finally:
        session.close()


def test_identity_import_aliases_imports_into_db(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text(
        json.dumps({"person:mother": ["mother", "妈妈"]}, ensure_ascii=False),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "import-aliases",
            "--path",
            str(alias_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    session = open_session(str(db_path))
    try:
        alias_map = IdentityStore(session).list_alias_map()
        assert alias_map == {"person:mother": ["mother", "妈妈"]}
    finally:
        session.close()


def _seed_wechat_evidence(
    db_path: str,
    *,
    evidence_id: str,
    platform_user_id: str,
    account_name: str,
    is_self: bool,
    people: list[str] | None = None,
) -> None:
    metadata = {
        "platform": "wechat",
        "sender": {
            "platform": "wechat",
            "platform_user_id": platform_user_id,
            "account_name": account_name,
            "is_self": is_self,
        },
        "people": people or [],
    }
    session = open_session(db_path)
    try:
        session.add(
            EvidenceORM(
                id=evidence_id,
                content="seed",
                source=f"wechat:wechat:test:{evidence_id}",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="chat_text",
                metadata_json=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
                is_deleted=0,
            )
        )
        session.commit()
    finally:
        session.close()


def test_identity_resolve_wechat_senders_dry_run_keeps_db_unchanged(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_friend",
        account_name="Alice",
        is_self=False,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--dry-run",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "dry_run=1" in result.stdout
    assert "rows_seen=1" in result.stdout
    assert "people_bound=1" in result.stdout
    assert "persons_created=1" in result.stdout
    assert "identities_created=1" in result.stdout
    assert "aliases_created=1" in result.stdout

    session = open_session(str(db_path))
    try:
        assert session.query(PersonORM).count() == 0
        assert session.query(PlatformIdentityORM).count() == 0
        metadata = session.get(EvidenceORM, "ev-001").metadata_dict()
        assert metadata["people"] == []
    finally:
        session.close()


def test_identity_resolve_wechat_senders_materializes_non_self_and_binds_people(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_friend",
        account_name="Alice",
        is_self=False,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "dry_run=0" in result.stdout
    assert "people_bound=1" in result.stdout
    assert "persons_created=1" in result.stdout
    assert "identities_created=1" in result.stdout
    assert "aliases_created=1" in result.stdout

    session = open_session(str(db_path))
    try:
        alias_map = IdentityStore(session).list_alias_map()
        assert alias_map == {"person:wechat:wxid_friend": ["Alice"]}

        metadata = session.get(EvidenceORM, "ev-001").metadata_dict()
        assert metadata["people"] == ["person:wechat:wxid_friend"]

        platform_identity = session.query(PlatformIdentityORM).one()
        assert platform_identity.person_id == "person:wechat:wxid_friend"
        assert platform_identity.platform == "wechat"
        assert platform_identity.platform_user_id == "wxid_friend"
        assert platform_identity.is_self is False
    finally:
        session.close()


def test_identity_resolve_wechat_senders_skips_alias_collision_but_keeps_identity_binding(
    tmp_path,
) -> None:
    db_path = tmp_path / "identity.db"
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text(
        json.dumps({"person:mother": ["Alice"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    import_result = runner.invoke(
        app,
        [
            "identity",
            "import-aliases",
            "--path",
            str(alias_path),
            "--db",
            str(db_path),
        ],
    )
    assert import_result.exit_code == 0

    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_friend",
        account_name="Alice",
        is_self=False,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "aliases_created=0" in result.stdout
    assert "aliases_skipped_collision=1" in result.stdout
    assert "people_bound=1" in result.stdout

    session = open_session(str(db_path))
    try:
        alias_map = IdentityStore(session).list_alias_map()
        assert alias_map["person:mother"] == ["Alice"]
        # person:wechat:wxid_friend is created as a person but has no aliases (collision skipped)
        assert "person:wechat:wxid_friend" in alias_map

        metadata = session.get(EvidenceORM, "ev-001").metadata_dict()
        assert metadata["people"] == ["person:wechat:wxid_friend"]
    finally:
        session.close()


def test_resolve_wechat_sender_path_a_dry_run_with_missing_person(tmp_path) -> None:
    """Path A: existing identity but person missing. dry_run must not crash or write."""
    import sqlite3 as _sqlite3

    db_path = tmp_path / "identity.db"
    # First open_session creates schema
    init_session = open_session(str(db_path))
    init_session.close()

    # Seed orphaned identity via raw sqlite3 (bypass FK to simulate deleted person)
    raw = _sqlite3.connect(str(db_path))
    raw.execute("PRAGMA foreign_keys = OFF")
    raw.execute(
        "INSERT INTO platform_identity (id, person_id, platform, platform_user_id, is_self, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "platform_identity:test-001",
            "person:wechat:wxid_ghost",
            "wechat",
            "wxid_ghost",
            0,
            "2026-05-01T00:00:00Z",
        ),
    )
    raw.commit()
    raw.close()

    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)

        result = store.resolve_wechat_sender(
            platform="wechat",
            platform_user_id="wxid_ghost",
            account_name="Ghost",
            is_self=False,
            dry_run=True,
        )

        assert result.person_created is True
        assert result.identity_created is False
        # dry_run must not recreate the person
        assert session.query(PersonORM).count() == 0
        assert session.query(PlatformIdentityORM).count() == 1
    finally:
        session.close()


def test_identity_set_self_missing_platform(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    db_path.touch()

    result = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_identity_set_self_missing_platform_user_id(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    db_path.touch()

    result = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_identity_import_aliases_file_not_found(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    db_path.touch()

    result = runner.invoke(
        app,
        [
            "identity",
            "import-aliases",
            "--path",
            str(tmp_path / "nonexistent.json"),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_identity_import_aliases_invalid_json(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    alias_path = tmp_path / "bad.json"
    alias_path.write_text("not valid json", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "identity",
            "import-aliases",
            "--path",
            str(alias_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_identity_resolve_wechat_senders_no_data(tmp_path) -> None:
    db_path = tmp_path / "identity.db"

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "rows_seen=0" in result.stdout
    assert "people_bound=0" in result.stdout


def test_identity_set_self_idempotent(tmp_path) -> None:
    db_path = tmp_path / "identity.db"

    first = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )
    assert first.exit_code == 0

    second = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )
    assert second.exit_code == 0

    session = open_session(str(db_path))
    try:
        self_ids = IdentityStore(session).get_self_platform_user_ids("wechat")
        assert self_ids == {"wxid_me"}
        assert session.query(PlatformIdentityORM).count() == 1
    finally:
        session.close()


def test_identity_import_aliases_invalid_schema(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    alias_path = tmp_path / "bad-schema.json"
    alias_path.write_text(
        json.dumps({"person:mother": "not a list"}, ensure_ascii=False),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "import-aliases",
            "--path",
            str(alias_path),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0


def test_identity_resolve_wechat_senders_skips_self_sender(tmp_path) -> None:
    db_path = tmp_path / "identity.db"

    runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )

    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_me",
        account_name="Me",
        is_self=True,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "rows_seen=1" in result.stdout
    assert "persons_created=0" in result.stdout
    assert "identities_created=0" in result.stdout

    session = open_session(str(db_path))
    try:
        metadata = session.get(EvidenceORM, "ev-001").metadata_dict()
        assert "person:self" in metadata.get("people", [])
    finally:
        session.close()


def test_identity_resolve_wechat_senders_multiple_senders(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_alice",
        account_name="Alice",
        is_self=False,
    )
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-002",
        platform_user_id="wxid_bob",
        account_name="Bob",
        is_self=False,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "rows_seen=2" in result.stdout
    assert "people_bound=2" in result.stdout
    assert "persons_created=2" in result.stdout
    assert "identities_created=2" in result.stdout

    session = open_session(str(db_path))
    try:
        alias_map = IdentityStore(session).list_alias_map()
        assert "person:wechat:wxid_alice" in alias_map
        assert "person:wechat:wxid_bob" in alias_map
        assert alias_map["person:wechat:wxid_alice"] == ["Alice"]
        assert alias_map["person:wechat:wxid_bob"] == ["Bob"]
    finally:
        session.close()


def test_identity_resolve_wechat_senders_duplicate_evidence(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_alice",
        account_name="Alice",
        is_self=False,
    )
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-002",
        platform_user_id="wxid_alice",
        account_name="Alice",
        is_self=False,
    )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "rows_seen=2" in result.stdout
    assert "people_bound=2" in result.stdout
    assert "persons_created=1" in result.stdout
    assert "identities_created=1" in result.stdout

    session = open_session(str(db_path))
    try:
        assert session.query(PersonORM).count() == 1
        assert session.query(PlatformIdentityORM).count() == 1
    finally:
        session.close()


def test_identity_resolve_wechat_senders_idempotent(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_alice",
        account_name="Alice",
        is_self=False,
    )

    first = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )
    assert first.exit_code == 0

    second = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )
    assert second.exit_code == 0
    assert "persons_created=0" in second.stdout
    assert "identities_created=0" in second.stdout
    assert "aliases_created=0" in second.stdout

    session = open_session(str(db_path))
    try:
        assert session.query(PersonORM).count() == 1
        assert session.query(PlatformIdentityORM).count() == 1
    finally:
        session.close()


def test_set_self_with_custom_display_name(tmp_path) -> None:
    """set-self --display-name persists custom name to person record."""
    db_path = tmp_path / "identity.db"

    result = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--display-name",
            "Mom",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    session = open_session(str(db_path))
    try:
        person = session.query(PersonORM).one()
        assert person.display_name == "Mom"
        self_ids = IdentityStore(session).get_self_platform_user_ids("wechat")
        assert self_ids == {"wxid_me"}
    finally:
        session.close()


def test_resolve_wechat_senders_with_offset_and_limit(tmp_path) -> None:
    """resolve-wechat-senders --offset 1 --limit 1 processes only 1 of 3 rows."""
    db_path = tmp_path / "identity.db"
    for i, uid in enumerate(["wxid_a", "wxid_b", "wxid_c"]):
        _seed_wechat_evidence(
            str(db_path),
            evidence_id=f"ev-{i:03d}",
            platform_user_id=uid,
            account_name=f"User{i}",
            is_self=False,
        )

    result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--offset",
            "1",
            "--limit",
            "1",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "rows_seen=1" in result.stdout
    assert "persons_created=1" in result.stdout


def test_set_self_output_includes_person_id(tmp_path) -> None:
    """set-self output includes platform, platform_user_id, and person_id."""
    db_path = tmp_path / "identity.db"

    result = runner.invoke(
        app,
        [
            "identity",
            "set-self",
            "--platform",
            "wechat",
            "--platform-user-id",
            "wxid_me",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "platform=wechat" in result.stdout
    assert "platform_user_id=wxid_me" in result.stdout
    assert "person_id=" in result.stdout


def test_resolve_wechat_senders_skips_on_update_people_failure(tmp_path) -> None:
    """resolve-wechat-senders increments rows_skipped when update_people returns None."""
    from unittest.mock import patch

    db_path = tmp_path / "identity.db"
    _seed_wechat_evidence(
        str(db_path),
        evidence_id="ev-001",
        platform_user_id="wxid_alice",
        account_name="Alice",
        is_self=False,
    )

    with patch(
        "openeternal.infrastructure.db.evidence_store.EvidenceStore.update_people",
        return_value=None,
    ):
        result = runner.invoke(
            app,
            [
                "identity",
                "resolve-wechat-senders",
                "--db",
                str(db_path),
            ],
        )

    assert result.exit_code == 0
    assert "rows_skipped=1" in result.stdout
    assert "people_bound=0" in result.stdout
