from __future__ import annotations

import asyncio
from collections import Counter
from datetime import date, timedelta
from typing import Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from openeternal.cli.utils import DB_OPTION, open_session_scope
from openeternal.core.recall.person_card import PersonCard, PersonCardService
from openeternal.core.recall.person_card_graph import (
    PersonCardGraphBuilder,
    person_card_to_dict,
    person_card_to_markdown,
)
from openeternal.core.recall.summarizer import RecallSummarizer
from openeternal.infrastructure.config import load_llm_config
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.llm.cache import LLMResponseCache
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider
from openeternal.infrastructure.paths import get_data_dir
from openeternal.interfaces.errors import ServiceError
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps
from openeternal.utils.time import parse_iso_utc

recall_app = typer.Typer(
    add_completion=False,
    help=(
        "Build evidence-backed person recall views, with partial support for"
        " topic/time-period review, person-centric summary, timeline organization,"
        " and read-only category suggestions."
    ),
)

console = Console()

# ---------------------------------------------------------------------------
# Rich output helpers
# ---------------------------------------------------------------------------

# Claim type -> style for terminal color coding
_CLAIM_TYPE_STYLE: dict[str, str] = {
    "event": "cyan",
    "preference": "magenta",
    "opinion": "yellow",
    "relation": "green",
    "identity": "blue",
    "boundary": "red",
}


def _resolve_person_key(name: str, session: Any) -> str | None:
    """Resolve a person name to person_key using the identity store."""
    identity_store = IdentityStore(session)
    alias_map = identity_store.list_alias_map()

    from openeternal.core.recall.person_card import resolve_person_key

    return resolve_person_key(name, alias_map=alias_map)


def _parse_level_budgets(raw: str | None) -> dict[str, float] | None:
    if not raw:
        return None
    budgets: dict[str, float] = {}
    for part in raw.split(","):
        part = part.strip()
        if ":" not in part:
            continue
        key, val = part.split(":", 1)
        budgets[key.strip()] = float(val.strip())
    return budgets or None


def _build_quick_payload(card: PersonCard) -> dict[str, Any]:
    """Build a minimal JSON payload for --quick mode."""
    top_claims = [
        {
            "content": c.get("content", ""),
            "claim_type": c.get("claim_type", ""),
            "confidence": c.get("confidence", 0),
        }
        for c in (card.claims or [])[:5]
    ]
    return {
        "person_key": card.person_key,
        "display_name": card.display_name,
        "aliases": card.aliases,
        "claim_count": card.claim_count,
        "evidence_count": card.evidence_count,
        "top_claims": top_claims,
    }


def _render_markdown_header(title: str, metadata_lines: list[str]) -> list[str]:
    """Render a markdown section header with title and metadata lines."""
    lines: list[str] = []
    lines.append(f"# {title}")
    lines.extend(metadata_lines)
    lines.append("")
    return lines


def _render_answer_contract(ac: dict) -> list[str]:
    """Render the Answer Contract subsection from a dict."""
    lines: list[str] = []
    lines.append("## Answer Contract")
    lines.append(f"- **Mode**: `{ac.get('mode', '?')}`")
    if ac.get("reason_codes"):
        lines.append(f"- **Reason Codes**: {', '.join(ac['reason_codes'])}")
    if ac.get("conflict_detected"):
        lines.append("- **Conflict Detected**: yes")
    lines.append("")
    return lines


def _render_relation_links(links: list[dict], relation_type: str) -> list[str]:
    """Render a list of causal relation links as markdown bullets."""
    rendered: list[str] = []
    for link in links:
        conf = link.get("confidence", 0)
        src = link.get("source_claim_id", link.get("source", "?"))
        tgt = link.get("target_claim_id", link.get("target", "?"))
        rendered.append(f"- {relation_type}: {src} -> {tgt} (confidence: {conf:.2f})")
    return rendered


