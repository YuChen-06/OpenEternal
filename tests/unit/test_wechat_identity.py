from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.models import PersonORM

runner = CliRunner()


def _write_wechat_export(
    path: Path,
    *,
    message_id: str = "msg-001",
    content: str = "hello from me",
    msg_type: int = 0,
) -> None:
    payload = {
        "chatlab": "1.0",
        "meta": {
            "name": "Test Chat",
            "platform": "wechat",
            "type": "private",
            "ownerId": "legacy-owner-id",
        },
        "messages": [
            {
                "sender": "wxid_me",
                "accountName": "Me",
                "timestamp": 1711929600,
                "type": msg_type,
                "content": content,
                "platformMessageId": message_id,
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_wechat_ingest_requires_self_identity(tmp_path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat.json")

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

    assert result.exit_code == 2
    assert "wechat self identity not configured" in f"{result.stdout}\n{result.stderr}"


def test_wechat_ingest_uses_platform_identity_for_is_self(tmp_path) -> None:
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
        ],
    )
    assert ingest_result.exit_code == 0

    session = open_session(str(db_path))
    try:
        rows = list(EvidenceStore(session).iter_all())
        assert len(rows) == 1
        metadata = rows[0].metadata_dict()
        assert metadata["sender"]["platform_user_id"] == "wxid_me"
        assert metadata["sender"]["is_self"] is True
    finally:
        session.close()


def test_wechat_identity_resolution_reuses_self_person_and_binds_people(tmp_path) -> None:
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
        ],
    )
    assert ingest_result.exit_code == 0

    resolve_result = runner.invoke(
        app,
        [
            "identity",
            "resolve-wechat-senders",
            "--db",
            str(db_path),
        ],
    )
    assert resolve_result.exit_code == 0
    assert "people_bound=1" in resolve_result.stdout
    assert "persons_created=0" in resolve_result.stdout

    session = open_session(str(db_path))
    try:
        rows = list(EvidenceStore(session).iter_all())
        assert len(rows) == 1
        metadata = rows[0].metadata_dict()
        assert metadata["people"] == ["person:self"]

        alias_map = session.query(PersonORM).all()
        assert len(alias_map) == 1
        assert alias_map[0].id == "person:self"
    finally:
        session.close()


def test_wechat_ingest_canonicalizes_source_file_under_data_dir(tmp_path, monkeypatch) -> None:
    data_dir = tmp_path / ".openeternal"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(data_dir / "db" / "openeternal.db"))

    db_path = data_dir / "db" / "openeternal.db"
    wechat_dir = data_dir / "sources" / "chat" / "wechat"
    wechat_dir.mkdir(parents=True)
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
        ],
    )
    assert ingest_result.exit_code == 0

    session = open_session(str(db_path))
    try:
        rows = list(EvidenceStore(session).iter_all())
        assert len(rows) == 1
        metadata = rows[0].metadata_dict()
        assert metadata["source_file"] == str(
            Path(".openeternal") / "sources" / "chat" / "wechat" / "chat.json"
        )
    finally:
        session.close()


def test_wechat_ingest_dry_run_supports_explicit_batch_window(tmp_path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat-001.json", message_id="msg-001", content="first")
    _write_wechat_export(wechat_dir / "chat-002.json", message_id="msg-002", content="second")
    _write_wechat_export(wechat_dir / "chat-003.json", message_id="msg-003", content="third")

    result = runner.invoke(
        app,
        [
            "ingest",
            "--source",
            "wechat",
            "--wechat-db",
            str(wechat_dir),
            "--wechat-start-index",
            "1",
            "--wechat-max-files",
            "1",
            "--dry-run",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0
    assert "wechat_files_total=3" in result.stdout
    assert "wechat_batch_start_index=1" in result.stdout
    assert "wechat_batch_max_files=1" in result.stdout
    assert "wechat_files_selected=1" in result.stdout
    assert "would_insert=1" in result.stdout
    assert "messages_total=1" in result.stdout


def test_wechat_ingest_batch_window_only_writes_selected_files(tmp_path) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(wechat_dir / "chat-001.json", message_id="msg-001", content="first")
    _write_wechat_export(wechat_dir / "chat-002.json", message_id="msg-002", content="second")
    _write_wechat_export(wechat_dir / "chat-003.json", message_id="msg-003", content="third")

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
            "--wechat-start-index",
            "1",
            "--wechat-max-files",
            "1",
            "--db",
            str(db_path),
        ],
    )
    assert ingest_result.exit_code == 0
    assert "wechat_files_selected=1" in ingest_result.stdout

    session = open_session(str(db_path))
    try:
        rows = list(EvidenceStore(session).iter_all())
        assert len(rows) == 1
        assert rows[0].source.endswith("msg-002")
        assert rows[0].content == "second"
    finally:
        session.close()


@pytest.mark.parametrize(
    ("msg_type", "content", "expected_type", "expected_msg_type_name"),
    [
        (24, "[小程序] 青年大学习", "chat_mini_program", "mini_program"),
        (25, "我也是", "chat_text", "text"),
    ],
)
def test_wechat_ingest_maps_export_variant_message_types(
    tmp_path: Path,
    msg_type: int,
    content: str,
    expected_type: str,
    expected_msg_type_name: str,
) -> None:
    db_path = tmp_path / "wechat.db"
    wechat_dir = tmp_path / "wechat"
    wechat_dir.mkdir()
    _write_wechat_export(
        wechat_dir / f"chat-{msg_type}.json",
        message_id=f"msg-{msg_type}",
        content=content,
        msg_type=msg_type,
    )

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
        ],
    )
    assert ingest_result.exit_code == 0

    session = open_session(str(db_path))
    try:
        rows = list(EvidenceStore(session).iter_all())
        assert len(rows) == 1
        metadata = rows[0].metadata_dict()
        assert rows[0].type == expected_type
        assert metadata["msg_type_code"] == msg_type
        assert metadata["msg_type_name"] == expected_msg_type_name
    finally:
        session.close()
