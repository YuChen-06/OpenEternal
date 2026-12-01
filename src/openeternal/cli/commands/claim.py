"""CLI claim command - Claim 管理命令"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from openeternal.cli.utils import (
    DB_OPTION,
    JSON_OPTION,
    export_to_file,
    not_found_exit,
    open_session_scope,
)
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.models import ClaimORM
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps

claim_app = typer.Typer(
    add_completion=False,
    help="Inspect stored claims and their supporting evidence links.",
)


def _claim_to_dict(r: ClaimORM, *, include_spans: bool = False) -> dict[str, Any]:
    """Serialize a claim ORM row to a dict for JSON output."""
    d: dict[str, Any] = {
        "id": r.id,
        "claim_type": r.claim_type,
        "entity_key": r.entity_key,
        "content": r.content,
        "confidence": r.confidence,
        "evidence_ids": r.evidence_ids_list(),
        "state": r.state,
        "memory_level": r.memory_level,
        "access_count": r.access_count,
        "last_accessed_at": r.last_accessed_at,
        "expires_at": r.expires_at,
        "promoted_from": r.promoted_from,
        "created_at": r.created_at,
        "superseded_by": r.superseded_by,
        "metadata": r.metadata_dict(),
    }
    if include_spans:
        meta = r.metadata_dict()
        if "span_start" in meta:
            d["span_start"] = meta["span_start"]
        if "span_end" in meta:
            d["span_end"] = meta["span_end"]
    return d


@claim_app.command("list")
def list_claims(
    db: str | None = DB_OPTION,
    limit: int = typer.Option(50, "--limit"),
    state: str | None = typer.Option(None, "--state"),
    claim_type: str | None = typer.Option(None, "--type"),
    memory_level: str | None = typer.Option(None, "--memory-level"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter claims created on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter claims created on or before this ISO date.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """List claims from the database.

    Filter by state, type, memory level, or time window.
    """
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)

        if since or until:
            rows = store.search(
                state=state,
                claim_type=claim_type,
                memory_level=memory_level,
                since=since,
                until=until,
                limit=limit,
            )
        else:
            rows = store.list_recent(limit=limit, state=state, memory_level=memory_level)
            # 按 claim_type 过滤
            if claim_type:
                rows = [r for r in rows if r.claim_type == claim_type]

        if json_output:
            for r in rows:
                d = _claim_to_dict(r)
                if len(d["content"]) > 200:
                    d["content"] = d["content"][:200] + "..."
                typer.echo(json_dumps(d))
            raise typer.Exit(code=0)

        typer.echo("ID\tTYPE\tSTATE\tLEVEL\tACCESS\tCONF\tCONTENT")
        for r in rows:
            content_preview = r.content[:50] + "..." if len(r.content) > 50 else r.content
            typer.echo(
                f"{r.id}\t{r.claim_type}\t{r.state}\t{r.memory_level}\t"
                f"{r.access_count}\t{r.confidence:.2f}\t{content_preview}"
            )


@claim_app.command("show")
def show_claim(
    claim_id: str = typer.Argument(...),
    db: str | None = DB_OPTION,
) -> None:
    """Show details of a specific claim."""
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)

        claim = store.get_by_id(claim_id)
        if not claim:
            not_found_exit("Claim", claim_id)
            return

        typer.echo(json_dumps(_claim_to_dict(claim), indent=2))


@claim_app.command("update-state")
@audited_command("claim", "update-state")
def update_claim_state(
    claim_id: str = typer.Argument(...),
    new_state: str = typer.Argument(...),
    db: str | None = DB_OPTION,
) -> None:
    """Update the state of a claim.

    Valid states: active, superseded, flagged, incorrect, outdated
    """
    valid_states = {"active", "superseded", "flagged", "incorrect", "outdated"}
    if new_state not in valid_states:
        typer.echo(f"Invalid state: {new_state}. Valid states: {valid_states}", err=True)
        raise typer.Exit(code=1)

    with open_session_scope(db) as session:
        store = ClaimStore(session)

        claim = store.get_by_id(claim_id)
        if not claim:
            not_found_exit("Claim", claim_id)

        store.update_state(claim_id, new_state)
        typer.echo(f"Updated claim {claim_id} state to {new_state}")


@claim_app.command("add")
@audited_command("claim", "add")
def add_claim(
    claim_type: str = typer.Option(
        ...,
        "--type",
        help="Claim type (preference, fact, identity, relation, etc.)",
    ),
    entity_key: str = typer.Option(
        ...,
        "--entity-key",
        help="Entity key (e.g. person:alice, user.preference.food)",
    ),
    content: str = typer.Option(..., "--content", help="Claim content"),
    evidence_id: str = typer.Option(
        ...,
        "--evidence-id",
        help="Evidence ID to link (Evidence-First)",
    ),
    confidence: float = typer.Option(0.9, "--confidence", min=0.0, max=1.0),
    db: str | None = DB_OPTION,
) -> None:
    """Manually add a new claim linked to an existing evidence."""
    from openeternal.core.memory import Claim, ClaimState
    from openeternal.infrastructure.db.evidence_store import EvidenceStore
    from openeternal.utils.ids import uuid7_str
    from openeternal.utils.time import utc_now_iso

    with open_session_scope(db) as session:
        # Verify evidence exists
        ev_store = EvidenceStore(session)
        ev = ev_store.get_by_id(evidence_id)
        if ev is None:
            typer.echo(f"Evidence not found: {evidence_id}", err=True)
            raise typer.Exit(code=1)

        now = utc_now_iso()
        claim = Claim(
            id=uuid7_str(),
            claim_type=claim_type,
            entity_key=entity_key,
            content=content,
            confidence=confidence,
            evidence_ids=(evidence_id,),
            state=ClaimState.ACTIVE,
            created_at=now,
            metadata_json={"source": "cli:manual"},
        )
        ClaimStore(session).insert(claim)
        typer.echo(f"Created claim {claim.id}")
        typer.echo(f"  type={claim.claim_type}")
        typer.echo(f"  entity_key={claim.entity_key}")
        typer.echo(f"  content={claim.content}")
        typer.echo(f"  confidence={claim.confidence}")
        typer.echo(f"  evidence_ids={claim.evidence_ids}")


@claim_app.command("export")
def export_claims(
    db: str | None = DB_OPTION,
    out: str = typer.Option(..., "--out"),
    state: str | None = typer.Option(None, "--state"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter claims created on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter claims created on or before this ISO date.",
    ),
) -> None:
    """Export claims to JSON/JSONL file.

    Output includes full metadata with span information if available.
    """
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)

        out_path = Path(out)
        if since or until:
            rows = store.search(
                state=state,
                since=since,
                until=until,
                limit=1_000_000,
            )
        else:
            rows = list(store.iter_all())
            if state:
                rows = [r for r in rows if r.state == state]

        dicts = [_claim_to_dict(r, include_spans=True) for r in rows]
        is_jsonl = out_path.suffix.lower() == ".jsonl"
        is_json = out_path.suffix.lower() == ".json"

        if is_jsonl or is_json:
            export_to_file(out_path, dicts, json_lines=is_jsonl)
        else:
            raise typer.BadParameter("--out must end with .jsonl or .json")


@claim_app.command("dedup")
@audited_command("claim", "dedup")
def dedup_claims(
    name: str = typer.Option(..., "--name", help="Person entity_key or name"),
    threshold: float = typer.Option(0.8, "--threshold", min=0.0, max=1.0),
    dry_run: bool = typer.Option(True, "--dry-run/--execute"),
    db: str | None = DB_OPTION,
) -> None:
    """Find and merge duplicate claims for a person.

    Uses Jaccard similarity on normalized content tokens.
    Default is dry-run mode; use --execute to apply changes.
    """
    with open_session_scope(db, readonly=dry_run) as session:
        store = ClaimStore(session)

        # Resolve person key
        entity_key = name if name.startswith("person:") else f"person:{name}"

        groups = store.find_similar_claims(
            entity_key=entity_key,
            threshold=threshold,
        )

        if not groups:
            typer.echo(f"No duplicate claims found for {entity_key}")
            raise typer.Exit(code=0)

        total_merged = 0
        for group in groups:
            result = store.merge_duplicate_claims(group, dry_run=dry_run)
            total_merged += len(result["merged_ids"])
            mode = "DRY-RUN" if dry_run else "EXECUTED"
            typer.echo(
                json_dumps(
                    {
                        "mode": mode,
                        "primary_id": result["primary_id"],
                        "primary_content": result["primary_content"][:80],
                        "merged_ids": result["merged_ids"],
                        "evidence_count": result["evidence_count"],
                    },
                    indent=2,
                )
            )

        action = "would merge" if dry_run else "merged"
        typer.echo(f"\nFound {len(groups)} duplicate groups, {action} {total_merged} claims")


@claim_app.command("audit")
@audited_command("claim", "audit")
def claim_audit(
    db: str | None = DB_OPTION,
    limit: int = typer.Option(100, "--limit", help="Max orphan claims to show"),
    fix_orphans: bool = typer.Option(
        False, "--fix-orphans", help="Auto-create person rows for orphan claims"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be fixed without writing"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Check for orphan claims (person:* entity_key with no matching person row)."""
    readonly = not fix_orphans or dry_run
    with open_session_scope(db, readonly=readonly) as session:
        store = ClaimStore(session)
        orphans = store.find_orphan_claims(limit=limit)
        if fix_orphans:
            fixes = store.fix_orphan_persons(dry_run=dry_run)
            if json_output:
                typer.echo(
                    json_dumps(
                        {"orphan_claims": orphans, "fixes": fixes, "dry_run": dry_run},
                    )
                )
            else:
                mode = "DRY-RUN" if dry_run else "EXECUTED"
                if not fixes:
                    typer.echo("No orphan claims to fix.")
                else:
                    typer.echo(f"[{mode}] Fixed {len(fixes)} orphan person keys:")
                    for f in fixes:
                        typer.echo(f"  {f['entity_key']} -> display_name={f['display_name']}")
        else:
            if json_output:
                typer.echo(
                    json_dumps(
                        {"orphan_claims": orphans, "count": len(orphans)},
                    )
                )
            else:
                if not orphans:
                    typer.echo("No orphan claims found.")
                else:
                    typer.echo(f"Found {len(orphans)} orphan claims:")
                    for o in orphans:
                        preview = o["content_preview"]
                        typer.echo(
                            f"  {o['claim_id']} | {o['entity_key']} | {o['claim_type']} | {preview}"
                        )