@recall_app.command("person")
@audited_command("recall", "person")
def recall_person(
    name: str = typer.Option(..., "--name"),
    db: str | None = DB_OPTION,
    quick: bool = typer.Option(
        False,
        "--quick",
        help="Quick mode: show only essentials (name, claim count, top claims)",
    ),
    limit_evidence: int = typer.Option(50, "--limit-evidence", min=1),
    limit_claims: int = typer.Option(50, "--limit-claims", min=1),
    session_id: str | None = typer.Option(None, "--session-id"),
    user_id: str | None = typer.Option(None, "--user-id"),
    limit_session_memories: int = typer.Option(10, "--limit-session-memories"),
    suggest_categories: bool = typer.Option(
        False,
        "--suggest-categories/--no-suggest-categories",
    ),
    include_timeline: bool = typer.Option(False, "--timeline/--no-timeline"),
    timeline_granularity: str = typer.Option("day", "--timeline-granularity"),
    timeline_bucket_limit: int = typer.Option(10, "--timeline-limit", min=1),
    include_session: bool = typer.Option(False, "--include-session/--no-include-session"),
    include_working: bool = typer.Option(True, "--include-working/--no-include-working"),
    include_long_term: bool = typer.Option(True, "--include-long-term/--no-include-long-term"),
    graph_depth: int = typer.Option(1, "--graph-depth", min=1),
    track_access: bool = typer.Option(False, "--track-access/--no-track-access"),
    show_scores: bool = typer.Option(False, "--show-scores"),
    show_memory_audit: bool = typer.Option(False, "--show-memory-audit"),
    with_graph: bool = typer.Option(False, "--graph"),
    period_summary: bool = typer.Option(False, "--period-summary/--no-period-summary"),
    since: str | None = typer.Option(None, "--since", help="Period start (ISO date)"),
    until: str | None = typer.Option(None, "--until", help="Period end (ISO date)"),
    min_confidence: float | None = typer.Option(
        None,
        "--min-confidence",
        min=0.0,
        max=1.0,
        help="Minimum confidence threshold (0.0-1.0)",
    ),
    claim_type: str | None = typer.Option(
        None,
        "--claim-type",
        help="Filter by claim type (e.g. fact, preference, event)",
    ),
    level_budgets_raw: str | None = typer.Option(
        None,
        "--level-budgets",
        help="Per-level budget ratios, e.g. 'long_term:0.4,working:0.4,session:0.2'",
    ),
    limit_neighbor_claims: int = typer.Option(
        0,
        "--limit-neighbor-claims",
        min=0,
        help="Max 1-hop graph neighbor claims to append (0 = disabled)",
    ),
    output_format: str = typer.Option("json", "--format"),
) -> None:
    """Build a person recall card (JSON or Markdown with --graph).

    Quick start:
        openeternal recall person --name mother            # JSON essentials
        openeternal recall person --name mother --quick    # minimal output
        openeternal recall person --name mother --format summary  # LLM summary

    Current query coverage:
    - C find a person/topic: first-class via person-centric recall
    - D get a summary/timeline/category suggestion: supported for a person-centric recall card
    - B review a time period: partial, via returned evidence timestamps and provenance

    Recall is memory-aware by default:
    - filters claims by enabled memory levels
    - updates access stats for returned claims
    - may auto-promote claims when thresholds are met
    - can include session memory when `--include-session` and `--session-id` are provided

    person_key is resolved via the person_alias table.
    Evidence-person binding is read from Evidence.metadata_json.people.

    Use --graph to include Claim Graph relationships.
    Use --format markdown with --graph for readable output.
    Use --suggest-categories for a read-only, evidence-backed category suggestion block.
    Use --period-summary for an evidence-backed period summary with source references.
    """

    if timeline_granularity not in {"day", "month"}:
        raise typer.BadParameter("--timeline-granularity must be one of: day, month")
    if with_graph and show_memory_audit:
        raise typer.BadParameter("--show-memory-audit is currently only supported without --graph")
    if output_format not in {"json", "summary", "markdown"}:
        raise typer.BadParameter("--format must be one of: json, summary, markdown")
    if not with_graph and not period_summary and output_format == "markdown":
        raise typer.BadParameter("--format markdown requires --graph or --period-summary")
    if period_summary and with_graph:
        raise typer.BadParameter("--period-summary cannot be combined with --graph")
    if output_format == "summary" and (with_graph or period_summary):
        raise typer.BadParameter(
            "--format summary cannot be combined with --graph or --period-summary"
        )

    # --quick overrides: minimal flags, force JSON, skip heavy features
    if quick:
        limit_claims = min(limit_claims, 10)
        limit_evidence = min(limit_evidence, 5)
        suggest_categories = False
        include_timeline = False
        include_session = False
        show_scores = False
        show_memory_audit = False
        track_access = False
        with_graph = False
        period_summary = False
        output_format = "json"

    level_budgets = _parse_level_budgets(level_budgets_raw)
    with open_session_scope(db, readonly=period_summary or not track_access) as session:
        if period_summary:
            svc = PersonCardService.from_session_for_person(
                session=session,
                name=name,
                min_confidence=min_confidence,
                claim_type=claim_type,
            )
            try:
                summary = svc.build_period_summary(
                    name=name,
                    since=since,
                    until=until,
                    limit_claims=limit_claims,
                )
            except (ValueError, ServiceError) as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1) from exc
            if output_format == "markdown":
                typer.echo(_format_period_summary_markdown(summary))
            else:
                typer.echo(json_dumps(summary, indent=2))
        elif with_graph:
            builder = PersonCardGraphBuilder(session)
            try:
                card = builder.build(
                    name,
                    limit_evidence=limit_evidence,
                    limit_claims=limit_claims,
                    include_category_suggestions=suggest_categories,
                    include_timeline=include_timeline,
                    timeline_granularity=timeline_granularity,
                    timeline_bucket_limit=timeline_bucket_limit,
                    include_graph=True,
                    graph_depth=graph_depth,
                    include_session=include_session,
                    include_working=include_working,
                    include_long_term=include_long_term,
                    track_access=track_access,
                    session_id=session_id,
                    user_id=user_id,
                    limit_session_memories=limit_session_memories,
                    show_scores=show_scores,
                    min_confidence=min_confidence,
                    claim_type=claim_type,
                    level_budgets=level_budgets,
                    limit_neighbor_claims=limit_neighbor_claims,
                )
                if output_format == "markdown":
                    output = person_card_to_markdown(card)
                else:
                    output = json_dumps(
                        person_card_to_dict(card), indent=2,
                    )
            except (ValueError, ServiceError) as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1) from exc
            except Exception as exc:
                typer.echo(f"Error building recall view: {exc}", err=True)
                raise typer.Exit(code=1) from exc

            typer.echo(output)
        else:
            try:
                svc = PersonCardService.from_session_for_person(
                    session=session,
                    name=name,
                    min_confidence=min_confidence,
                    claim_type=claim_type,
                )
                base_card = svc.build_person_card(
                    name=name,
                    limit_evidence=limit_evidence,
                    limit_claims=limit_claims,
                    show_scores=show_scores,
                    include_category_suggestions=suggest_categories,
                    include_timeline=include_timeline,
                    timeline_granularity=timeline_granularity,
                    timeline_bucket_limit=timeline_bucket_limit,
                    include_session=include_session,
                    include_working=include_working,
                    include_long_term=include_long_term,
                    track_access=track_access,
                    session_id=session_id,
                    user_id=user_id,
                    limit_session_memories=limit_session_memories,
                    include_memory_audit=show_memory_audit,
                    level_budgets=level_budgets,
                    limit_neighbor_claims=limit_neighbor_claims,
                )
            except (ValueError, ServiceError) as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1) from exc
            except Exception as exc:
                typer.echo(f"Error building recall view: {exc}", err=True)
                raise typer.Exit(code=1) from exc

            if quick:
                quick_payload = _build_quick_payload(base_card)
                typer.echo(json_dumps(quick_payload, indent=2))
            elif output_format == "summary":
                summary_text = _generate_summary(base_card.to_dict())
                typer.echo(summary_text)
            else:
                typer.echo(json_dumps(base_card.to_dict(), indent=2))


