"""WeChat Chat Indexer - JSON/JSONL format support."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loguru import logger

from openeternal.adapters.wechat_chat.state import build_wechat_file_signature
from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence
from openeternal.infrastructure.paths import get_data_dir
from openeternal.utils.time import utc_now_iso

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB

WECHAT_TYPE_MAP = {
    0: "text",
    1: "image",
    2: "voice",
    3: "video",
    4: "emoji",
    5: "animated_emoji",
    6: "location",
    7: "link",
    8: "card",
    9: "mini_program",
    10: "video_account",
    11: "transfer",
    12: "red_packet",
    13: "quote",
    14: "system",
    15: "recall",
    16: "voip",
    23: "voip",
    24: "mini_program",
    25: "text",
    27: "card",
    80: "system",
    99: "app",
}

SKIP_TYPES = {14, 15, 11, 12, 16}


@dataclass
class WechatChatMeta:
    name: str
    platform: str
    chat_type: str
    owner_id: str
    group_id: str | None = None
    members: list[dict[str, str]] = field(default_factory=list)


@dataclass
class WechatMessage:
    sender: str
    account_name: str
    timestamp: int
    msg_type: int
    content: str
    platform_message_id: str
    is_at: bool = False
    at_list: list[str] = field(default_factory=list)


@dataclass
class WechatScanStats:
    files_seen: int = 0
    messages_total: int = 0
    messages_skipped: int = 0
    evidence_emitted: int = 0
    parse_errors: int = 0


@dataclass(frozen=True)
class WechatIncrementalSelection:
    selected_paths: list[str]
    changed_files: int
    unchanged_files: int
    current_signatures: dict[str, str]


def _timestamp_to_iso(ts: int) -> str:
    from openeternal.utils.time import utc_from_timestamp_iso

    return utc_from_timestamp_iso(ts)


def _canonical_source_file(path: Path) -> str:
    resolved = path.resolve()
    project_root = get_data_dir().resolve().parent
    try:
        return str(resolved.relative_to(project_root))
    except ValueError:
        return str(resolved)


def _parse_chatlab_json(data: dict[str, Any]) -> tuple[WechatChatMeta, list[WechatMessage]]:
    meta_data = data.get("meta", {})
    meta = WechatChatMeta(
        name=meta_data.get("name", "Unknown"),
        platform=meta_data.get("platform", "wechat"),
        chat_type=meta_data.get("type", "private"),
        owner_id=meta_data.get("ownerId", ""),
        members=data.get("members", []),
    )

    messages = []
    for msg in data.get("messages", []):
        try:
            wm = WechatMessage(
                sender=msg.get("sender", ""),
                account_name=msg.get("accountName", ""),
                timestamp=msg.get("timestamp", 0),
                msg_type=msg.get("type", 0),
                content=msg.get("content", ""),
                platform_message_id=msg.get("platformMessageId", ""),
                is_at=msg.get("isAt", False),
                at_list=msg.get("atList", []),
            )
            messages.append(wm)
        except Exception:
            logger.warning("wechat indexer operation failed", exc_info=True)
            continue

    return meta, messages


def _parse_chatlab_jsonl(lines: list[str]) -> tuple[WechatChatMeta, list[WechatMessage]]:
    meta = WechatChatMeta(name="Unknown", platform="wechat", chat_type="private", owner_id="")
    messages: list[WechatMessage] = []
    members: list[dict[str, str]] = []

    for line in lines:
        line = line.strip()
        if not line:
            continue

        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        line_type = obj.get("_type")

        if line_type == "header":
            meta_data = obj.get("meta", {})
            meta = WechatChatMeta(
                name=meta_data.get("name", "Unknown"),
                platform=meta_data.get("platform", "wechat"),
                chat_type=meta_data.get("type", "private"),
                owner_id=meta_data.get("ownerId", ""),
                group_id=meta_data.get("groupId") if meta_data.get("type") == "group" else None,
                members=[],
            )

        elif line_type == "member":
            member = {
                "platformId": obj.get("platformId", ""),
                "accountName": obj.get("accountName", ""),
            }
            members.append(member)

        elif line_type == "message":
            try:
                msg = WechatMessage(
                    sender=obj.get("sender", ""),
                    account_name=obj.get("accountName", ""),
                    timestamp=obj.get("timestamp", 0),
                    msg_type=obj.get("type", 0),
                    content=obj.get("content", ""),
                    platform_message_id=obj.get("platformMessageId", ""),
                    is_at=obj.get("isAt", False),
                    at_list=obj.get("atList", []),
                )
                messages.append(msg)
            except Exception:
                logger.warning("wechat indexer operation failed", exc_info=True)
                continue

    meta.members = members
    return meta, messages


def iter_wechat_chat_evidence(
    *,
    file_paths: list[str],
    self_platform_user_ids: set[str],
    stats: WechatScanStats | None = None,
) -> Iterable[Evidence]:
    ingested_at = utc_now_iso()

    for file_path in file_paths:
        path = Path(file_path)
        if not path.exists():
            if stats is not None:
                stats.parse_errors += 1
            continue

        if stats is not None:
            stats.files_seen += 1

        if path.stat().st_size > MAX_FILE_SIZE:
            logger.warning("File too large: {} bytes (max {})", path.stat().st_size, MAX_FILE_SIZE)
            if stats is not None:
                stats.parse_errors += 1
            continue

        is_jsonl = path.suffix.lower() == ".jsonl"

        try:
            if is_jsonl:
                with path.open("r", encoding="utf-8") as f:
                    lines = f.readlines()
                meta, messages = _parse_chatlab_jsonl(lines)
            else:
                with path.open("r", encoding="utf-8") as f:
                    data = json.load(f)

                if "chatlab" not in data:
                    if stats is not None:
                        stats.parse_errors += 1
                    continue

                meta, messages = _parse_chatlab_json(data)

        except Exception:
            logger.warning("Failed to parse chat file", exc_info=True)
            if stats is not None:
                stats.parse_errors += 1
            continue

        for msg in messages:
            if stats is not None:
                stats.messages_total += 1

            if msg.msg_type in SKIP_TYPES:
                if stats is not None:
                    stats.messages_skipped += 1
                continue

            content = msg.content or ""
            if not content.strip():
                if stats is not None:
                    stats.messages_skipped += 1
                continue

            type_name = WECHAT_TYPE_MAP.get(msg.msg_type, "unknown")
            is_self = msg.sender in self_platform_user_ids

            metadata: dict[str, Any] = {
                "chat_name": meta.name,
                "chat_type": meta.chat_type,
                "platform": meta.platform,
                "msg_type_code": msg.msg_type,
                "msg_type_name": type_name,
                "platform_message_id": msg.platform_message_id,
                "source_file": _canonical_source_file(path),
                "sender": {
                    "platform": meta.platform,
                    "platform_user_id": msg.sender,
                    "account_name": msg.account_name,
                    "is_self": is_self,
                },
            }

            if meta.group_id:
                metadata["group_id"] = meta.group_id
            if msg.is_at:
                metadata["is_at"] = True
            if msg.at_list:
                metadata["at_list"] = msg.at_list

            chat_identifier = meta.group_id or meta.name
            source = f"wechat:{meta.platform}:{chat_identifier}:{msg.platform_message_id}"

            ev = new_evidence(
                content=msg.content,
                source=source,
                captured_at=_timestamp_to_iso(msg.timestamp),
                ingested_at=ingested_at,
                type=f"chat_{type_name}",
                metadata_json=metadata,
            )

            yield ev
            if stats is not None:
                stats.evidence_emitted += 1


def scan_wechat_db_directory(
    db_dir: str,
    stats: WechatScanStats | None = None,
) -> list[str]:
    dir_path = Path(db_dir)
    if not dir_path.exists():
        return []

    files = []
    for pattern in ["*.json", "*.jsonl"]:
        for p in sorted(dir_path.rglob(pattern)):
            if p.is_file():
                files.append(str(p))

    return sorted(files)


def select_wechat_file_batch(
    file_paths: list[str],
    *,
    start_index: int = 0,
    max_files: int | None = None,
) -> list[str]:
    if start_index < 0:
        raise ValueError("start_index must be >= 0")
    if max_files is not None and max_files < 1:
        raise ValueError("max_files must be >= 1")

    selected = file_paths[start_index:]
    if max_files is not None:
        selected = selected[:max_files]
    return selected


def select_changed_wechat_files(
    *,
    root_dir: str,
    file_paths: list[str],
    known_signatures: dict[str, str],
) -> WechatIncrementalSelection:
    root = Path(root_dir).resolve()
    selected: list[str] = []
    current_signatures: dict[str, str] = {}
    changed_files = 0
    unchanged_files = 0

    for file_path in file_paths:
        path = Path(file_path).resolve()
        try:
            relative_path = str(path.relative_to(root))
        except ValueError:
            relative_path = str(path)

        signature = build_wechat_file_signature(path)
        current_signatures[relative_path] = signature

        if known_signatures.get(relative_path) == signature:
            unchanged_files += 1
            continue

        changed_files += 1
        selected.append(str(path))

    return WechatIncrementalSelection(
        selected_paths=selected,
        changed_files=changed_files,
        unchanged_files=unchanged_files,
        current_signatures=current_signatures,
    )
