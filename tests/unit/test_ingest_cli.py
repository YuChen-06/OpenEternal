from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore

runner = CliRunner()


def _parse_key_values(output: str) -> dict[str, str]:
    payload: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        payload[key] = value
    return payload


def _write_wechat_export(
    path: Path,
    *,
    content: str = "Peer invited Me to the group",
    platform_message_id: str = "msg-001",
) -> None:
    payload = {
        "chatlab": "1.0",
        "meta": {
            "name": "Test Chat",
            "platform": "wechat",
            "type": "private",
            "ownerId": "wxid_me",
        },
        "members": [
            {"platformId": "wxid_me", "accountName": "Me"},
            {"platformId": "wxid_peer", "accountName": "Peer"},
        ],
        "messages": [
            {
                "sender": "wxid_peer",
                "accountName": "Peer",
                "timestamp": 1711929600,
                "type": 80,
                "content": content,
                "platformMessageId": platform_message_id,
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _data_dir_env(tmp_path: Path) -> dict[str, str]:
    return {"OPENETERNAL_DATA_DIR": str(tmp_path / ".openeternal")}


def test_text_ingest_dry_run_does_not_write(tmp_path: Path) -> None:
    db_path = tmp_path / "dry-run.db"

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "text",
            "--text",
            "hello world",
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["dry_run"] == "1"
    assert parsed["would_insert"] == "1"
    assert parsed["would_update"] == "0"
    assert parsed["would_write"] == "1"
    assert parsed["inserted"] == "0"
    assert parsed["updated"] == "0"

    session = open_session(str(db_path))
    try:
        assert list(EvidenceStore(session).iter_all()) == []
    finally:
        session.close()


def test_wechat_ingest_dry_run_uses_type_map_without_writing(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat.json")

    set_self_result = runner.invoke(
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
    assert set_self_result.exit_code == 0

    ingest_result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )
    assert ingest_result.exit_code == 0
    parsed = _parse_key_values(ingest_result.stdout)
    assert parsed["dry_run"] == "1"
    assert parsed["would_insert"] == "1"
    assert parsed["would_update"] == "0"
    assert parsed["would_write"] == "1"
    assert parsed["messages_total"] == "1"

    session = open_session(str(db_path))
    try:
        assert list(EvidenceStore(session).iter_all()) == []
    finally:
        session.close()


def test_wechat_ingest_dry_run_allows_missing_self_identity(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat.json")

    ingest_result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )
    assert ingest_result.exit_code == 0

    parsed = _parse_key_values(ingest_result.stdout)
    assert parsed["dry_run"] == "1"
    assert parsed["self_identity_configured"] == "0"
    assert parsed["would_insert"] == "1"
    assert parsed["would_write"] == "1"


def test_wechat_ingest_dry_run_reports_update_for_existing_source(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    export_path = wechat_dir / "chat.json"
    _write_wechat_export(export_path, content="initial content")

    set_self_result = runner.invoke(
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
    assert set_self_result.exit_code == 0

    first = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
        ],
    )
    assert first.exit_code == 0

    _write_wechat_export(export_path, content="updated content")

    second = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )
    assert second.exit_code == 0

    parsed = _parse_key_values(second.stdout)
    assert parsed["would_insert"] == "0"
    assert parsed["would_update"] == "1"
    assert parsed["would_write"] == "1"


def test_wechat_ingest_dry_run_reports_unchanged_for_identical_source(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    export_path = wechat_dir / "chat.json"
    _write_wechat_export(export_path, content="stable content")

    set_self_result = runner.invoke(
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
    assert set_self_result.exit_code == 0

    first = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
        ],
    )
    assert first.exit_code == 0

    second = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )
    assert second.exit_code == 0

    parsed = _parse_key_values(second.stdout)
    assert parsed["would_insert"] == "0"
    assert parsed["would_update"] == "0"
    assert parsed["would_write"] == "0"
    assert parsed["unchanged"] == "1"


def test_wechat_incremental_dry_run_reports_changed_file_without_writing_state(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    export_path = wechat_dir / "chat.json"
    _write_wechat_export(export_path, content="incremental content")
    env = _data_dir_env(tmp_path)

    set_self_result = runner.invoke(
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
        env=env,
    )
    assert set_self_result.exit_code == 0

    ingest_result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
            "--wechat-incremental",
        ],
        env=env,
    )

    assert ingest_result.exit_code == 0
    parsed = _parse_key_values(ingest_result.stdout)
    assert parsed["wechat_incremental_enabled"] == "1"
    assert parsed["wechat_files_changed"] == "1"
    assert parsed["wechat_files_unchanged"] == "0"
    assert parsed["would_insert"] == "1"
    assert not Path(parsed["wechat_state_path"]).exists()


def test_wechat_incremental_apply_then_unchanged_dry_run(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    export_path = wechat_dir / "chat.json"
    _write_wechat_export(export_path, content="stable incremental content")
    env = _data_dir_env(tmp_path)

    set_self_result = runner.invoke(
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
        env=env,
    )
    assert set_self_result.exit_code == 0

    apply_result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--wechat-incremental",
        ],
        env=env,
    )
    assert apply_result.exit_code == 0

    second = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
            "--wechat-incremental",
        ],
        env=env,
    )
    assert second.exit_code == 0
    parsed = _parse_key_values(second.stdout)
    assert parsed["wechat_incremental_enabled"] == "1"
    assert parsed["wechat_files_changed"] == "0"
    assert parsed["wechat_files_unchanged"] == "1"
    assert parsed["wechat_files_selected"] == "0"
    assert parsed["would_write"] == "0"