# ---------------------------------------------------------------------------
# recall person stats
# ---------------------------------------------------------------------------


@recall_app.command("person-stats")
@audited_command("recall", "person-stats")
def recall_person_stats(
    name: str = typer.Option(..., "--name"),
    db: str | None = DB_OPTION,
    output_format: str = typer.Option("rich", "--format", help="Output format: rich, json"),
) -> None:
    """Show statistics for a person's claims, evidence, and memory distribution.

    Displays total claims, claims by type and memory level, top entity_keys,
    evidence count and coverage.

    Quick start:
        openeternal recall person-stats --name mother
        openeternal recall person-stats --name mother --format json
    """
    with open_session_scope(db, readonly=True) as session:
        person_key = _resolve_person_key(name, session)
        if person_key is None:
            typer.echo(f"Error: person '{name}' not found.", err=True)
            raise typer.Exit(code=1)

        # Gather all claims for this person
        claim_store = ClaimStore(session)
        evidence_store = EvidenceStore(session)

        evidence_rows = evidence_store.list_for_person(person_key=person_key)
        evidence_ids = {str(row.id) for row in evidence_rows}
        claim_rows = claim_store.list_for_person_recall(
            person_key=person_key,
            evidence_ids=evidence_ids,
        )

        # Build stats
        total_claims = len(claim_rows)
        total_evidence = len(evidence_rows)

        # Claims by type
        type_counter: Counter[str] = Counter()
        for row in claim_rows:
            ct = str(getattr(row, "claim_type", "") or "unknown")
            type_counter[ct] += 1

        # Claims by memory level
        level_counter: Counter[str] = Counter()
        for row in claim_rows:
            ml = str(getattr(row, "memory_level", "") or "unknown")
            level_counter[ml] += 1

        # Top entity_keys
        ek_counter: Counter[str] = Counter()
        for row in claim_rows:
            ek = str(getattr(row, "entity_key", "") or "")
            ek_counter[ek] += 1
        top_entity_keys = ek_counter.most_common(5)

        # Evidence coverage: claims with at least one evidence vs total
        covered_claims = sum(
            1
            for row in claim_rows
            if bool(getattr(row, "evidence_ids", "") or "")
            and getattr(row, "evidence_ids", "[]") != "[]"
        )
        coverage_pct = (covered_claims / total_claims * 100) if total_claims > 0 else 0.0

        stats_data = {
            "person_key": person_key,
            "display_name": name,
            "total_claims": total_claims,
            "claims_by_type": dict(type_counter),
            "claims_by_level": dict(level_counter),
            "top_entity_keys": [{"entity_key": ek, "count": c} for ek, c in top_entity_keys],
            "evidence_count": total_evidence,
            "covered_claims": covered_claims,
            "evidence_coverage_pct": round(coverage_pct, 1),
        }

        if output_format == "json":
            typer.echo(json_dumps(stats_data, indent=2))
            return

        # Rich table output
        table = Table(
            title=f"Person Stats: {name} ({person_key})",
            show_header=True,
            header_style="bold cyan",
            border_style="dim",
        )
        table.add_column("Metric", style="bold", no_wrap=True)
        table.add_column("Value", justify="right")

        table.add_row("Total Claims", str(total_claims))
        table.add_row("Total Evidence", str(total_evidence))
        table.add_row(
            "Evidence Coverage",
            f"{covered_claims}/{total_claims} ({coverage_pct:.1f}%)",
        )

        console.print(table)

        # Claims by type sub-table
        if type_counter:
            type_table = Table(
                title="Claims by Type",
                show_header=True,
                header_style="bold magenta",
                border_style="dim",
            )
            type_table.add_column("Claim Type", style="bold")
            type_table.add_column("Count", justify="right")
            type_table.add_column("Bar", no_wrap=True)
            max_count = max(type_counter.values()) if type_counter else 1
            for ct, count in type_counter.most_common():
                bar_len = int(count / max_count * 20) if max_count > 0 else 0
                style = _CLAIM_TYPE_STYLE.get(ct, "white")
                type_table.add_row(ct, str(count), f"[{style}]{'█' * bar_len}[/{style}]")
            console.print(type_table)

        # Claims by level sub-table
        if level_counter:
            level_table = Table(
                title="Claims by Memory Level",
                show_header=True,
                header_style="bold green",
                border_style="dim",
            )
            level_table.add_column("Memory Level", style="bold")
            level_table.add_column("Count", justify="right")
            level_table.add_column("Bar", no_wrap=True)
            max_count = max(level_counter.values()) if level_counter else 1
            level_styles = {"session": "yellow", "working": "cyan", "long_term": "green"}
            for ml, count in level_counter.most_common():
                bar_len = int(count / max_count * 20) if max_count > 0 else 0
                style = level_styles.get(ml, "white")
                level_table.add_row(ml, str(count), f"[{style}]{'█' * bar_len}[/{style}]")
            console.print(level_table)

        # Top entity_keys sub-table
        if top_entity_keys:
            ek_table = Table(
                title="Top Entity Keys",
                show_header=True,
                header_style="bold yellow",
                border_style="dim",
            )
            ek_table.add_column("Entity Key")
            ek_table.add_column("Claims", justify="right")
            for ek, count in top_entity_keys:
                ek_table.add_row(ek, str(count))
            console.print(ek_table)


