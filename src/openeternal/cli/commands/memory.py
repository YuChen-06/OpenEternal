from __future__ import annotations

from typing import Any

import typer
from sqlalchemy.orm import Session

from openeternal.cli.utils import DB_OPTION, JSON_OPTION, open_session_scope
from openeternal.core.memory.multi_level import (
    MemoryLevelManager,
    MemoryLevelPolicy,
    run_maintenance_cycle,
)
from openeternal.core.recall.card_helpers import (
    decision_basis_payload as _decision_basis_payload,
)
from openeternal.core.recall.card_helpers import (
    inspection_actions_payload as _inspection_actions_payload,
)
from openeternal.core.recall.card_helpers import (
    memory_claim_payload as _claim_payload,
)
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.memory_store import (
    DEFAULT_SESSION_TTL_MINUTES,
    SessionMemoryStore,
)
from openeternal.infrastructure.db.models import ClaimORM
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps
from openeternal.utils.time import parse_iso_utc, utc_now_iso

memory_app = typer.Typer(
    add_completion=False,
    help="Inspect and manage multi-level memory state.",
)

_SENTINEL_HALFLIFE = 180.0
_SENTINEL_THRESHOLD = 0.3


def _resolve_dream_params(halflife_days: float, outdated_threshold: float) -> tuple[float, float]:
    """Resolve dream parameters from CLI args, falling back to config defaults."""
    from openeternal.infrastructure.config import DreamConfig, load_config

    cfg = load_config()
    dream_cfg = cfg.dream if cfg else DreamConfig()
    if halflife_days == _SENTINEL_HALFLIFE and dream_cfg.halflife_days != _SENTINEL_HALFLIFE:
        resolved_hl: float = dream_cfg.halflife_days
    else:
        resolved_hl = halflife_days
    if (
        outdated_threshold == _SENTINEL_THRESHOLD
        and dream_cfg.outdated_threshold != _SENTINEL_THRESHOLD
    ):
        resolved_ot = dream_cfg.outdated_threshold
    else:
        resolved_ot = outdated_threshold
    return resolved_hl, resolved_ot


def _resolve_level_change(
    session: Session,
    claim_id: str,
    to_level: str | None,
    direction: str,
) -> tuple[ClaimStore, ClaimORM, str, str]:
    """Resolve target level and return (store, claim, previous_level, target_level).

    Shared by promote_memory and demote_memory to eliminate duplication.
    Raises typer.Exit on not-found or invalid level.
    """
    store = ClaimStore(session)
    claim = store.get_by_id(claim_id)
    if claim is None:
        typer.echo(f"Claim not found: {claim_id}", err=True)
        raise typer.Exit(code=1)
    previous_level = claim.memory_level

    target_level = to_level
    if target_level is None:
        target_level = MemoryLevelManager().get_next_level(previous_level, direction)
        if target_level is None:
            edge = "highest" if direction == "promote" else "lowest"
            typer.echo(f"Claim already at {edge} level: {claim_id}", err=True)
            raise typer.Exit(code=2)
    else:
        _validate_level_direction(
            current_level=previous_level,
            target_level=target_level,
            direction=direction,
        )
    return store, claim, previous_level, target_level


def _validate_level_direction(*, current_level: str, target_level: str, direction: str) -> None:
    order = {"session": 0, "working": 1, "long_term": 2}
    current_rank = order.get(current_level)
    target_rank = order.get(target_level)
    if current_rank is None or target_rank is None:
        raise typer.BadParameter("supported levels: session, working, long_term")
    if direction == "promote" and target_rank <= current_rank:
        raise typer.BadParameter("--to-level must be above the current level for promote")
    if direction == "demote" and target_rank >= current_rank:
        raise typer.BadParameter("--to-level must be below the current level for demote")


def _validate_now_iso(now_iso: str | None) -> str | None:
    if now_iso is None:
        return None
    dt = parse_iso_utc(now_iso)
    if dt is None:
        raise typer.BadParameter("--now-iso must be a valid ISO-8601 timestamp")
    return dt.isoformat().replace("+00:00", "Z")