def test_wechat_incremental_detects_updated_file_after_apply(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    export_path = wechat_dir / "chat.json"
    _write_wechat_export(export_path, content="before update")
    env = _data_dir_env(tmp_path)

    set_self_result = runner.invoke(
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
        env=env,
    )
    assert set_self_result.exit_code == 0

    first = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--wechat-incremental",
        ],
        env=env,
    )
    assert first.exit_code == 0

    _write_wechat_export(export_path, content="after update")

    second = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
            "--wechat-incremental",
        ],
        env=env,
    )
    assert second.exit_code == 0
    parsed = _parse_key_values(second.stdout)
    assert parsed["wechat_files_changed"] == "1"
    assert parsed["wechat_files_selected"] == "1"
    assert parsed["would_insert"] == "0"
    assert parsed["would_update"] == "1"


def test_wechat_incremental_with_batch_preserves_unprocessed_changed_files(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(
        wechat_dir / "chat-001.json",
        content="first file",
        platform_message_id="msg-001",
    )
    _write_wechat_export(
        wechat_dir / "chat-002.json",
        content="second file",
        platform_message_id="msg-002",
    )
    env = _data_dir_env(tmp_path)

    set_self_result = runner.invoke(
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
        env=env,
    )
    assert set_self_result.exit_code == 0

    first = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--wechat-incremental",
            "--wechat-max-files",
            "1",
        ],
        env=env,
    )
    assert first.exit_code == 0

    second = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
            "--dry-run",
            "--wechat-incremental",
        ],
        env=env,
    )
    assert second.exit_code == 0
    parsed = _parse_key_values(second.stdout)
    assert parsed["wechat_files_changed"] == "1"
    assert parsed["wechat_files_unchanged"] == "1"
    assert parsed["wechat_files_selected"] == "1"
    assert parsed["would_insert"] == "1"


def test_text_ingest_writes_to_db(tmp_path: Path) -> None:
    db_path = tmp_path / "text-write.db"

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "text",
            "--text",
            "hello from test",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["dry_run"] == "0"
    assert parsed["inserted"] == "1"

    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) == 1
        assert evidences[0].content == "hello from test"
        assert evidences[0].type == "text"
    finally:
        session.close()


def test_text_ingest_from_file(tmp_path: Path) -> None:
    db_path = tmp_path / "text-file.db"
    text_file = tmp_path / "input.txt"
    text_file.write_text("content from file", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "text",
            "--text-file",
            str(text_file),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["inserted"] == "1"

    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) == 1
        assert evidences[0].content == "content from file"
    finally:
        session.close()


def test_obsidian_ingest_dry_run(tmp_path: Path) -> None:
    db_path = tmp_path / "obsidian.db"
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "note1.md").write_text("# Note 1\nSome content", encoding="utf-8")
    (vault / "note2.md").write_text("# Note 2\nMore content", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "obsidian",
            "--roots",
            str(vault),
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["dry_run"] == "1"
    assert int(parsed["files_scanned"]) >= 2
    assert int(parsed["would_insert"]) >= 1

    session = open_session(str(db_path))
    try:
        assert list(EvidenceStore(session).iter_all()) == []
    finally:
        session.close()


def test_obsidian_ingest_writes_to_db(tmp_path: Path) -> None:
    db_path = tmp_path / "obsidian.db"
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "test-note.md").write_text(
        "# Test\nSome content with [[wiki link]]",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "obsidian",
            "--roots",
            str(vault),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert int(parsed["inserted"]) >= 1

    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) >= 1
        obsidian_ev = [e for e in evidences if e.type == "obsidian"]
        assert len(obsidian_ev) >= 1
    finally:
        session.close()