# ---------------------------------------------------------------------------
# recall person timeline
# ---------------------------------------------------------------------------


@recall_app.command("person-timeline")
@audited_command("recall", "person-timeline")
def recall_person_timeline(
    name: str = typer.Option(..., "--name"),
    db: str | None = DB_OPTION,
    limit: int = typer.Option(50, "--limit", min=1),
    output_format: str = typer.Option("rich", "--format", help="Output format: rich, json"),
) -> None:
    """Show a person's events grouped by date (today, yesterday, older).

    Each event shows timestamp, claim_type, and content preview.
    Color-coded by claim_type.

    Quick start:
        openeternal recall person-timeline --name mother
        openeternal recall person-timeline --name mother --format json
    """
    with open_session_scope(db, readonly=True) as session:
        person_key = _resolve_person_key(name, session)
        if person_key is None:
            typer.echo(f"Error: person '{name}' not found.", err=True)
            raise typer.Exit(code=1)

        claim_store = ClaimStore(session)
        evidence_store = EvidenceStore(session)

        evidence_rows = evidence_store.list_for_person(person_key=person_key)
        evidence_ids = {str(row.id) for row in evidence_rows}
        claim_rows = claim_store.list_for_person_recall(
            person_key=person_key,
            evidence_ids=evidence_ids,
        )

        # Collect events (claims with claim_type == "event" or with a created_at timestamp)
        events: list[dict[str, Any]] = []
        for row in claim_rows:
            created_at = str(getattr(row, "created_at", "") or "")
            if not created_at:
                continue
            ct = str(getattr(row, "claim_type", "") or "unknown")
            content = str(getattr(row, "content", "") or "")
            events.append(
                {
                    "timestamp": created_at,
                    "claim_type": ct,
                    "content": content[:120],
                    "entity_key": str(getattr(row, "entity_key", "") or ""),
                    "confidence": float(getattr(row, "confidence", 0) or 0),
                }
            )

        # Sort by timestamp descending
        events.sort(key=lambda e: e["timestamp"], reverse=True)
        events = events[:limit]

        # Group by date category
        today = date.today()
        yesterday = today - timedelta(days=1)

        grouped: dict[str, list[dict[str, Any]]] = {
            "Today": [],
            "Yesterday": [],
            "Older": [],
        }
        for ev in events:
            ts = ev["timestamp"][:10]  # extract YYYY-MM-DD
            try:
                ev_date = date.fromisoformat(ts)
            except ValueError:
                grouped["Older"].append(ev)
                continue
            if ev_date == today:
                grouped["Today"].append(ev)
            elif ev_date == yesterday:
                grouped["Yesterday"].append(ev)
            else:
                grouped["Older"].append(ev)

        timeline_data = {
            "person_key": person_key,
            "display_name": name,
            "total_events": len(events),
            "groups": {k: v for k, v in grouped.items() if v},
        }

        if output_format == "json":
            typer.echo(json_dumps(timeline_data, indent=2))
            return

        # Rich panel output
        lines: list[str] = []
        lines.append(f"[bold]Person Timeline: {name} ({person_key})[/bold]")
        lines.append(f"[dim]Total events: {len(events)}[/dim]")
        lines.append("")

        for group_name in ("Today", "Yesterday", "Older"):
            group_events = grouped[group_name]
            if not group_events:
                continue
            header = f"[bold underline]{group_name}[/bold underline]"
            lines.append(f"{header} ({len(group_events)} events)")
            for ev in group_events:
                ct = ev["claim_type"]
                style = _CLAIM_TYPE_STYLE.get(ct, "white")
                ts_short = ev["timestamp"][:19].replace("T", " ")
                lines.append(
                    f"  [{style}]{ct:12s}[/{style}]  [dim]{ts_short}[/dim]  {ev['content']}"
                )
            lines.append("")

        console.print(Panel("\n".join(lines), title="Timeline", border_style="cyan"))


