"""Graph CLI commands for claim relations"""

from __future__ import annotations

from enum import Enum

import typer

from openeternal.cli.utils import DB_OPTION, JSON_OPTION, emit_json, open_session_scope
from openeternal.infrastructure.db.graph_store import (
    ClaimRelationWriteRejected,
    GraphStore,
    RelationType,
)
from openeternal.utils.audit import audited_command
from openeternal.utils.ids import generate_relation_id
from openeternal.utils.time import utc_now_iso

graph_app = typer.Typer(
    add_completion=False,
    invoke_without_command=True,
    help="Claim graph operations: link, neighbors, paths, conflicts, stats, prune.",
)


class DirectionChoice(str, Enum):
    OUT = "out"
    IN = "in"
    BOTH = "both"


def _parse_evidence_ids(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


@graph_app.callback(invoke_without_command=True)
def graph_main(ctx: typer.Context) -> None:
    """Claim Graph operations (implies/contradicts/related)"""
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


@graph_app.command("add")
@graph_app.command("link")
@audited_command("graph", "link")
def graph_link(
    source: str = typer.Option(..., "--source", "--from-claim-id", help="Source claim ID"),
    target: str = typer.Option(..., "--target", "--to-claim-id", help="Target claim ID"),
    relation: RelationType = typer.Option(
        ...,
        "--relation",
        help="Relation type: IMPLIES|CONTRADICTS|RELATED_TO",
    ),
    confidence: float = typer.Option(0.5, "--confidence", min=0.0, max=1.0),
    evidence: str | None = typer.Option(
        None,
        "--evidence",
        help="Comma-separated evidence IDs",
    ),
    db: str | None = DB_OPTION,
) -> None:
    """Link two claims with a graph relation"""
    with open_session_scope(db) as session:
        store = GraphStore(session)

        now = utc_now_iso()
        try:
            write_result = store.add_relation(
                relation_id=generate_relation_id(),
                source_claim_id=source,
                target_claim_id=target,
                relation_type=relation.value,
                confidence=confidence,
                evidence_ids=_parse_evidence_ids(evidence),
                inferred_by="user",
                created_at=now,
                updated_at=now,
            )
        except Exception as exc:  # pragma: no cover - defensive path
            emit_json(
                {
                    "error": "failed to add relation",
                    "reason": "write_error",
                    "message": str(exc),
                }
            )
            raise typer.Exit(code=1) from None
        if isinstance(write_result, ClaimRelationWriteRejected):
            emit_json(
                {
                    "error": "failed to add relation",
                    "reason": write_result.reason,
                    "message": write_result.message,
                }
            )
            raise typer.Exit(code=1)

        emit_json(
            {
                "id": write_result.relation.id,
                "created": write_result.created,
                "updated": write_result.updated,
                "relation": write_result.relation.to_dict(),
            }
        )


@graph_app.command("neighbors")
def graph_neighbors(
    claim_id: str = typer.Option(..., "--claim-id"),
    relation: RelationType | None = typer.Option(
        None,
        "--relation",
        help="Filter by relation type",
    ),
    direction: DirectionChoice = typer.Option(
        DirectionChoice.BOTH,
        "--direction",
        help="out | in | both",
    ),
    depth: int = typer.Option(1, "--depth", min=1, help="Traversal depth"),
    db: str | None = DB_OPTION,
    json_output: bool = typer.Option(
        False, "--json/--no-json", help="Output as JSON or plain text (default)."
    ),
) -> None:
    """Get neighbors of a claim"""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)

        neighbors = store.get_neighbors(
            claim_id,
            relation_type=relation.value if relation else None,
            direction=direction.value,
            depth=depth,
        )

        if json_output:
            emit_json(
                {
                    "claim_id": claim_id,
                    "relation": relation.value if relation else None,
                    "direction": direction.value,
                    "depth": depth,
                    "count": len(neighbors),
                    "relations": [n.to_dict() for n in neighbors],
                }
            )
        else:
            typer.echo(f"Neighbors of {claim_id} (depth={depth}, direction={direction.value}):")
            if not neighbors:
                typer.echo("  (none)")
            for n in neighbors:
                d = n.to_dict()
                typer.echo(
                    f"  {d.get('relation_id', '?')}\t{d.get('relation_type', '?')}\t"
                    f"{d.get('source_claim_id', '?')} -> {d.get('target_claim_id', '?')}\t"
                    f"conf={d.get('confidence', 0):.2f}"
                )


@graph_app.command("conflicts")
def graph_conflicts(
    claim_id: str = typer.Option(..., "--claim-id"),
    depth: int = typer.Option(1, "--depth", min=1, help="Traversal depth"),
    db: str | None = DB_OPTION,
) -> None:
    """Detect CONTRADICTS relations for a claim"""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)

        conflicts = store.detect_conflicts(claim_id, depth=depth)

        emit_json(
            {
                "claim_id": claim_id,
                "depth": depth,
                "conflict_count": len(conflicts),
                "conflicts": [c.to_dict() for c in conflicts],
            }
        )


