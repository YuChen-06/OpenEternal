"""CLI ingest command - 数据导入命令"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import typer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from openeternal.adapters.local_media.cursor import get_default_cursor_path, load_root_cursor
from openeternal.adapters.local_media.indexer import LocalMediaScanStats, iter_local_media_evidence
from openeternal.adapters.obsidian.indexer import ObsidianIngestAdapter
from openeternal.adapters.wechat_chat.indexer import (
    WechatScanStats,
    iter_wechat_chat_evidence,
    scan_wechat_db_directory,
    select_changed_wechat_files,
    select_wechat_file_batch,
)
from openeternal.adapters.wechat_chat.state import (
    default_wechat_ingest_state_path,
    load_wechat_file_signatures,
    merge_wechat_file_signatures,
    save_wechat_file_signatures,
    select_wechat_processed_signatures,
)
from openeternal.cli.utils import DB_OPTION, open_session_scope
from openeternal.core.evidence.factory import new_evidence
from openeternal.core.security.pii import PiiAction, PiiMode, decide_pii_action, detect_pii_types
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.paths import get_wechat_chat_dir
from openeternal.utils.audit import audited_command
from openeternal.utils.time import utc_now_iso

ingest_app = typer.Typer(add_completion=False, invoke_without_command=True)


def _wechat_summary_lines(
    *,
    self_platform_user_ids: set[str] | None,
    wechat_incremental: bool,
    wechat_state_path: str,
    wechat_total_files: int,
    wechat_changed_files: int,
    wechat_unchanged_files: int,
    wechat_start_index: int,
    wechat_max_files: int | None,
    wechat_selected_files: int,
    wechat_files_seen: int,
    messages_total: int,
    messages_skipped: int,
    evidence_emitted: int,
    parse_errors: int,
) -> list[str]:
    wechat_batch_max = wechat_max_files if wechat_max_files is not None else "all"
    return [
        f"self_identity_configured={int(bool(self_platform_user_ids))}",
        f"wechat_incremental_enabled={int(wechat_incremental)}",
        f"wechat_state_path={wechat_state_path}",
        f"wechat_files_total={wechat_total_files}",
        f"wechat_files_changed={wechat_changed_files}",
        f"wechat_files_unchanged={wechat_unchanged_files}",
        f"wechat_batch_start_index={wechat_start_index}",
        f"wechat_batch_max_files={wechat_batch_max}",
        f"wechat_files_selected={wechat_selected_files}",
        f"wechat_files={wechat_files_seen}",
        f"messages_total={messages_total}",
        f"messages_skipped={messages_skipped}",
        f"evidence_emitted={evidence_emitted}",
        f"parse_errors={parse_errors}",
    ]


def _format_ingest_summary(
    *,
    dry_run: bool,
    roots_count: int,
    files_scanned: int,
    inserted: int,
    updated: int,
    would_insert: int = 0,
    would_update: int = 0,
    would_write: int = 0,
    unchanged: int = 0,
    section_lines: list[str] | None = None,
    duration_s: float = 0.0,
) -> str:
    lines = [
        f"dry_run={int(dry_run)}",
        f"roots={roots_count}",
        f"files_scanned={files_scanned}",
        f"inserted={inserted}",
        f"updated={updated}",
    ]
    if dry_run:
        lines.extend(
            [
                f"would_insert={would_insert}",
                f"would_update={would_update}",
                f"would_write={would_write}",
                f"unchanged={unchanged}",
            ]
        )
    if section_lines:
        lines.extend(section_lines)
    lines.append(f"duration_s={duration_s:.2f}")
    return "\n".join(lines)


@dataclass
class WechatIngestResult:
    """Result from _ingest_wechat helper."""

    items: list = field(default_factory=list)
    stats: WechatScanStats = field(default_factory=WechatScanStats)
    self_platform_user_ids: set[str] = field(default_factory=set)
    total_files: int = 0
    selected_files: int = 0
    changed_files: int = 0
    unchanged_files: int = 0
    state_path: str = ""
    known_signatures: dict[str, str] = field(default_factory=dict)
    current_signatures: dict[str, str] = field(default_factory=dict)
    processed_signatures: dict[str, str] = field(default_factory=dict)
    root_key: str | None = None


def _ingest_wechat(
    *,
    wechat_db: str,
    wechat_start_index: int,
    wechat_max_files: int | None,
    wechat_incremental: bool,
    dry_run: bool,
    session: Session,
) -> WechatIngestResult:
    """Handle WeChat-specific ingestion logic."""
    result = WechatIngestResult()
    result.root_key = str(Path(wechat_db).resolve())
    result.state_path = default_wechat_ingest_state_path()

    identity_store = IdentityStore(session)
    result.self_platform_user_ids = identity_store.get_self_platform_user_ids("wechat")
    if not result.self_platform_user_ids:
        if dry_run:
            result.self_platform_user_ids = set()
        else:
            typer.echo(
                "wechat self identity not configured: run "
                "'openeternal identity set-self --platform wechat "
                "--platform-user-id <wxid>' first",
                err=True,
            )
            raise typer.Exit(code=2)

    all_json_paths = scan_wechat_db_directory(wechat_db, stats=result.stats)
    result.total_files = len(all_json_paths)
    if not all_json_paths:
        typer.echo(f"No JSON files found in wechat_db directory: {wechat_db}", err=True)
        raise typer.Exit(code=2)

    candidate_paths = all_json_paths
    if wechat_incremental:
        result.known_signatures = load_wechat_file_signatures(
            state_path=result.state_path,
            root=result.root_key,
        )
        incremental = select_changed_wechat_files(
            root_dir=wechat_db,
            file_paths=all_json_paths,
            known_signatures=result.known_signatures,
        )
        candidate_paths = incremental.selected_paths
        result.changed_files = incremental.changed_files
        result.unchanged_files = incremental.unchanged_files
        result.current_signatures = incremental.current_signatures

    json_paths = select_wechat_file_batch(
        candidate_paths,
        start_index=wechat_start_index,
        max_files=wechat_max_files,
    )
    result.selected_files = len(json_paths)

    if wechat_incremental:
        result.processed_signatures = select_wechat_processed_signatures(
            root=wechat_db,
            selected_paths=json_paths,
            current_signatures=result.current_signatures,
        )

    if not json_paths:
        typer.echo(
            _format_ingest_summary(
                dry_run=dry_run,
                roots_count=0,
                files_scanned=0,
                inserted=0,
                updated=0,
                section_lines=_wechat_summary_lines(
                    self_platform_user_ids=result.self_platform_user_ids,
                    wechat_incremental=wechat_incremental,
                    wechat_state_path=result.state_path,
                    wechat_total_files=result.total_files,
                    wechat_changed_files=result.changed_files,
                    wechat_unchanged_files=result.unchanged_files,
                    wechat_start_index=wechat_start_index,
                    wechat_max_files=wechat_max_files,
                    wechat_selected_files=0,
                    wechat_files_seen=0,
                    messages_total=0,
                    messages_skipped=0,
                    evidence_emitted=0,
                    parse_errors=0,
                ),
            )
        )
        raise typer.Exit(code=0)

    result.items = list(
        iter_wechat_chat_evidence(
            file_paths=json_paths,
            self_platform_user_ids=result.self_platform_user_ids,
            stats=result.stats,
        )
    )
    return result


@dataclass
class FileIngestResult:
    """Result from _ingest_other_source helper."""

    items: list = field(default_factory=list)
    local_media_stats: LocalMediaScanStats | None = None
    obsidian_stats: dict | None = None


def _ingest_other_source(
    *,
    source: str,
    roots: list[str] | None,
    include: list[str],
    exclude: list[str],
    with_hash: bool,
    max_files: int | None,
    cursor_path: str,
    text: str | None,
    text_file: Path | None,
    adapter: str | None,
    session: object,
) -> FileIngestResult:
    """Handle non-WeChat source ingestion (local_media, text, obsidian, mcp)."""
    result = FileIngestResult()

    if source == "local_media":
        result.local_media_stats = LocalMediaScanStats()
        root_cursors = {root: load_root_cursor(cursor_path, root) for root in roots or []}
        result.items = list(
            iter_local_media_evidence(
                roots=roots or [],
                include_globs=include,
                exclude_globs=exclude,
                with_hash=with_hash,
                max_files=max_files,
                cursor_path=cursor_path,
                root_cursors=root_cursors,
                stats=result.local_media_stats,
            )
        )

    elif source == "text":
        if text_file is not None:
            text = text_file.read_text(encoding="utf-8")
        if text is None:
            raise typer.BadParameter("--text or --text-file is required when --source text")
        now = utc_now_iso()
        result.items = [
            new_evidence(
                content=text,
                source=f"text:{now}",
                captured_at=now,
                ingested_at=now,
                type="text",
                metadata_json={"source_kind": "text"},
            )
        ]

    elif source == "obsidian":
        try:
            obsidian_adapter = ObsidianIngestAdapter(
                vault_path=roots[0] if roots else None,
                exclude_patterns=exclude or None,
                include_patterns=include or None,
            )
            result.obsidian_stats = obsidian_adapter.get_stats()
            result.items = obsidian_adapter.ingest()
        except ValueError as e:
            typer.echo(f"Obsidian config error: {e}", err=True)
            raise typer.Exit(code=2) from e
        except Exception as e:
            typer.echo(f"Obsidian scan failed: {e}", err=True)
            raise typer.Exit(code=2) from e

    elif source == "mcp":
        if adapter is None:
            raise typer.BadParameter("--adapter is required when --source mcp")

        async def _run_mcp_ingest() -> list:
            from openeternal.adapters.mcp_adapter import GenericMCPIngestAdapter
            from openeternal.infrastructure.mcp.client import MCPClientManager

            manager = MCPClientManager()
            adapter_config = None
            for cfg in manager.ingest_configs:
                if cfg.name == adapter:
                    adapter_config = cfg
                    break
            if adapter_config is None:
                raise ValueError(f"MCP adapter '{adapter}' not found in config")
            try:
                await manager.connect_all()
                mcp_adapter = GenericMCPIngestAdapter(adapter_config, manager)
                return await mcp_adapter.ingest()
            finally:
                await manager.disconnect_all()

        try:
            result.items = asyncio.run(_run_mcp_ingest())
        except ValueError as e:
            typer.echo(f"MCP adapter error: {e}", err=True)
            raise typer.Exit(code=2) from e
        except Exception as e:
            typer.echo(f"MCP ingest failed: {e}", err=True)
            raise typer.Exit(code=2) from e

    return result


@ingest_app.callback()
@audited_command("ingest", "ingest")
def ingest(
    db: str | None = DB_OPTION,
    source: str = typer.Option("local_media", "--source"),
    roots: list[str] | None = typer.Option(None, "--roots"),
    include: list[str] = typer.Option([], "--include"),
    exclude: list[str] = typer.Option([], "--exclude"),
    with_hash: bool = typer.Option(False, "--with-hash"),
    max_files: int | None = typer.Option(None, "--max-files"),
    reset_cursor: bool = typer.Option(False, "--reset-cursor"),
    pii_mode: str = typer.Option("relaxed", "--pii-mode"),
    skip_pii_check: bool = typer.Option(False, "--skip-pii-check"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    text: str | None = typer.Option(None, "--text"),
    text_file: Path | None = typer.Option(None, "--text-file"),
    wechat_db: str | None = typer.Option(None, "--wechat-db"),
    wechat_start_index: int = typer.Option(0, "--wechat-start-index", min=0),
    wechat_max_files: int | None = typer.Option(None, "--wechat-max-files", min=1),
    wechat_incremental: bool = typer.Option(False, "--wechat-incremental"),
    adapter: str | None = typer.Option(
        None, "--adapter", help="MCP adapter name (required when --source mcp)"
    ),
) -> None:
    """Ingest data into OpenEternal evidence store.

    Sources:
    - local_media: Scan local media files (requires exiftool)
    - text: Ingest raw text content
    - wechat: Ingest WeChat chat history (chatlab.fun/CipherTalk JSON format)
    - obsidian: Ingest Obsidian Vault notes (L0 scan)
    - mcp: Ingest via MCP adapter (requires --adapter)
    """
    cursor_path = get_default_cursor_path()

    if source not in {"local_media", "text", "wechat", "obsidian", "mcp"}:
        raise typer.BadParameter("MVP only supports --source local_media|text|wechat|obsidian|mcp")

    if source == "local_media":
        if reset_cursor:
            try:
                os.remove(cursor_path)
            except FileNotFoundError:
                pass  # cursor doesn't exist yet
            except OSError as e:
                err = str(e).strip() or repr(e)
                typer.echo(
                    f"Failed to reset cursor: path={cursor_path} error={err}",
                    err=True,
                )
                raise typer.Exit(code=2) from e

        if not roots:
            roots_env = os.getenv("OPENETERNAL_INGEST_ROOTS", "").strip()
            if roots_env:
                roots = [p.strip() for p in roots_env.replace(",", ";").split(";") if p.strip()]

        if not roots:
            raise typer.BadParameter(
                "--roots is required (or set OPENETERNAL_INGEST_ROOTS in ENV/.env)"
            )

    if source == "wechat":
        if wechat_db is None:
            wechat_db = str(get_wechat_chat_dir())
        assert wechat_db is not None

    t0 = time.time()

    with open_session_scope(db) as session:
        store = EvidenceStore(session)

        # -- Dispatch to source-specific helpers --
        wechat_result: WechatIngestResult | None = None
        file_result = FileIngestResult()

        if source == "wechat":
            assert wechat_db is not None
            wechat_result = _ingest_wechat(
                wechat_db=cast(str, wechat_db),
                wechat_start_index=wechat_start_index,
                wechat_max_files=wechat_max_files,
                wechat_incremental=wechat_incremental,
                dry_run=dry_run,
                session=session,
            )
            items = wechat_result.items
        else:
            file_result = _ingest_other_source(
                source=source,
                roots=roots,
                include=include,
                exclude=exclude,
                with_hash=with_hash,
                max_files=max_files,
                cursor_path=cursor_path,
                text=text,
                text_file=text_file,
                adapter=adapter,
                session=session,
            )
            items = file_result.items

        # -- PII gating --
        valid_modes = {m.value for m in PiiMode}
        if pii_mode not in valid_modes:
            typer.echo(
                f"Error: Invalid pii-mode '{pii_mode}'. Valid values: "
                f"{', '.join(sorted(valid_modes))}",
                err=True,
            )
            raise typer.Exit(code=1)
        mode = PiiMode(pii_mode)
        if not skip_pii_check:
            gated_items = []
            for ev in items:
                detected = detect_pii_types(ev.content)
                decision = decide_pii_action(detected, mode=mode)
                if decision is None:
                    gated_items.append(ev)
                    continue

                pii_types = sorted(t.value for t in decision.detected_types)
                if decision.action == PiiAction.BLOCK:
                    typer.echo(
                        f"PII detected: types={pii_types} source={ev.source}",
                        err=True,
                    )
                    raise typer.Exit(code=2)

                if decision.action == PiiAction.PASS_WITH_FLAG:
                    meta = dict(ev.metadata_json)
                    meta["pii_detected"] = True
                    meta["pii_types"] = pii_types
                    gated_items.append(
                        type(ev)(
                            id=ev.id,
                            content=ev.content,
                            source=ev.source,
                            captured_at=ev.captured_at,
                            ingested_at=ev.ingested_at,
                            type=ev.type,
                            metadata_json=meta,
                            is_deleted=ev.is_deleted,
                            deleted_at=ev.deleted_at,
                        )
                    )
                    continue

                gated_items.append(ev)

            items = gated_items

        # -- Upsert / dry run --
        if dry_run:
            plan = store.plan_upsert_many(items)
            inserted = 0
            updated = 0
        else:
            try:
                inserted, updated = store.upsert_many(items)
            except SQLAlchemyError as e:
                err = str(e).strip() or repr(e)
                typer.echo(
                    "DB write failed during ingest (stage=upsert_many)\n"
                    f"items={len(items)}\n"
                    f"error={type(e).__name__}: {err}",
                    err=True,
                )
                raise typer.Exit(code=2) from e
            if (
                wechat_result is not None
                and wechat_incremental
                and wechat_result.root_key is not None
            ):
                persisted_signatures = merge_wechat_file_signatures(
                    known_signatures=wechat_result.known_signatures,
                    current_signatures=wechat_result.current_signatures,
                    processed_signatures=wechat_result.processed_signatures,
                )
                save_wechat_file_signatures(
                    state_path=wechat_result.state_path,
                    root=wechat_result.root_key,
                    signatures=persisted_signatures,
                )

        # -- Summary --
        duration_s = time.time() - t0
        roots_count = len(roots) if roots is not None else 0

        section_lines: list[str] = []

        if file_result.local_media_stats is not None:
            stats = file_result.local_media_stats
            skipped_total = (
                stats.skipped_not_file
                + stats.skipped_by_cursor
                + stats.skipped_excluded
                + stats.skipped_stat_error
                + stats.skipped_zero_size
                + stats.skipped_unsupported_ext
            )
            errors_total = stats.exiftool_error + stats.hash_content_error
            section_lines.extend(
                [
                    f"skipped={skipped_total}",
                    f"errors={errors_total}",
                    f"roots_missing={stats.roots_missing}",
                    f"files_seen={stats.files_seen}",
                    f"evidence_emitted={stats.evidence_emitted}",
                    f"skipped_by_cursor={stats.skipped_by_cursor}",
                    f"skipped_excluded={stats.skipped_excluded}",
                    f"skipped_stat_error={stats.skipped_stat_error}",
                    f"skipped_zero_size={stats.skipped_zero_size}",
                    f"skipped_unsupported_ext={stats.skipped_unsupported_ext}",
                    f"exiftool_error={stats.exiftool_error}",
                    f"hash_content_error={stats.hash_content_error}",
                ]
            )

        if wechat_result is not None:
            wr = wechat_result
            section_lines.extend(
                _wechat_summary_lines(
                    self_platform_user_ids=wr.self_platform_user_ids,
                    wechat_incremental=wechat_incremental,
                    wechat_state_path=wr.state_path,
                    wechat_total_files=wr.total_files,
                    wechat_changed_files=wr.changed_files,
                    wechat_unchanged_files=wr.unchanged_files,
                    wechat_start_index=wechat_start_index,
                    wechat_max_files=wechat_max_files,
                    wechat_selected_files=wr.selected_files,
                    wechat_files_seen=wr.stats.files_seen,
                    messages_total=wr.stats.messages_total,
                    messages_skipped=wr.stats.messages_skipped,
                    evidence_emitted=wr.stats.evidence_emitted,
                    parse_errors=wr.stats.parse_errors,
                )
            )

        if file_result.obsidian_stats is not None:
            section_lines.extend(
                [
                    f"vault_path={file_result.obsidian_stats.get('vault_path', '')}",
                    f"total_files={file_result.obsidian_stats.get('total_files', 0)}",
                    f"files_with_frontmatter="
                    f"{file_result.obsidian_stats.get('files_with_frontmatter', 0)}",
                    f"total_wiki_links={file_result.obsidian_stats.get('total_wiki_links', 0)}",
                    f"total_relations={file_result.obsidian_stats.get('total_relations', 0)}",
                ]
            )

        if source == "mcp":
            section_lines.extend(
                [
                    f"mcp_adapter={adapter}",
                    f"mcp_items={len(items)}",
                ]
            )

        summary_kwargs: dict[str, object] = {
            "dry_run": dry_run,
            "roots_count": roots_count,
            "files_scanned": len(items),
            "inserted": inserted,
            "updated": updated,
            "section_lines": section_lines,
            "duration_s": duration_s,
        }
        if dry_run:
            summary_kwargs.update(
                would_insert=plan.would_insert,
                would_update=plan.would_update,
                would_write=plan.would_insert + plan.would_update,
                unchanged=plan.unchanged,
            )
        typer.echo(_format_ingest_summary(**summary_kwargs))  # type: ignore[arg-type]