# ---------------------------------------------------------------------------
# recall p  (alias for recall person)
# ---------------------------------------------------------------------------


@recall_app.command("p")
@audited_command("recall", "person")
def recall_p_alias(
    name: str = typer.Option(..., "--name"),
    db: str | None = DB_OPTION,
    quick: bool = typer.Option(False, "--quick"),
    limit_evidence: int = typer.Option(50, "--limit-evidence", min=1),
    limit_claims: int = typer.Option(50, "--limit-claims", min=1),
    session_id: str | None = typer.Option(None, "--session-id"),
    user_id: str | None = typer.Option(None, "--user-id"),
    limit_session_memories: int = typer.Option(10, "--limit-session-memories"),
    suggest_categories: bool = typer.Option(False, "--suggest-categories/--no-suggest-categories"),
    include_timeline: bool = typer.Option(False, "--timeline/--no-timeline"),
    timeline_granularity: str = typer.Option("day", "--timeline-granularity"),
    timeline_bucket_limit: int = typer.Option(10, "--timeline-limit", min=1),
    include_session: bool = typer.Option(False, "--include-session/--no-include-session"),
    include_working: bool = typer.Option(True, "--include-working/--no-include-working"),
    include_long_term: bool = typer.Option(True, "--include-long-term/--no-include-long-term"),
    graph_depth: int = typer.Option(1, "--graph-depth", min=1),
    track_access: bool = typer.Option(False, "--track-access/--no-track-access"),
    show_scores: bool = typer.Option(False, "--show-scores"),
    show_memory_audit: bool = typer.Option(False, "--show-memory-audit"),
    with_graph: bool = typer.Option(False, "--graph"),
    period_summary: bool = typer.Option(False, "--period-summary/--no-period-summary"),
    since: str | None = typer.Option(None, "--since"),
    until: str | None = typer.Option(None, "--until"),
    min_confidence: float | None = typer.Option(None, "--min-confidence", min=0.0, max=1.0),
    claim_type: str | None = typer.Option(None, "--claim-type"),
    level_budgets_raw: str | None = typer.Option(None, "--level-budgets"),
    limit_neighbor_claims: int = typer.Option(0, "--limit-neighbor-claims", min=0),
    output_format: str = typer.Option("json", "--format"),
) -> None:
    """Alias for 'recall person'. All flags are identical."""
    recall_person(
        name=name,
        db=db,
        quick=quick,
        limit_evidence=limit_evidence,
        limit_claims=limit_claims,
        session_id=session_id,
        user_id=user_id,
        limit_session_memories=limit_session_memories,
        suggest_categories=suggest_categories,
        include_timeline=include_timeline,
        timeline_granularity=timeline_granularity,
        timeline_bucket_limit=timeline_bucket_limit,
        include_session=include_session,
        include_working=include_working,
        include_long_term=include_long_term,
        graph_depth=graph_depth,
        track_access=track_access,
        show_scores=show_scores,
        show_memory_audit=show_memory_audit,
        with_graph=with_graph,
        period_summary=period_summary,
        since=since,
        until=until,
        min_confidence=min_confidence,
        claim_type=claim_type,
        level_budgets_raw=level_budgets_raw,
        limit_neighbor_claims=limit_neighbor_claims,
        output_format=output_format,
    )