@claim_app.command("stats")
@audited_command("claim", "stats")
def claim_stats(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show aggregate claim statistics."""
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        stats = store.claim_stats()
        if json_output:
            typer.echo(json_dumps(stats, indent=2))
        else:
            typer.echo(f"Total claims: {stats['total']}")
            typer.echo("\nBy state:")
            for state, count in sorted(stats["by_state"].items()):
                typer.echo(f"  {state}: {count}")
            typer.echo("\nBy namespace:")
            for ns, count in sorted(stats["by_namespace"].items()):
                typer.echo(f"  {ns}: {count}")
            typer.echo("\nBy claim type:")
            for ct, count in sorted(stats["by_claim_type"].items()):
                typer.echo(f"  {ct}: {count}")
            top = stats["top_entity_keys"]
            if top:
                typer.echo("\nTop entity keys (active):")
                for entry in top:
                    typer.echo(f"  {entry['entity_key']}: {entry['count']}")
            conf = stats.get("confidence_distribution", {})
            if conf and any(v > 0 for v in conf.values()):
                typer.echo("\nConfidence distribution:")
                typer.echo(f"  high (>=0.7): {conf.get('high', 0)}")
                typer.echo(f"  medium (0.4-0.7): {conf.get('medium', 0)}")
                typer.echo(f"  low (<0.4): {conf.get('low', 0)}")
            levels = stats.get("by_memory_level", {})
            if levels:
                typer.echo("\nBy memory level:")
                for level, count in sorted(levels.items()):
                    typer.echo(f"  {level}: {count}")


@claim_app.command("search")
@audited_command("claim", "search")
def claim_search(
    query: str = typer.Option(..., "--query", "-q", help="Content keyword to search"),
    db: str | None = DB_OPTION,
    entity_key: str | None = typer.Option(None, "--entity-key", help="Filter by entity_key"),
    claim_type: str | None = typer.Option(None, "--claim-type", help="Filter by claim_type"),
    state: str | None = typer.Option(None, "--state", help="Filter by state"),
    limit: int = typer.Option(20, "--limit"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Search claims by content keyword."""
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        claims = store.search_claims(
            query,
            entity_key=entity_key,
            claim_type=claim_type,
            state=state,
            limit=limit,
        )
        if json_output:
            rows = [
                {
                    "id": c.id,
                    "entity_key": c.entity_key,
                    "claim_type": c.claim_type,
                    "content": c.content,
                    "state": c.state,
                    "confidence": c.confidence,
                    "created_at": c.created_at,
                }
                for c in claims
            ]
            typer.echo(json_dumps(rows, indent=2))
        else:
            if not claims:
                typer.echo(f"No claims found matching '{query}'.")
            else:
                for c in claims:
                    typer.echo(f"  {c.id} | {c.entity_key} | {c.claim_type} | {c.content[:80]}")


@claim_app.command("review-flags")
def review_flags(
    db: str | None = DB_OPTION,
    min_confidence: float = typer.Option(
        0.2, "--min-confidence", help="Claims below this confidence are auto-superseded."
    ),
    reason: str | None = typer.Option(
        None,
        "--reason",
        help=(
            "Filter by flag reason (pii, speculative_identity, conflict,"
            " injection, generic_placeholder, unknown)."
        ),
    ),
    dismiss_reason: str | None = typer.Option(
        None, "--dismiss-reason", help="Batch-dismiss flagged claims by reason to active state."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be changed without modifying the database."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Review and clean up flagged claims.

    Shows a summary of flagged claims grouped by flag reason. Use --dismiss-reason
    to batch-dismiss claims by reason category. Use --dry-run to preview.
    """
    with open_session_scope(db) as session:
        store = ClaimStore(session)

        # Show summary
        summary = store.flagged_summary()

        # Dismiss by reason if requested
        dismiss_result: dict[str, Any] | None = None
        if dismiss_reason:
            dismiss_result = store.dismiss_by_reason(
                dismiss_reason,
                dry_run=dry_run,
            )

        if json_output:
            # Legacy confidence-based cleanup for backward compat
            cleanup_result = store.cleanup_flagged_claims(
                min_confidence=min_confidence,
                dry_run=dry_run,
            )
            output: dict[str, Any] = {"summary": summary, "cleanup": cleanup_result}
            if dismiss_result:
                output["dismiss"] = dismiss_result
            typer.echo(json_dumps(output, indent=2))
        else:
            total = summary["total_flagged"]
            dist = summary["confidence_distribution"]
            typer.echo(f"Flagged claims: {total}")
            typer.echo(f"  confidence < 0.2 (low):  {dist['low']}")
            typer.echo(f"  confidence 0.2-0.5 (mid): {dist['mid']}")
            typer.echo(f"  confidence >= 0.5 (high): {dist['high']}")
            if summary["by_claim_type"]:
                typer.echo("  by type:")
                for ct, count in sorted(summary["by_claim_type"].items(), key=lambda x: -x[1]):
                    typer.echo(f"    {ct}: {count}")
            if summary.get("by_reason"):
                typer.echo("  by reason:")
                for r, count in sorted(summary["by_reason"].items(), key=lambda x: -x[1]):
                    typer.echo(f"    {r}: {count}")

            # Dismiss by reason result
            if dismiss_result:
                matched = dismiss_result["matched"]
                if dry_run:
                    typer.echo(
                        f"\n[dry-run] Would dismiss {matched} claims (reason: {dismiss_reason})"
                    )
                else:
                    typer.echo(f"\nDismissed {matched} claims to active (reason: {dismiss_reason})")
            elif total > 0 and not reason:
                # Legacy confidence-based cleanup
                cleanup_result = store.cleanup_flagged_claims(
                    min_confidence=min_confidence,
                    dry_run=dry_run,
                )
                superseded = cleanup_result["superseded"]
                if dry_run:
                    typer.echo(
                        f"\n[dry-run] Would supersede {superseded} claims "
                        f"(confidence < {min_confidence})"
                    )
                else:
                    typer.echo(f"\nSuperseded {superseded} claims (confidence < {min_confidence})")
            elif total == 0:
                typer.echo("\nNo flagged claims to clean up.")