@memory_app.command("stats")
def memory_stats(
    days: int = typer.Option(7, "--days", help="Time window in days"),
    top: int = typer.Option(10, "--top", help="Top N accessed claims"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter stats on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter stats on or before this ISO date.",
    ),
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show memory statistics: level/state, transitions, access, session memory."""
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        session_store = SessionMemoryStore(session)
        data: dict[str, Any] = {
            "by_level": store.stats_by_level(),
            "by_state": store.stats_by_state(),
            "transitions": store.transition_log_stats(days=days, since=since, until=until),
            "top_accessed": store.access_log_stats(days=days, limit=top, since=since, until=until),
            "session_memory": session_store.stats(),
            "days": days,
        }
        if json_output:
            typer.echo(json_dumps(data, indent=2))
            raise typer.Exit(code=0)

        typer.echo(f"Claims by level (total={sum(data['by_level'].values())}):")
        for level in ("session", "working", "long_term"):
            count = data["by_level"].get(level, 0)
            typer.echo(f"  {level}: {count}")

        typer.echo(f"\nClaims by state (total={sum(data['by_state'].values())}):")
        for state, count in sorted(data["by_state"].items()):
            typer.echo(f"  {state}: {count}")

        typer.echo(f"\nTransitions (last {days} days):")
        if not data["transitions"]:
            typer.echo("  (none)")
        else:
            for transition, count in data["transitions"].items():
                typer.echo(f"  {transition}: {count}")

        typer.echo(f"\nTop accessed claims (last {days} days):")
        if not data["top_accessed"]:
            typer.echo("  (none)")
        else:
            for entry in data["top_accessed"]:
                typer.echo(f"  {entry['claim_id']}: {entry['access_count']} accesses")

        sm = data["session_memory"]
        typer.echo("\nSession memory:")
        typer.echo(f"  total: {sm['total']}")
        typer.echo(f"  active: {sm['active']}")
        typer.echo(f"  expired: {sm['expired']}")
        typer.echo(f"  unique_sessions: {sm['unique_sessions']}")


@memory_app.command("list")
def list_memory(
    db: str | None = DB_OPTION,
    level: str | None = typer.Option(None, "--level"),
    limit: int = typer.Option(50, "--limit"),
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
    """列出指定 memory level 的 claim 记录。"""
    valid_levels = {"session", "working", "long_term"}
    if level and level not in valid_levels:
        typer.echo(
            f"Error: Invalid level '{level}'. Valid values: {', '.join(sorted(valid_levels))}",
            err=True,
        )
        raise typer.Exit(code=1)

    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        if since or until:
            rows = store.search(
                memory_level=level,
                since=since,
                until=until,
                limit=limit,
            )
        else:
            rows = store.list_recent(limit=limit, memory_level=level)
        payload = [
            {
                "id": row.id,
                "claim_type": row.claim_type,
                "entity_key": row.entity_key,
                "content": row.content,
                "confidence": row.confidence,
                "state": row.state,
                "memory_level": row.memory_level,
                "access_count": row.access_count,
                "last_accessed_at": row.last_accessed_at,
                "expires_at": row.expires_at,
                "promoted_from": row.promoted_from,
                "created_at": row.created_at,
            }
            for row in rows
        ]
        if json_output:
            typer.echo(json_dumps(payload, indent=2))
            raise typer.Exit(code=0)

        for row in payload:
            typer.echo(
                f"{row['id']}\t{row['memory_level']}\taccess={row['access_count']}\t{row['entity_key']}"
            )


def _change_level(
    db: str | None,
    claim_id: str,
    *,
    direction: str,
    to_level: str | None,
    reason: str,
) -> None:
    """Shared body for promote / demote."""
    with open_session_scope(db) as session:
        store, claim, _previous, target_level = _resolve_level_change(
            session,
            claim_id,
            to_level,
            direction,
        )
        result = store.set_memory_level(
            claim_id,
            new_level=target_level,
            reason=reason,
            triggered_by="cli",
            promoted_from=claim.promoted_from,
        )
        if not result.found:
            typer.echo(f"Claim not found: {claim_id}", err=True)
            raise typer.Exit(code=1)
        updated = store.get_by_id(claim_id)
        assert updated is not None
        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "claim_id": claim_id,
                    "from_level": result.previous_level,
                    "to_level": updated.memory_level,
                    "changed": result.changed,
                    "access_count": updated.access_count,
                    "last_accessed_at": updated.last_accessed_at,
                },
            )
        )


@memory_app.command("promote")
@audited_command("memory", "promote")
def promote_memory(
    claim_id: str = typer.Option(..., "--claim-id"),
    to_level: str | None = typer.Option(None, "--to-level"),
    reason: str = typer.Option("user_action", "--reason"),
    db: str | None = DB_OPTION,
) -> None:
    """将 claim 提升到更高的 memory level。"""
    _change_level(db, claim_id, direction="promote", to_level=to_level, reason=reason)


@memory_app.command("demote")
@audited_command("memory", "demote")
def demote_memory(
    claim_id: str = typer.Option(..., "--claim-id"),
    to_level: str | None = typer.Option(None, "--to-level"),
    reason: str = typer.Option("user_action", "--reason"),
    db: str | None = DB_OPTION,
) -> None:
    """将 claim 降级到更低的 memory level。"""
    _change_level(db, claim_id, direction="demote", to_level=to_level, reason=reason)


@memory_app.command("touch")
@audited_command("memory", "touch")
def touch_memory(
    claim_id: str = typer.Option(..., "--claim-id"),
    times: int = typer.Option(1, "--times"),
    db: str | None = DB_OPTION,
) -> None:
    """更新 claim 的最后访问时间。"""
    if times < 1:
        raise typer.BadParameter("--times must be >= 1")

    with open_session_scope(db) as session:
        store = ClaimStore(session)
        for _ in range(times):
            ok = store.update_access_stats(claim_id)
            if not ok:
                typer.echo(f"Claim not found: {claim_id}", err=True)
                raise typer.Exit(code=1)
        updated = store.get_by_id(claim_id)
        assert updated is not None
        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "claim_id": claim_id,
                    "access_count": updated.access_count,
                    "last_accessed_at": updated.last_accessed_at,
                    "memory_level": updated.memory_level,
                },
            )
        )


@memory_app.command("transitions")
def list_memory_transitions(
    claim_id: str | None = typer.Option(None, "--claim-id"),
    reason: str | None = typer.Option(None, "--reason"),
    limit: int = typer.Option(50, "--limit"),
    days: int | None = typer.Option(None, "--days", help="Only show transitions from last N days"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter transitions on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter transitions on or before this ISO date.",
    ),
    json_output: bool = JSON_OPTION,
    db: str | None = DB_OPTION,
) -> None:
    """查看 memory level 变更历史。"""
    with open_session_scope(db, readonly=True) as session:
        rows = ClaimStore(session).list_transitions(
            claim_id=claim_id,
            reason=reason,
            limit=limit,
            days=days,
            since=since,
            until=until,
        )
        payload = [
            {
                "id": row.id,
                "claim_id": row.claim_id,
                "from_level": row.from_level,
                "to_level": row.to_level,
                "reason": row.reason,
                "triggered_by": row.triggered_by,
                "decision_basis": row.decision_basis_dict(),
                "created_at": row.created_at,
            }
            for row in rows
        ]
        if json_output:
            typer.echo(json_dumps(payload, indent=2))
            raise typer.Exit(code=0)

        for row in payload:
            typer.echo(
                f"{row['created_at']}\t{row['claim_id']}\t{row['from_level']}->{row['to_level']}\t{row['reason']}"
            )


@memory_app.command("inspect")
def inspect_memory(
    claim_id: str = typer.Option(..., "--claim-id"),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """查看单条 claim 的 memory 状态详情。"""
    now_iso = _validate_now_iso(now_iso)
    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        row = store.get_by_id(claim_id)
        if row is None:
            typer.echo(f"Claim not found: {claim_id}", err=True)
            raise typer.Exit(code=1)
        inspection = MemoryLevelManager().inspect_claim(row, now_iso=now_iso)
        typer.echo(
            json_dumps(
                {
                    **inspection.to_dict(),
                    "claim": _claim_payload(row),
                },
                indent=2,
            )
        )


@memory_app.command("candidates")
def list_memory_candidates(
    action: str = typer.Option(..., "--action"),
    limit: int = typer.Option(50, "--limit"),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """列出符合自动提升条件的 claim。"""
    if action not in {"promote", "demote"}:
        raise typer.BadParameter("supported actions: promote, demote")
    if limit < 1:
        raise typer.BadParameter("--limit must be >= 1")
    now_iso = _validate_now_iso(now_iso)

    with open_session_scope(db, readonly=True) as session:
        store = ClaimStore(session)
        manager = MemoryLevelManager()
        if action == "promote":
            rows = store.list_promotion_candidates(
                promote_after_accesses=manager.policy.promote_after_accesses,
                promote_after_days=manager.policy.promote_after_days,
                min_confidence_for_promote=manager.policy.min_confidence_for_promote,
                now_iso=now_iso,
                limit=limit,
            )
        else:
            rows = store.list_stale_for_demotion(
                days_since_access=manager.policy.demote_after_days_no_access,
                now_iso=now_iso,
                limit=limit,
            )

        candidates: list[dict[str, object]] = []
        for row in rows:
            inspection = manager.inspect_claim(row, now_iso=now_iso)
            if action not in inspection.eligible_actions:
                continue
            candidates.append(
                {
                    **inspection.to_dict(),
                    "claim": _claim_payload(row),
                }
            )
        typer.echo(
            json_dumps(
                {
                    "action": action,
                    "count": len(candidates),
                    "candidates": candidates,
                },
                indent=2,
            )
        )


@memory_app.command("promote-candidates")
def promote_memory_candidates(
    limit: int = typer.Option(50, "--limit"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be promoted without modifying."
    ),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """批量自动提升符合条件的 claim。"""
    if limit < 1:
        raise typer.BadParameter("--limit must be >= 1")
    now_iso = _validate_now_iso(now_iso)

    with open_session_scope(db) as session:
        store = ClaimStore(session)
        manager = MemoryLevelManager()
        rows = store.list_promotion_candidates(
            promote_after_accesses=manager.policy.promote_after_accesses,
            promote_after_days=manager.policy.promote_after_days,
            min_confidence_for_promote=manager.policy.min_confidence_for_promote,
            now_iso=now_iso,
            limit=limit,
        )

        promoted: list[dict[str, object]] = []
        unchanged: list[dict[str, object]] = []
        skipped: list[dict[str, object]] = []

        for row in rows:
            inspection = manager.inspect_claim(row, now_iso=now_iso)
            promote_action = inspection.actions["promote"]
            demote_action = inspection.actions["demote"]

            if not promote_action.eligible:
                skipped.append(
                    {
                        "claim_id": row.id,
                        "reason": "no_longer_eligible_for_promotion",
                        "eligible_actions": inspection.eligible_actions,
                        "actions": _inspection_actions_payload(inspection),
                    }
                )
                continue

            if demote_action.eligible:
                skipped.append(
                    {
                        "claim_id": row.id,
                        "reason": "demote_also_eligible",
                        "eligible_actions": inspection.eligible_actions,
                        "actions": _inspection_actions_payload(inspection),
                    }
                )
                continue

            target_level = promote_action.suggested_next_level
            if target_level is None:
                skipped.append(
                    {
                        "claim_id": row.id,
                        "reason": "no_higher_level_available",
                        "eligible_actions": inspection.eligible_actions,
                        "actions": _inspection_actions_payload(inspection),
                    }
                )
                continue

            if dry_run:
                promoted.append(
                    {
                        "claim_id": row.id,
                        "from_level": row.memory_level,
                        "to_level": (
                            target_level.value
                            if hasattr(target_level, "value")
                            else str(target_level)
                        ),
                        "decision_basis": _decision_basis_payload(promote_action),
                        "dry_run": True,
                    }
                )
                continue

            result = store.set_memory_level(
                row.id,
                new_level=target_level,
                reason="operator_promote_candidates",
                triggered_by="cli_batch",
                decision_basis=_decision_basis_payload(promote_action),
                promoted_from=getattr(row, "promoted_from", None),
            )
            if result.changed:
                promoted.append(
                    {
                        "claim_id": row.id,
                        "from_level": result.previous_level,
                        "to_level": result.current_level,
                        "decision_basis": _decision_basis_payload(promote_action),
                    }
                )
            else:
                session.expire_all()
                refreshed = store.get_by_id(row.id)
                refreshed_inspection = (
                    manager.inspect_claim(refreshed, now_iso=now_iso)
                    if refreshed is not None
                    else None
                )
                unchanged.append(
                    {
                        "claim_id": row.id,
                        "from_level": result.previous_level,
                        "to_level": result.current_level,
                        "reason": "level_changed_before_apply",
                        "actions": (
                            _inspection_actions_payload(refreshed_inspection)
                            if refreshed_inspection is not None
                            else {}
                        ),
                    }
                )

        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "action": "promote_candidates",
                    "dry_run": dry_run,
                    "limit": limit,
                    "evaluated": len(rows),
                    "promoted_count": len(promoted),
                    "unchanged_count": len(unchanged),
                    "skipped_count": len(skipped),
                    "promoted": promoted,
                    "unchanged": unchanged,
                    "skipped": skipped,
                },
                indent=2,
            )
        )


@memory_app.command("session-add")
def add_session_memory(
    session_id: str = typer.Option(..., "--session-id"),
    user_id: str = typer.Option(..., "--user-id"),
    content: str = typer.Option(..., "--content"),
    memory_type: str = typer.Option("context", "--memory-type"),
    ttl_minutes: int = typer.Option(DEFAULT_SESSION_TTL_MINUTES, "--ttl-minutes"),
    db: str | None = DB_OPTION,
) -> None:
    """添加临时 session memory 记录。"""
    with open_session_scope(db) as session:
        row = SessionMemoryStore(session).add(
            session_id=session_id,
            user_id=user_id,
            content=content,
            memory_type=memory_type,
            ttl_minutes=ttl_minutes,
        )
        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "id": row.id,
                    "session_id": row.session_id,
                    "user_id": row.user_id,
                    "memory_type": row.memory_type,
                    "expires_at": row.expires_at,
                },
            )
        )


@memory_app.command("session-list")
def list_session_memory(
    session_id: str = typer.Option(..., "--session-id"),
    include_expired: bool = typer.Option(False, "--include-expired"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter entries created on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter entries created on or before this ISO date.",
    ),
    db: str | None = DB_OPTION,
) -> None:
    """列出当前 session 的临时 memory 记录。"""
    with open_session_scope(db, readonly=True) as session:
        rows = SessionMemoryStore(session).list_by_session(
            session_id=session_id,
            include_expired=include_expired,
            since=since,
            until=until,
        )
        typer.echo(
            json_dumps(
                [
                    {
                        "id": row.id,
                        "session_id": row.session_id,
                        "user_id": row.user_id,
                        "content": row.content,
                        "memory_type": row.memory_type,
                        "created_at": row.created_at,
                        "expires_at": row.expires_at,
                        "state": row.state,
                    }
                    for row in rows
                ],
                indent=2,
            )
        )


@memory_app.command("session-inspect")
def inspect_session_memory(
    memory_id: str = typer.Option(..., "--memory-id"),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """查看单条 session memory 的详情。"""
    now_iso = _validate_now_iso(now_iso)
    with open_session_scope(db, readonly=True) as session:
        from sqlalchemy import select

        from openeternal.infrastructure.db.models import SessionMemoryORM

        row = session.execute(
            select(SessionMemoryORM).where(SessionMemoryORM.id == memory_id)
        ).scalar_one_or_none()
        if row is None:
            typer.echo(f"Session memory not found: {memory_id}", err=True)
            raise typer.Exit(code=1)

        now_value = now_iso or utc_now_iso()
        ttl_remaining_seconds: int | None = None
        if row.expires_at is not None:
            exp = parse_iso_utc(row.expires_at)
            ref = parse_iso_utc(now_value)
            if exp is not None and ref is not None:
                ttl_remaining_seconds = max(0, int((exp - ref).total_seconds()))

        typer.echo(
            json_dumps(
                {
                    "id": row.id,
                    "session_id": row.session_id,
                    "user_id": row.user_id,
                    "content": row.content,
                    "memory_type": row.memory_type,
                    "created_at": row.created_at,
                    "expires_at": row.expires_at,
                    "state": row.state,
                    "ttl_remaining_seconds": ttl_remaining_seconds,
                },
                indent=2,
            )
        )


@memory_app.command("cleanup")
def cleanup_memory(
    level: str = typer.Option("session", "--level"),
    days_no_access: int | None = typer.Option(None, "--days-no-access"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be cleaned up without modifying."
    ),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """清理过期和低质量的 claim 记录。"""
    now_iso = _validate_now_iso(now_iso)

    with open_session_scope(db) as session:
        if level == "session":
            if dry_run:
                from sqlalchemy import func, select

                from openeternal.infrastructure.db.models import SessionMemoryORM

                now_value = now_iso or utc_now_iso()
                count = (
                    session.execute(
                        select(func.count(SessionMemoryORM.id)).where(
                            SessionMemoryORM.expires_at.is_not(None),
                            SessionMemoryORM.expires_at < now_value,
                            SessionMemoryORM.state == "active",
                        )
                    ).scalar()
                    or 0
                )
                typer.echo(
                    json_dumps(
                        {
                            "ok": True,
                            "level": level,
                            "dry_run": True,
                            "would_delete": count,
                            "deleted": 0,
                        },
                    )
                )
            else:
                deleted = SessionMemoryStore(session).cleanup_expired()
                typer.echo(
                    json_dumps(
                        {"ok": True, "level": level, "deleted": deleted},
                    )
                )
            session.commit()
            raise typer.Exit(code=0)

        if level == "working":
            threshold_days = days_no_access
            if threshold_days is None:
                threshold_days = MemoryLevelManager().policy.demote_after_days_no_access
            if threshold_days < 1:
                raise typer.BadParameter("--days-no-access must be >= 1")

            store = ClaimStore(session)
            manager = MemoryLevelManager(
                policy=MemoryLevelPolicy(demote_after_days_no_access=threshold_days)
            )
            rows = store.list_stale_for_demotion(
                days_since_access=threshold_days,
                now_iso=now_iso,
                limit=200,
            )
            demoted: list[dict[str, object]] = []
            unchanged: list[dict[str, object]] = []
            skipped: list[dict[str, object]] = []

            for row in rows:
                session.expire_all()
                current = store.get_by_id(row.id)
                if current is None:
                    skipped.append(
                        {
                            "claim_id": row.id,
                            "reason": "claim_missing_before_apply",
                            "actions": {},
                        }
                    )
                    continue

                inspection = manager.inspect_claim(current, now_iso=now_iso)
                demote_action = inspection.actions["demote"]
                promote_action = inspection.actions["promote"]

                if not demote_action.eligible:
                    skipped.append(
                        {
                            "claim_id": current.id,
                            "reason": "no_longer_eligible_for_demotion",
                            "eligible_actions": inspection.eligible_actions,
                            "actions": _inspection_actions_payload(inspection),
                        }
                    )
                    continue

                if promote_action.eligible:
                    skipped.append(
                        {
                            "claim_id": current.id,
                            "reason": "promote_also_eligible",
                            "eligible_actions": inspection.eligible_actions,
                            "actions": _inspection_actions_payload(inspection),
                        }
                    )
                    continue

                target_level = demote_action.suggested_next_level
                if target_level is None:
                    skipped.append(
                        {
                            "claim_id": current.id,
                            "reason": "no_lower_level_available",
                            "eligible_actions": inspection.eligible_actions,
                            "actions": _inspection_actions_payload(inspection),
                        }
                    )
                    continue

                if dry_run:
                    demoted.append(
                        {
                            "claim_id": current.id,
                            "from_level": current.memory_level,
                            "to_level": (
                                target_level.value
                                if hasattr(target_level, "value")
                                else str(target_level)
                            ),
                            "decision_basis": _decision_basis_payload(demote_action),
                            "dry_run": True,
                        }
                    )
                    continue

                result = store.set_memory_level(
                    current.id,
                    new_level=target_level,
                    reason="auto_demote_stale",
                    triggered_by="cli_cleanup",
                    decision_basis=_decision_basis_payload(demote_action),
                    promoted_from=getattr(current, "promoted_from", None),
                )
                if result.changed:
                    demoted.append(
                        {
                            "claim_id": current.id,
                            "from_level": result.previous_level,
                            "to_level": result.current_level,
                            "decision_basis": _decision_basis_payload(demote_action),
                        }
                    )
                    continue

                session.expire_all()
                refreshed = store.get_by_id(current.id)
                refreshed_inspection = (
                    manager.inspect_claim(refreshed, now_iso=now_iso)
                    if refreshed is not None
                    else None
                )
                unchanged.append(
                    {
                        "claim_id": current.id,
                        "from_level": result.previous_level,
                        "to_level": result.current_level,
                        "reason": "level_changed_before_apply",
                        "actions": (
                            _inspection_actions_payload(refreshed_inspection)
                            if refreshed_inspection is not None
                            else {}
                        ),
                    }
                )
            typer.echo(
                json_dumps(
                    {
                        "ok": True,
                        "action": "cleanup_working",
                        "dry_run": dry_run,
                        "level": level,
                        "days_no_access": threshold_days,
                        "evaluated": len(rows),
                        "demoted_count": len(demoted),
                        "unchanged_count": len(unchanged),
                        "skipped_count": len(skipped),
                        "demoted": demoted,
                        "count": len(demoted),
                        "unchanged": unchanged,
                        "skipped": skipped,
                    },
                )
            )
            session.commit()
            raise typer.Exit(code=0)

        raise typer.BadParameter("supported values: session, working")


@memory_app.command("maintain")
@audited_command("memory", "maintain")
def memory_maintain(
    promote_limit: int = typer.Option(50, "--promote-limit"),
    demote_limit: int = typer.Option(200, "--demote-limit"),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
) -> None:
    """Single-shot maintenance cycle: promote + demote + session expire."""
    if promote_limit < 1:
        raise typer.BadParameter("--promote-limit must be >= 1")
    if demote_limit < 1:
        raise typer.BadParameter("--demote-limit must be >= 1")
    now_iso = _validate_now_iso(now_iso)

    with open_session_scope(db) as session:
        store = ClaimStore(session)
        session_store = SessionMemoryStore(session)
        result = run_maintenance_cycle(
            claim_store=store,
            session_memory_store=session_store,
            now_iso=now_iso,
            promote_limit=promote_limit,
            demote_limit=demote_limit,
        )
        typer.echo(
            json_dumps(
                {"ok": True, "action": "maintain", **result.to_dict()},
            )
        )


@memory_app.command("auto-maintain")
@audited_command("memory", "auto-maintain")
def memory_auto_maintain(
    interval: int = typer.Option(3600, "--interval", help="Seconds between cycles"),
    once: bool = typer.Option(False, "--once", help="Run single cycle then exit"),
    promote_limit: int = typer.Option(50, "--promote-limit"),
    demote_limit: int = typer.Option(200, "--demote-limit"),
    with_dream: bool = typer.Option(
        False, "--with-dream", help="Run dream mode after each maintain cycle"
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Dream actually executes (default dry-run when --with-dream)"
    ),
    idle_detect: bool = typer.Option(
        False, "--idle-detect", help="Skip cycle if claims were recently inserted"
    ),
    claim_cooldown: int = typer.Option(
        300,
        "--claim-cooldown",
        help="Seconds to wait after last claim insertion (with --idle-detect)",
    ),
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Run maintenance cycles on a schedule.

    Default: loop forever with --interval seconds between cycles.
    Use --once for a single cycle (suitable for cron).
    Use --with-dream to also run dream (dedup + decay) after each maintain cycle.
    Use --idle-detect to skip cycles when claims were recently inserted.
    """
    import time

    from openeternal.core.memory.dream import run_dream
    from openeternal.core.memory.scheduler import should_run

    if interval < 1:
        raise typer.BadParameter("--interval must be >= 1")
    if promote_limit < 1:
        raise typer.BadParameter("--promote-limit must be >= 1")
    if demote_limit < 1:
        raise typer.BadParameter("--demote-limit must be >= 1")

    # Dream config from config.toml (only needed when --with-dream)
    halflife_days, outdated_threshold = _resolve_dream_params(180.0, 0.3)
    dry_run = not no_dry_run

    cycle_count = 0
    last_cycle_at: str | None = None
    while True:
        cycle_count += 1
        now_iso = utc_now_iso()

        # Idle detection: skip if claims were recently inserted
        if idle_detect and not once:
            with open_session_scope(db) as check_session:
                check_store = ClaimStore(check_session)
                last_claim_at = check_store.latest_claim_time()
            if not should_run(
                now_iso=now_iso,
                last_cycle_at=last_cycle_at,
                interval_seconds=interval,
                last_claim_at=last_claim_at,
                claim_cooldown_seconds=claim_cooldown,
            ):
                if json_output:
                    typer.echo(
                        json_dumps(
                            {
                                "ok": True,
                                "action": "auto-maintain",
                                "cycle": cycle_count,
                                "skipped": True,
                                "reason": "idle_detect",
                            },
                        )
                    )
                else:
                    typer.echo(
                        f"[cycle {cycle_count}] skipped (idle-detect: recent claims activity)"
                    )
                time.sleep(interval)
                continue

        try:
            with open_session_scope(db) as session:
                store = ClaimStore(session)
                session_store = SessionMemoryStore(session)
                result = run_maintenance_cycle(
                    claim_store=store,
                    session_memory_store=session_store,
                    now_iso=now_iso,
                    promote_limit=promote_limit,
                    demote_limit=demote_limit,
                )
                output: dict[str, Any] = {
                    "ok": True,
                    "action": "auto-maintain",
                    "cycle": cycle_count,
                    **result.to_dict(),
                }

                dream_output: dict[str, Any] | None = None
                dream_result = None
                if with_dream:
                    dream_result = run_dream(
                        session,
                        halflife_days=halflife_days,
                        outdated_threshold=outdated_threshold,
                        dry_run=dry_run,
                    )
                    dream_output = {
                        "ok": True,
                        "action": "dream",
                        "dry_run": dream_result.dry_run,
                        "dedup_merged": dream_result.dedup_merged,
                        "dedup_superseded": dream_result.dedup_superseded,
                        "decay_applied": dream_result.decay_applied,
                        "decay_outdated": dream_result.decay_outdated,
                    }
                    output["dream"] = dream_output

                if json_output:
                    typer.echo(json_dumps(output))
                else:
                    promoted = len(result.promoted)
                    demoted = len(result.demoted)
                    expired = result.session_expired
                    typer.echo(
                        f"[cycle {cycle_count}] promoted={promoted}"
                        f" demoted={demoted} expired={expired}"
                    )
                    if dream_result is not None:
                        mode = "dry-run" if dream_result.dry_run else "executed"
                        typer.echo(
                            f"[cycle {cycle_count}] dream ({mode}):"
                            f" dedup merged={dream_result.dedup_merged}"
                            f" superseded={dream_result.dedup_superseded}"
                            f" decay applied={dream_result.decay_applied}"
                            f" outdated={dream_result.decay_outdated}"
                        )
                last_cycle_at = now_iso
        except Exception as exc:
            if json_output:
                typer.echo(json_dumps({"ok": False, "error": str(exc)}))
            else:
                typer.echo(f"[cycle {cycle_count}] error: {exc}", err=True)
        if once:
            break
        time.sleep(interval)


@memory_app.command("cycle")
@audited_command("memory", "cycle")
def memory_cycle(
    promote_limit: int = typer.Option(50, "--promote-limit"),
    demote_limit: int = typer.Option(200, "--demote-limit"),
    halflife_days: float = typer.Option(180.0, help="confidence 衰减半衰期（天）"),
    outdated_threshold: float = typer.Option(0.3, help="outdated 阈值"),
    no_dry_run: bool = typer.Option(False, "--no-dry-run", help="dream 实际执行（默认 dry-run）"),
    now_iso: str | None = typer.Option(None, "--now-iso"),
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """Run maintenance cycle then dream mode in a single session."""
    from openeternal.core.memory.dream import run_dream

    if promote_limit < 1:
        raise typer.BadParameter("--promote-limit must be >= 1")
    if demote_limit < 1:
        raise typer.BadParameter("--demote-limit must be >= 1")
    now_iso = _validate_now_iso(now_iso)

    halflife_days, outdated_threshold = _resolve_dream_params(halflife_days, outdated_threshold)
    dry_run = not no_dry_run

    with open_session_scope(db) as session:
        store = ClaimStore(session)
        session_store = SessionMemoryStore(session)

        maintenance_result = run_maintenance_cycle(
            claim_store=store,
            session_memory_store=session_store,
            now_iso=now_iso,
            promote_limit=promote_limit,
            demote_limit=demote_limit,
        )

        dream_result = run_dream(
            session,
            halflife_days=halflife_days,
            outdated_threshold=outdated_threshold,
            dry_run=dry_run,
        )

    output = {
        "ok": True,
        "action": "cycle",
        "maintenance": {"ok": True, "action": "maintain", **maintenance_result.to_dict()},
        "dream": {
            "ok": True,
            "action": "dream",
            "dry_run": dream_result.dry_run,
            "dedup_merged": dream_result.dedup_merged,
            "dedup_superseded": dream_result.dedup_superseded,
            "decay_applied": dream_result.decay_applied,
            "decay_outdated": dream_result.decay_outdated,
        },
    }

    if json_output:
        typer.echo(json_dumps(output))
    else:
        promoted = len(maintenance_result.promoted)
        demoted = len(maintenance_result.demoted)
        expired = maintenance_result.session_expired
        mode = "dry-run" if dream_result.dry_run else "executed"
        typer.echo(f"Maintenance: promoted={promoted} demoted={demoted} expired={expired}")
        typer.echo(
            f"Dream ({mode}): dedup merged={dream_result.dedup_merged}"
            f" superseded={dream_result.dedup_superseded}"
            f" decay applied={dream_result.decay_applied}"
            f" outdated={dream_result.decay_outdated}"
        )


# ---------------------------------------------------------------------------
# dream — batch dedup + confidence decay
# ---------------------------------------------------------------------------


@memory_app.command("dream")
@audited_command("memory", "dream")
def dream(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
    halflife_days: float = typer.Option(180.0, help="confidence 衰减半衰期（天）"),
    outdated_threshold: float = typer.Option(0.3, help="outdated 阈值"),
    no_dry_run: bool = typer.Option(False, "--no-dry-run", help="实际执行（默认 dry-run）"),
) -> None:
    """Run dream mode: batch dedup + confidence decay."""
    from openeternal.core.memory.dream import run_dream

    halflife_days, outdated_threshold = _resolve_dream_params(halflife_days, outdated_threshold)
    dry_run = not no_dry_run

    with open_session_scope(db) as session:
        result = run_dream(
            session,
            halflife_days=halflife_days,
            outdated_threshold=outdated_threshold,
            dry_run=dry_run,
        )

    output = {
        "ok": True,
        "action": "dream",
        "dry_run": result.dry_run,
        "dedup_merged": result.dedup_merged,
        "dedup_superseded": result.dedup_superseded,
        "decay_applied": result.decay_applied,
        "decay_outdated": result.decay_outdated,
    }

    if json_output:
        typer.echo(json_dumps(output))
    else:
        mode = "dry-run" if result.dry_run else "executed"
        typer.echo(f"Dream mode ({mode}):")
        typer.echo(
            f"  dedup: {result.dedup_merged} clusters merged,"
            f" {result.dedup_superseded} claims superseded"
        )
        typer.echo(
            f"  decay: {result.decay_applied} claims decayed,"
            f" {result.decay_outdated} marked outdated"
        )