def _generate_summary(card: dict) -> str:
    """Generate a natural language summary from PersonCard data using LLM."""
    try:
        cfg = load_llm_config()
    except Exception:
        typer.echo("Warning: LLM not configured, falling back to JSON output.", err=True)
        return json_dumps(card, indent=2)

    try:
        provider = LLMProvider(cfg.provider)
        gateway = LLMGateway(
            provider,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
        )
        cache_dir = get_data_dir() / "cache" / "llm"
        cache = LLMResponseCache(cache_dir, model=cfg.model)
        summarizer = RecallSummarizer(gateway, cache=cache)  # type: ignore[arg-type]

        return asyncio.run(summarizer.summarize(card))
    except Exception as exc:
        typer.echo(f"Warning: Summarization failed ({exc}), falling back to JSON.", err=True)
        return json_dumps(card, indent=2)


def _format_period_summary_markdown(summary: dict) -> str:
    """Render period summary as human-readable Markdown."""
    lines: list[str] = []
    lines.extend(
        _render_markdown_header(
            f"Period Summary: {summary.get('person_name', 'Unknown')}",
            [
                f"**Person Key**: `{summary.get('person_key', '')}`",
                (
                    f"**Period**: {summary.get('period_start', 'N/A')}"
                    f" — {summary.get('period_end', 'N/A')}"
                ),
                (
                    f"**Buckets**: {summary.get('bucket_count', 0)} | "
                    f"**Evidence**: {summary.get('evidence_count', 0)} | "
                    f"**Claims**: {summary.get('claim_count', 0)}"
                ),
            ],
        )
    )
    lines.extend(_render_answer_contract(summary.get("answer_contract", {})))

    # Claim highlights
    highlights = summary.get("claim_highlights", [])
    if highlights:
        lines.append("## Claim Highlights")
        for h in highlights:
            lines.append(f"- {h}")
        lines.append("")

    # Causal chains
    chains = summary.get("causal_chains", [])
    if chains:
        lines.append("## Causal Chains")
        for i, chain in enumerate(chains, 1):
            lines.append(f"### Chain {i}")
            lines.append(f"Claims: {' → '.join(chain)}")
        lines.append("")

    # Root cause claims
    root_causes = summary.get("root_cause_claims", [])
    if root_causes:
        lines.append("## Root Cause Claims")
        for cid in root_causes:
            lines.append(f"- `{cid}`")
        lines.append("")

    # Preference trends
    trends = summary.get("preference_trends", [])
    if trends:
        lines.append("## Preference Trends")
        for t in trends:
            lines.append(
                f"- **{t.get('trend_type', '?')}** — {t.get('topic', '?')} "
                f"(Δ{t.get('confidence_delta', 0):+.2f}, "
                f"{t.get('occurrence_count', 0)} occurrences)"
            )
        lines.append("")

    # Unresolved conflicts
    conflicts = summary.get("unresolved_conflicts", [])
    if conflicts:
        lines.append("## Unresolved Conflicts")
        for c in conflicts:
            lines.append(f"- `{c.get('claim_id', '?')}`: {c.get('content', '')}")
        lines.append("")

    # Causal links summary
    links = summary.get("causal_links", [])
    if links:
        lines.append(f"## Causal Links ({len(links)} total)")
        implies = [link for link in links if link.get("relation_type") == "IMPLIES"]
        contradicts = [link for link in links if link.get("relation_type") == "CONTRADICTS"]
        lines.extend(_render_relation_links(implies, "IMPLIES"))
        lines.extend(_render_relation_links(contradicts, "CONTRADICTS"))
        lines.append("")

    # Timeline
    timeline = summary.get("timeline", [])
    if timeline:
        lines.append("## Timeline")
        for bucket in timeline:
            b = bucket.get("bucket", "?")
            ec = len(bucket.get("evidence_ids", []))
            cc = len(bucket.get("claim_ids", []))
            lines.append(f"- **{b}**: {ec} evidence, {cc} claims")
        lines.append("")

    return "\n".join(lines)