@graph_app.command("explain")
def graph_explain(
    claim_id: str = typer.Option(..., "--claim-id"),
    relation: RelationType | None = typer.Option(
        None,
        "--relation",
        help="Filter by relation type",
    ),
    direction: DirectionChoice = typer.Option(
        DirectionChoice.BOTH,
        "--direction",
        help="out | in | both",
    ),
    depth: int = typer.Option(1, "--depth", min=1, help="Traversal depth"),
    db: str | None = DB_OPTION,
) -> None:
    """Explain stored graph relations around a claim"""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)
        explanations = store.explain_neighbors(
            claim_id,
            relation_type=relation.value if relation else None,
            direction=direction.value,
            depth=depth,
        )
        emit_json(
            {
                "claim_id": claim_id,
                "relation": relation.value if relation else None,
                "direction": direction.value,
                "depth": depth,
                "count": len(explanations),
                "explanations": explanations,
            }
        )


@graph_app.command("explain-conflicts")
def graph_explain_conflicts(
    claim_id: str = typer.Option(..., "--claim-id"),
    depth: int = typer.Option(1, "--depth", min=1, help="Traversal depth"),
    db: str | None = DB_OPTION,
) -> None:
    """Explain stored conflict relations around a claim"""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)
        explanations = store.explain_conflicts(claim_id, depth=depth)
        groups = store.summarize_conflict_explanations(claim_id, explanations)
        emit_json(
            {
                "claim_id": claim_id,
                "depth": depth,
                "conflict_count": len(explanations),
                "conflict_group_count": len(groups),
                "conflict_groups": groups,
                "conflicts": explanations,
            }
        )


@graph_app.command("paths")
def graph_paths(
    source: str = typer.Option(..., "--source", "--from-claim-id", help="Source claim ID"),
    target: str = typer.Option(..., "--target", "--to-claim-id", help="Target claim ID"),
    depth: int = typer.Option(3, "--depth", min=1, help="Maximum traversal depth"),
    max_paths: int = typer.Option(5, "--max-paths", min=1, help="Maximum number of paths"),
    db: str | None = DB_OPTION,
) -> None:
    """Explain graph paths between two claims"""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)
        paths = store.explain_paths(
            source,
            target,
            max_depth=depth,
            max_paths=max_paths,
        )
        emit_json(
            {
                "source_claim_id": source,
                "target_claim_id": target,
                "depth": depth,
                "max_paths": max_paths,
                "path_count": len(paths),
                "paths": paths,
            }
        )


@graph_app.command("audit")
def graph_audit(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show relation quality statistics."""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)
        stats = store.relation_stats()
        if json_output:
            emit_json(stats)
        else:
            typer.echo(f"Total relations: {stats['total']}")
            if stats["by_type"]:
                typer.echo("By type:")
                for rtype, count in sorted(stats["by_type"].items()):
                    typer.echo(f"  {rtype}: {count}")
            if stats["by_inferred_by"]:
                typer.echo("By inferred_by:")
                for inferred, count in sorted(stats["by_inferred_by"].items()):
                    typer.echo(f"  {inferred}: {count}")
            if stats["confidence_distribution"]:
                typer.echo("Confidence distribution:")
                for conf, count in sorted(stats["confidence_distribution"].items()):
                    typer.echo(f"  {conf}: {count}")
            if stats["low_confidence_count"]:
                typer.echo(f"Low confidence (<0.5): {stats['low_confidence_count']}")


@graph_app.command("stats")
@audited_command("graph", "stats")
def graph_stats(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show overall graph statistics: claim count, relation count, coverage, top claims."""
    with open_session_scope(db, readonly=True) as session:
        store = GraphStore(session)
        stats = store.graph_overview_stats()
        if json_output:
            emit_json(stats)
        else:
            typer.echo(f"Active claims: {stats['total_active_claims']}")
            typer.echo(f"Total relations: {stats['total_relations']}")
            typer.echo(
                f"Claims with relations: {stats['claims_with_relations']} "
                f"({stats['coverage_pct']}% coverage)"
            )
            if stats["top_connected_claims"]:
                typer.echo("Top connected claims:")
                for item in stats["top_connected_claims"]:
                    ek = f" [{item['entity_key']}]" if item.get("entity_key") else ""
                    typer.echo(f"  {item['claim_id']}: {item['relation_count']} relations{ek}")
                    typer.echo(f"    {item['content']}")


@graph_app.command("prune")
@audited_command("graph", "prune")
def graph_prune(
    min_confidence: float = typer.Option(0.70, "--min-confidence", help="Min confidence to keep"),
    relation_type: str | None = typer.Option(None, "--relation-type", help="Filter by type"),
    dry_run: bool = typer.Option(True, "--dry-run/--execute", help="Dry run (default) or execute"),
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Prune low-confidence relations from the graph."""
    with open_session_scope(db, readonly=dry_run) as session:
        store = GraphStore(session)
        result = store.prune_low_confidence_relations(
            min_confidence,
            relation_type=relation_type,
            dry_run=dry_run,
        )
        if json_output:
            emit_json(result)
        else:
            action = "Would prune" if dry_run else "Pruned"
            count = result["pruned_count"]
            typer.echo(f"{action} {count} relations (confidence < {min_confidence})")
            typer.echo(f"Remaining: {result['remaining_count']}")
            if dry_run and result["pruned_count"] > 0:
                typer.echo("Run with --execute to apply.")
