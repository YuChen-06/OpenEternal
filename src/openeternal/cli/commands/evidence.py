"""CLI evidence command - Evidence 管理命令"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from loguru import logger

from openeternal.cli.utils import (
    DB_OPTION,
    JSON_OPTION,
    export_to_file,
    normalize_time_window,
    not_found_exit,
    open_session_scope,
)
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps

evidence_app = typer.Typer(
    add_completion=False,
    help="List, inspect, search, export, and softly delete raw evidence records.",
)


def _evidence_to_dict(row: Any) -> dict[str, object]:
    return {
        "id": row.id,
        "content": row.content,
        "source": row.source,
        "captured_at": row.captured_at,
        "ingested_at": row.ingested_at,
        "type": row.type,
        "metadata_json": row.metadata_dict(),
        "is_deleted": bool(row.is_deleted),
        "deleted_at": row.deleted_at,
    }


@evidence_app.command("list")
def list_evidence(
    db: str | None = DB_OPTION,
    limit: int = typer.Option(50, "--limit"),
    since: str | None = typer.Option(None, "--since"),
    until: str | None = typer.Option(None, "--until"),
    json_output: bool = JSON_OPTION,
) -> None:
    """列出最近的 evidence 记录。"""
    normalized_since, normalized_until = normalize_time_window(since=since, until=until)
    with open_session_scope(db, readonly=True) as session:
        store = EvidenceStore(session)

        rows = store.list_recent_filtered(
            limit=limit,
            since=normalized_since,
            until=normalized_until,
        )

        if json_output:
            for r in rows:
                typer.echo(
                    json_dumps(
                        {
                            "id": r.id,
                            "source": r.source,
                            "captured_at": r.captured_at,
                            "type": r.type,
                        },
                    )
                )
            raise typer.Exit(code=0)

        for r in rows:
            typer.echo(f"{r.id}\t{r.type}\t{r.captured_at}\t{r.source}")


@evidence_app.command("show")
def show_evidence(
    evidence_id: str = typer.Argument(...),
    db: str | None = DB_OPTION,
) -> None:
    """查看单条 evidence 详情。"""
    with open_session_scope(db, readonly=True) as session:
        store = EvidenceStore(session)
        row = store.get_by_id(evidence_id)
        if row is None:
            not_found_exit("Evidence", evidence_id)
            return  # not_found_exit calls typer.Exit but add return for safety

        typer.echo(json_dumps(_evidence_to_dict(row), indent=2))


@evidence_app.command("search")
def search_evidence(
    query: str = typer.Option(..., "--query"),
    db: str | None = DB_OPTION,
    source_type: str | None = typer.Option(None, "--type"),
    since: str | None = typer.Option(None, "--since"),
    until: str | None = typer.Option(None, "--until"),
    limit: int = typer.Option(10, "--limit"),
    json_output: bool = JSON_OPTION,
    mode: str = typer.Option(
        "text",
        "--mode",
        help=("Search mode: text (ILIKE), vector (semantic via mem0), hybrid (both)"),
    ),
) -> None:
    """搜索 evidence（支持文本/向量/混合模式）。"""
    normalized_since, normalized_until = normalize_time_window(since=since, until=until)

    if mode not in ("text", "vector", "hybrid"):
        typer.echo(f"Invalid --mode: {mode}. Must be text, vector, or hybrid.", err=True)
        raise typer.Exit(code=1)

    with open_session_scope(db, readonly=True) as session:
        store = EvidenceStore(session)

        # --- text path (always run for text and hybrid) ---
        text_results: list[dict[str, object]] = []
        if mode in ("text", "hybrid"):
            rows = store.search(
                query=query,
                source_type=source_type,
                since=normalized_since,
                until=normalized_until,
                limit=limit,
            )
            text_results = [_evidence_to_dict(row) for row in rows]

        # --- vector path (run for vector and hybrid) ---
        vector_results: list[dict[str, object]] = []
        if mode in ("vector", "hybrid"):
            vector_results = _vector_search(query=query, limit=limit)
            if mode == "hybrid" and not vector_results:
                pass  # fall through to text-only output below

        # --- output ---
        if mode == "vector":
            if json_output:
                for item in vector_results:
                    typer.echo(json_dumps(item))
            else:
                for item in vector_results:
                    typer.echo(
                        f"mem0:{item.get('id', '?')}\t{item.get('type', 'claim')}"
                        f"\t{item.get('captured_at', '')}\t{item.get('source', 'mem0')}"
                        f"\t[score={item.get('score', 'N/A')}]"
                    )
            raise typer.Exit(code=0)

        if mode == "hybrid":
            # Merge: vector results first (ranked by score), then text results
            merged = _merge_hybrid_results(vector_results, text_results, limit=limit)
            if json_output:
                for item in merged:
                    typer.echo(json_dumps(item))
            else:
                for item in merged:
                    tid = item.get("id", "?")
                    ttype = item.get("type", "?")
                    tcap = item.get("captured_at", "")
                    tsrc = item.get("source", "")
                    typer.echo(f"{tid}\t{ttype}\t{tcap}\t{tsrc}")
            raise typer.Exit(code=0)

        # --- text mode (default) ---
        if json_output:
            for item in text_results:
                typer.echo(json_dumps(item))
        else:
            for item in text_results:
                tid = item.get("id", "?")
                ttype = item.get("type", "?")
                tcap = item.get("captured_at", "")
                tsrc = item.get("source", "")
                typer.echo(f"{tid}\t{ttype}\t{tcap}\t{tsrc}")


@evidence_app.command("delete")
@audited_command("evidence", "delete")
def delete_evidence(
    evidence_id: str = typer.Argument(...),
    db: str | None = DB_OPTION,
    restore: bool = typer.Option(False, "--restore"),
) -> None:
    """软删除或恢复 evidence 记录。"""
    with open_session_scope(db) as session:
        store = EvidenceStore(session)
        result = store.set_deleted(evidence_id=evidence_id, deleted=not restore)
        if result is None:
            typer.echo(f"Evidence not found: {evidence_id}", err=True)
            raise typer.Exit(code=1)

        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "evidence_id": result.evidence_id,
                    "changed": result.changed,
                    "is_deleted": result.is_deleted,
                    "deleted_at": result.deleted_at,
                    "action": "restore" if restore else "delete",
                },
            )
        )


@evidence_app.command("export")
def export_evidence(
    db: str | None = DB_OPTION,
    out: str = typer.Option(..., "--out"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter evidence captured on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter evidence captured on or before this ISO date.",
    ),
) -> None:
    """导出 evidence 到 JSON/JSONL 文件。"""
    with open_session_scope(db, readonly=True) as session:
        store = EvidenceStore(session)

        out_path = Path(out)
        if since or until:
            rows = store.list_recent_filtered(limit=1_000_000, since=since, until=until)
        else:
            rows = list(store.iter_all())

        dicts = [_evidence_to_dict(r) for r in rows]
        is_jsonl = out_path.suffix.lower() == ".jsonl"
        is_json = out_path.suffix.lower() == ".json"

        if is_jsonl or is_json:
            export_to_file(out_path, dicts, json_lines=is_jsonl)
            raise typer.Exit(code=0)

        raise typer.BadParameter("--out must end with .jsonl or .json")


def _vector_search(query: str, *, limit: int) -> list[dict[str, object]]:
    """Search claim vectors via Mem0Adapter. Returns empty list on any failure."""
    try:
        from openeternal.adapters.mem0_adapter import Mem0Adapter, load_mem0_config

        cfg = load_mem0_config()
        adapter = Mem0Adapter(cfg)
        claims = adapter.search_memories(query=query)
        results: list[dict[str, object]] = []
        for c in claims[:limit]:
            results.append(
                {
                    "id": c.id,
                    "type": "claim_vector",
                    "source": f"mem0:{c.entity_key}",
                    "captured_at": c.created_at,
                    "content": c.content[:200],
                    "score": round(c.confidence, 4),
                }
            )
        return results
    except Exception:
        logger.error("evidence command failed", exc_info=True)
        return []


def _merge_hybrid_results(
    vector: list[dict[str, object]],
    text: list[dict[str, object]],
    *,
    limit: int,
) -> list[dict[str, object]]:
    """Merge vector and text results, deduplicating by content similarity."""
    merged: list[dict[str, object]] = list(vector)
    seen_contents = {str(item.get("content", ""))[:80] for item in vector}

    for item in text:
        content_key = str(item.get("content", ""))[:80]
        if content_key not in seen_contents:
            merged.append(item)
            seen_contents.add(content_key)

    return merged[:limit]