@recall_app.command("overview")
@audited_command("recall", "overview")
def recall_overview(
    since: str | None = typer.Option(None, "--since", help="Period start (ISO date)"),
    until: str | None = typer.Option(None, "--until", help="Period end (ISO date)"),
    limit_claims: int = typer.Option(200, "--limit-claims", min=1),
    output_format: str = typer.Option("markdown", "--format"),
    db: str | None = DB_OPTION,
) -> None:
    """Build a cross-person, cross-topic period overview.

    Organized by person activity, top topics, and key events.
    Use --since/--until for time window filtering.

    Coverage:
    - B review a time period: first-class cross-person period overview
    """
    with open_session_scope(db, readonly=True) as session:
        svc = PersonCardService.from_session(session=session, evidence_rows=[], claim_rows=[])
        overview = svc.build_overview(
            since=since,
            until=until,
            limit_claims=limit_claims,
        )
        if output_format == "markdown":
            typer.echo(_format_overview_markdown(overview))
        else:
            typer.echo(json_dumps(overview, indent=2))


def _format_overview_markdown(overview: dict) -> str:
    """Render overview as human-readable Markdown."""
    lines: list[str] = []
    lines.extend(
        _render_markdown_header(
            "Period Overview",
            [
                (
                    f"**Period**: {overview.get('period_start', 'N/A')}"
                    f" — {overview.get('period_end', 'N/A')}"
                ),
                (
                    f"**Persons**: {overview.get('person_count', 0)} | "
                    f"**Claims**: {overview.get('claim_count', 0)} | "
                    f"**Evidence**: {overview.get('evidence_count', 0)}"
                ),
            ],
        )
    )
    lines.extend(_render_answer_contract(overview.get("answer_contract", {})))

    type_dist = overview.get("claim_type_distribution", {})
    if type_dist:
        lines.append("## Claim Type Distribution")
        for ct, count in sorted(type_dist.items(), key=lambda x: -x[1]):
            lines.append(f"- **{ct}**: {count}")
        lines.append("")

    conf_dist = overview.get("confidence_distribution", {})
    if conf_dist and any(v > 0 for v in conf_dist.values()):
        lines.append("## Confidence Distribution")
        lines.append(f"- **High** (>=0.7): {conf_dist.get('high', 0)}")
        lines.append(f"- **Medium** (0.4-0.7): {conf_dist.get('medium', 0)}")
        lines.append(f"- **Low** (<0.4): {conf_dist.get('low', 0)}")
        lines.append("")

    daily_trend = overview.get("daily_trend", [])
    if daily_trend:
        lines.append("## Daily Activity Trend")
        max_count = max(c for _, c in daily_trend) if daily_trend else 1
        bar_width = 30
        for day, count in daily_trend:
            bar_len = int(count / max_count * bar_width) if max_count > 0 else 0
            bar = "█" * bar_len
            lines.append(f"- `{day}` {bar} {count}")
        lines.append("")

    person_activity = overview.get("person_activity", [])
    if person_activity:
        lines.append("## Person Activity")
        for pa in person_activity:
            lines.append(f"### {pa.get('display_name', '?')} (`{pa.get('person_key', '?')}`)")
            lines.append(f"- **Claims**: {pa.get('claim_count', 0)}")
            for h in pa.get("claim_highlights", []):
                lines.append(f"- {h}")
            lines.append("")

    top_topics = overview.get("top_topics", [])
    if top_topics:
        lines.append("## Top Topics")
        for t in top_topics:
            lines.append(f"- **{t.get('topic', '?')}**: {t.get('claim_count', 0)} claims")
            for h in t.get("claim_highlights", []):
                lines.append(f"  - {h}")
        lines.append("")

    key_events = overview.get("key_events", [])
    if key_events:
        lines.append("## Key Events")
        for ev in key_events:
            pk = ev.get("person_key", "")
            pk_str = f" ({pk})" if pk else ""
            lines.append(f"- **{ev.get('created_at', '?')}**{pk_str}: {ev.get('content', '')}")
        lines.append("")

    return "\n".join(lines)