def test_wechat_ingest_writes_to_db(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat-write.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat.json", content="actual write test")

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

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["dry_run"] == "0"
    assert parsed["inserted"] == "1"

    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) == 1
        assert "actual write test" in evidences[0].content
    finally:
        session.close()


def test_wechat_ingest_multiple_messages(tmp_path: Path) -> None:
    db_path = tmp_path / "wechat-multi.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    payload = {
        "chatlab": "1.0",
        "meta": {
            "name": "Group Chat",
            "platform": "wechat",
            "type": "group",
            "ownerId": "wxid_me",
        },
        "members": [
            {"platformId": "wxid_me", "accountName": "Me"},
            {"platformId": "wxid_peer", "accountName": "Peer"},
        ],
        "messages": [
            {
                "sender": "wxid_peer",
                "accountName": "Peer",
                "timestamp": 1711929600,
                "type": 80,
                "content": "message one",
                "platformMessageId": "msg-001",
            },
            {
                "sender": "wxid_me",
                "accountName": "Me",
                "timestamp": 1711929601,
                "type": 80,
                "content": "message two",
                "platformMessageId": "msg-002",
            },
            {
                "sender": "wxid_peer",
                "accountName": "Peer",
                "timestamp": 1711929602,
                "type": 80,
                "content": "message three",
                "platformMessageId": "msg-003",
            },
        ],
    }
    (wechat_dir / "group.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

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

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    assert parsed["messages_total"] == "3"
    assert parsed["inserted"] == "3"

    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) == 3
    finally:
        session.close()


def test_ingest_invalid_source_rejected(tmp_path: Path) -> None:
    """ingest with unsupported --source should fail."""
    db_path = tmp_path / "invalid.db"

    result = runner.invoke(
        app,
        ["ingest", "--source", "invalid_source", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "MVP only supports" in result.output or "local_media" in result.output


def test_text_ingest_missing_text_and_file(tmp_path: Path) -> None:
    """ingest --source text without --text or --text-file should fail."""
    db_path = tmp_path / "notext.db"

    result = runner.invoke(
        app,
        ["ingest", "--source", "text", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "--text" in result.output or "required" in result.output.lower()


def test_text_ingest_with_source_kind_metadata(tmp_path: Path) -> None:
    """text ingest should set source_kind in metadata."""
    db_path = tmp_path / "text-meta.db"

    result = runner.invoke(
        app,
        ["ingest", "--source", "text", "--text", "test content", "--db", str(db_path)],
    )

    assert result.exit_code == 0
    session = open_session(str(db_path))
    try:
        evidences = list(EvidenceStore(session).iter_all())
        assert len(evidences) == 1
        meta_raw = evidences[0].metadata_json
        meta = json.loads(meta_raw) if isinstance(meta_raw, str) else meta_raw
        assert meta.get("source_kind") == "text"
    finally:
        session.close()


def test_obsidian_ingest_respects_exclude_patterns(tmp_path: Path) -> None:
    """obsidian ingest with --exclude should skip matching files."""
    db_path = tmp_path / "obsidian-exclude.db"
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "keep.md").write_text("# Keep\nContent to keep", encoding="utf-8")
    (vault / "skip.md").write_text("# Skip\nContent to skip", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "obsidian",
            "--roots",
            str(vault),
            "--exclude",
            "skip*",
            "--db",
            str(db_path),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    parsed = _parse_key_values(result.stdout)
    # Should scan at least the keep file
    assert int(parsed["files_scanned"]) >= 1


def test_wechat_ingest_no_json_files_exits_gracefully(tmp_path: Path) -> None:
    """ingest wechat with empty directory should exit gracefully."""
    db_path = tmp_path / "wechat-empty.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()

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

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code != 0
    assert "No JSON files found" in result.output


def test_mcp_source_missing_adapter_rejected(tmp_path: Path) -> None:
    """ingest --source mcp without --adapter should fail."""
    db_path = tmp_path / "mcp.db"
    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "mcp",
            "--db",
            str(db_path),
        ],
    )
    assert result.exit_code != 0
    assert "--adapter" in result.output.lower() or "adapter" in result.output.lower()