@recall_app.command("topic")
@audited_command("recall", "topic")
def recall_topic(
    topic: str = typer.Option(..., "--topic", help="Topic name or keyword to match"),
    limit_claims: int = typer.Option(50, "--limit-claims", min=1),
    since: str | None = typer.Option(None, "--since", help="Period start (ISO date)"),
    until: str | None = typer.Option(None, "--until", help="Period end (ISO date)"),
    output_format: str = typer.Option("markdown", "--format"),
    db: str | None = DB_OPTION,
) -> None:
    """Build a topic/project recall view.

    Matches entity_key namespaces: topic:*, user.project.*, user.preference.*.
    Use --topic for keyword matching within those namespaces.

    Coverage:
    - C find a person/topic: first-class via topic-centric recall
    """
    with open_session_scope(db, readonly=True) as session:
        svc = PersonCardService.from_session(session=session, evidence_rows=[], claim_rows=[])
        result = svc.build_topic_recall(
            topic=topic,
            limit_claims=limit_claims,
        )
        if since or until:
            result = _filter_topic_recall_by_time(result, since, until)
        if output_format == "markdown":
            typer.echo(_format_topic_recall_markdown(result))
        else:
            typer.echo(json_dumps(result, indent=2))


def _filter_topic_recall_by_time(result: dict, since: str | None, until: str | None) -> dict:
    """Filter topic recall claims by created_at time window."""
    since_dt = parse_iso_utc(since) if since else None
    until_dt = parse_iso_utc(until) if until else None
    claims = result.get("claims", [])
    filtered = []
    for c in claims:
        created_dt = parse_iso_utc(c.get("created_at", ""))
        if created_dt is None:
            filtered.append(c)
            continue
        if since_dt is not None and created_dt < since_dt:
            continue
        if until_dt is not None and created_dt > until_dt:
            continue
        filtered.append(c)

    # Recalculate evidence_ids from filtered claims
    evidence_ids: set[str] = set()
    for c in filtered:
        for eid in c.get("evidence_ids", []):
            evidence_ids.add(eid)

    result["claims"] = filtered
    result["claim_count"] = len(filtered)
    result["evidence_ids"] = sorted(evidence_ids)
    result["evidence_count"] = len(evidence_ids)
    return result


def _format_topic_recall_markdown(result: dict) -> str:
    """Render topic recall as human-readable Markdown."""
    lines: list[str] = []
    lines.extend(
        _render_markdown_header(
            f"Topic Recall: {result.get('topic', '?')}",
            [
                (
                    f"**Claims**: {result.get('claim_count', 0)} | "
                    f"**Evidence**: {result.get('evidence_count', 0)}"
                ),
            ],
        )
    )
    lines.extend(_render_answer_contract(result.get("answer_contract", {})))

    claims = result.get("claims", [])
    if claims:
        lines.append("## Claims")
        for c in claims:
            ek = c.get("entity_key", "?")
            content = c.get("content", "")
            conf = c.get("confidence", 0)
            lines.append(f"- `{ek}` (confidence: {conf})")
            lines.append(f"  {content}")
        lines.append("")

    return "\n".join(lines)


_VALID_SIGNALS = {"useful", "wrong", "outdated"}


@recall_app.command("feedback")
@audited_command("recall", "feedback")
def recall_feedback(
    claim_id: str = typer.Option(..., "--claim-id", help="Target claim ID"),
    signal: str = typer.Option(..., "--signal", help="Feedback signal: useful, wrong, outdated"),
    db: str | None = DB_OPTION,
) -> None:
    """Record user feedback on a claim to improve recall quality."""
    if signal not in _VALID_SIGNALS:
        typer.echo(
            f"Error: invalid signal '{signal}'."
            f" Must be one of: {', '.join(sorted(_VALID_SIGNALS))}",
            err=True,
        )
        raise typer.Exit(1)

    with open_session_scope(db, readonly=False) as session:
        store = ClaimStore(session)
        metadata = store.update_feedback(claim_id, signal)
        if metadata is None:
            typer.echo(f"Error: claim '{claim_id}' not found.", err=True)
            raise typer.Exit(1)

        state_changed = False
        if signal == "wrong":
            store.update_state(claim_id, "flagged")
            state_changed = True

        typer.echo(
            json_dumps(
                {
                    "claim_id": claim_id,
                    "signal": signal,
                    "state_changed": state_changed,
                },
            )
        )
