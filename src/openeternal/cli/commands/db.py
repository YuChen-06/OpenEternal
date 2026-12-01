from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import typer

if TYPE_CHECKING:
    from openeternal.infrastructure.db.evidence_store import EvidenceStore

from openeternal.cli.utils import DB_OPTION, JSON_OPTION, open_session, open_session_scope
from openeternal.infrastructure.db.connection import prepare_database
from openeternal.infrastructure.db.diagnostics import (
    backup_database,
    canonical_db_path,
    claim_relations_schema_receipt,
    collect_db_status,
    doctor_database,
    import_legacy_database,
    legacy_db_path,
    preflight_claim_relations_unique_migration,
    restore_database,
)
from openeternal.infrastructure.db.migrations import (
    CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
    explicit_migration_registered,
    get_schema_version,
)
from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM, EvidenceORM
from openeternal.infrastructure.paths import get_sqlite_db_path
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps
from openeternal.utils.time import parse_time_filter, utc_from_timestamp_iso

db_app = typer.Typer(
    add_completion=False,
    help="Inspect, migrate, back up, and restore the SQLite store.",
)


def _emit(payload: dict, *, json_output: bool) -> None:
    if json_output:
        typer.echo(json_dumps(payload, indent=2))
        return

    for key, value in payload.items():
        if isinstance(value, dict):
            typer.echo(f"{key}:")
            for k, v in value.items():
                typer.echo(f"  {k}: {v}")
        elif isinstance(value, list):
            typer.echo(f"{key}: [{len(value)} items]")
        else:
            typer.echo(f"{key}: {value}")


@db_app.command("status")
@audited_command("db", "status")
def db_status(
    db: str | None = DB_OPTION,
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """查看数据库状态摘要。"""
    payload = collect_db_status(db_path=db)
    _emit(payload, json_output=json_output)


@db_app.command("health")
def db_health(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """跨表健康检查：evidence/claims/relations 统计与一致性。"""

    db_path = str(get_sqlite_db_path(db))

    with open_session_scope(db, readonly=True) as session:
        ev_total = session.query(EvidenceORM).count()
        ev_deleted = session.query(EvidenceORM).filter(EvidenceORM.is_deleted == 1).count()
        ev_active = ev_total - ev_deleted

        claim_total = session.query(ClaimORM).count()
        claim_active = session.query(ClaimORM).filter(ClaimORM.state == "active").count()
        claim_flagged = session.query(ClaimORM).filter(ClaimORM.state == "flagged").count()
        claim_superseded = session.query(ClaimORM).filter(ClaimORM.state == "superseded").count()

        rel_total = session.query(ClaimRelationORM).count()

        coverage = (claim_total / ev_total * 100) if ev_total > 0 else 0.0

        payload = {
            "db_path": db_path,
            "evidence": {
                "total": ev_total,
                "active": ev_active,
                "deleted": ev_deleted,
            },
            "claims": {
                "total": claim_total,
                "active": claim_active,
                "flagged": claim_flagged,
                "superseded": claim_superseded,
            },
            "relations": {"total": rel_total},
            "coverage_pct": round(coverage, 2),
        }

        if json_output:
            typer.echo(json_dumps(payload, indent=2))
        else:
            typer.echo(f"Database health: {db_path}")
            typer.echo(
                f"  Evidence:     {ev_total} total, {ev_active} active, {ev_deleted} deleted"
            )
            typer.echo(
                f"  Claims:       {claim_total} total, {claim_active} active,"
                f" {claim_flagged} flagged, {claim_superseded} superseded"
            )
            typer.echo(f"  Relations:    {rel_total} total")
            typer.echo(f"  Coverage:     {coverage:.2f}% (claims / evidence)")


@db_app.command(
    "doctor",
    short_help="Run broader audit / hygiene visibility checks.",
    help=(
        "Run broader audit / hygiene visibility checks on the SQLite store. "
        "Reports drift and warnings; --strict exits non-zero on warnings and "
        "is not the explicit claim_relations migration gate."
    ),
)
@audited_command("db", "doctor")
def db_doctor(
    db: str | None = DB_OPTION,
    strict: bool = typer.Option(
        False,
        "--strict",
        help=(
            "Exit non-zero when audit warnings are present; broader audit "
            "warnings may be unrelated to explicit claim_relations migration "
            "readiness."
        ),
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    payload = doctor_database(db_path=db)
    _emit(payload, json_output=json_output)
    if strict and not payload["ok"]:
        raise typer.Exit(code=1)


@db_app.command(
    "preflight-claim-relations-unique",
    short_help="Run the read-only claim_relations migration preflight.",
    help=(
        "Run the read-only claim_relations UNIQUE/FK migration preflight. "
        "Reports canonical-target blocked/ready/already_applied readiness, "
        "backup requirement, blocking reasons, mutation boundary, and "
        "recommended steps; this command never mutates schema or data."
    ),
)
def db_preflight_claim_relations_unique(
    db: str | None = DB_OPTION,
    strict: bool = typer.Option(
        False,
        "--strict",
        help=(
            "Exit non-zero when the read-only preflight is not ok; this still "
            "never executes migration."
        ),
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    payload = preflight_claim_relations_unique_migration(db_path=db)
    _emit(payload, json_output=json_output)
    if strict and not payload["ok"]:
        raise typer.Exit(code=1)


@db_app.command("migrate")
@audited_command("db", "migrate")
def db_migrate(
    db: str | None = DB_OPTION,
    claim_relations_unique: bool = typer.Option(
        False,
        "--claim-relations-unique",
        help=(
            "Explicitly run the claim_relations UNIQUE/FK migration gate. "
            "This path reuses preflight readiness and returns an already-applied "
            "no-op receipt on migrated canonical DBs."
        ),
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """运行数据库迁移。"""
    include_explicit: set[str] = set()
    explicit_gate: dict[str, object] | None = None
    if claim_relations_unique:
        preflight = preflight_claim_relations_unique_migration(db_path=db)
        explicit_gate = {
            "requested": True,
            "migration_key": CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
            "command_flag": "--claim-relations-unique",
            "migration_registered": explicit_migration_registered(
                CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
            ),
            "executed": False,
        }
        if not preflight["resolved_db_is_canonical"]:
            payload = {
                "ok": False,
                "resolved_db_path": str(get_sqlite_db_path(db)),
                "canonical_db_path": str(canonical_db_path()),
                "legacy_db_path": str(legacy_db_path()),
                "schema_version": preflight["schema_version"],
                "preflight": preflight,
                "explicit_migration_gate": {
                    **explicit_gate,
                    "reason": (
                        "explicit claim_relations unique migration"
                        " is only allowed on canonical_db_path"
                    ),
                },
            }
            _emit(payload, json_output=json_output)
            raise typer.Exit(code=1)
        if preflight["already_applied"]:
            receipt = claim_relations_schema_receipt(db_path=db)
            payload = {
                "ok": True,
                "resolved_db_path": str(get_sqlite_db_path(db)),
                "canonical_db_path": str(canonical_db_path()),
                "legacy_db_path": str(legacy_db_path()),
                "applied_migrations": [],
                "schema_version": preflight["schema_version"],
                "preflight": preflight,
                "post_migration_audit": receipt,
                "explicit_migration_gate": {
                    **explicit_gate,
                    "executed": False,
                    "already_applied": True,
                    "reason": (
                        "claim_relations UNIQUE/FK migration is already applied on the "
                        "resolved canonical DB; no new DDL was executed"
                    ),
                },
            }
            _emit(payload, json_output=json_output)
            return
        if not preflight["ready_for_unique_migration"]:
            payload = {
                "ok": False,
                "resolved_db_path": str(get_sqlite_db_path(db)),
                "canonical_db_path": str(canonical_db_path()),
                "legacy_db_path": str(legacy_db_path()),
                "schema_version": preflight["schema_version"],
                "preflight": preflight,
                "explicit_migration_gate": {
                    **explicit_gate,
                    "reason": (
                        "preflight must report"
                        " ready_for_unique_migration=true"
                        " before explicit execution"
                    ),
                },
            }
            _emit(payload, json_output=json_output)
            raise typer.Exit(code=1)
        include_explicit.add(CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY)

    engine, applied = prepare_database(db, include_explicit=include_explicit)
    payload = {
        "ok": True,
        "resolved_db_path": str(get_sqlite_db_path(db)),
        "canonical_db_path": str(canonical_db_path()),
        "legacy_db_path": str(legacy_db_path()),
        "applied_migrations": applied,
        "schema_version": get_schema_version(engine),
    }
    if explicit_gate is not None:
        receipt = claim_relations_schema_receipt(db_path=db)
        explicit_payload = {
            **explicit_gate,
            "executed": any(
                item.get("explicit_key") == CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY for item in applied
            ),
            "already_applied": False,
        }
        if not explicit_payload["migration_registered"]:
            explicit_payload["next_step"] = (
                "explicit gate passed, but no claim_relations unique/FK DDL migration "
                "is registered yet; add the explicit-only migration in a separate slice"
            )
        payload["preflight"] = preflight
        payload["post_migration_audit"] = receipt
        payload["explicit_migration_gate"] = explicit_payload
    _emit(payload, json_output=json_output)


@db_app.command("import-legacy")
@audited_command("db", "import-legacy")
def db_import_legacy(
    source_db: Path = typer.Option(
        ...,
        "--from",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    db: str | None = DB_OPTION,
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """从旧版数据库导入 evidence 数据。"""
    prepare_database(db)
    target = get_sqlite_db_path(db)
    payload = import_legacy_database(source_db=source_db.resolve(), target_db=target)
    payload["ok"] = True
    _emit(payload, json_output=json_output)


@db_app.command("backup")
@audited_command("db", "backup")
def db_backup(
    db: str | None = DB_OPTION,
    out: Path | None = typer.Option(None, "--out"),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """备份数据库到 exports/backups 目录。"""
    payload = backup_database(db_path=db, out_path=out)
    payload["ok"] = True
    _emit(payload, json_output=json_output)


@db_app.command("restore")
@audited_command("db", "restore")
def db_restore(
    source_db: Path = typer.Option(
        ...,
        "--from",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    db: str | None = DB_OPTION,
    force: bool = typer.Option(False, "--force"),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """从备份文件恢复数据库（需 --force 确认）。"""
    if not force:
        raise typer.BadParameter("db restore is destructive; pass --force to continue")
    payload = restore_database(source_backup=source_db.resolve(), db_path=db)
    payload["ok"] = True
    _emit(payload, json_output=json_output)


@db_app.command(
    "resolve-senders",
    help="Batch-resolve WeChat senders into identity tables and bind to evidence.",
)
@audited_command("db", "resolve-senders")
def db_resolve_senders(
    db: str | None = DB_OPTION,
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Report what would change without writing.",
    ),
    batch: bool = typer.Option(
        False,
        "--batch",
        help=("Process all senders (equivalent to --offset 0 without --limit)."),
    ),
    offset: int = typer.Option(0, "--offset", min=0),
    limit: int | None = typer.Option(None, "--limit", min=1),
    status: bool = typer.Option(
        False,
        "--status",
        help="Show current sender resolution coverage stats.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    import warnings

    from openeternal.infrastructure.db.evidence_store import EvidenceStore
    from openeternal.infrastructure.db.identity_store import IdentityStore

    warnings.warn(
        "db resolve-senders is deprecated; "
        "use 'openeternal identity resolve-wechat-senders' instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    typer.echo(
        "⚠ DEPRECATED: Use 'openeternal identity resolve-wechat-senders' instead.",
        err=True,
    )

    use_scope = not (status and not dry_run)
    session_ctx = open_session_scope(db) if use_scope else open_session(db, readonly=True)
    with session_ctx as session:
        evidence_store = EvidenceStore(session)
        identity_store = IdentityStore(session)

        if status:
            _show_sender_status(evidence_store, json_output=json_output)
            raise typer.Exit(code=0)

        effective_limit = None if batch else limit
        effective_offset = offset

        rows_seen = 0
        rows_skipped = 0
        people_bound = 0
        persons_created = 0
        identities_created = 0
        aliases_created = 0
        aliases_skipped_collision = 0
        skip_reasons: dict[str, int] = {}

        for candidate in evidence_store.iter_wechat_sender_candidates(
            offset=effective_offset, limit=effective_limit
        ):
            rows_seen += 1
            if candidate.skip_reason is not None:
                rows_skipped += 1
                skip_reasons[candidate.skip_reason] = skip_reasons.get(candidate.skip_reason, 0) + 1
                if rows_seen % 5000 == 0 and not json_output:
                    typer.echo(f"  processed={rows_seen} bound={people_bound} ...")
                continue

            assert candidate.platform is not None
            assert candidate.platform_user_id is not None

            resolution = identity_store.resolve_wechat_sender(
                platform=candidate.platform,
                platform_user_id=candidate.platform_user_id,
                account_name=candidate.account_name,
                is_self=candidate.is_self,
                dry_run=dry_run,
            )
            persons_created += int(resolution.person_created)
            identities_created += int(resolution.identity_created)
            aliases_created += int(resolution.alias_created)
            aliases_skipped_collision += int(resolution.alias_skipped_collision)

            should_bind_person = resolution.person_id not in candidate.people
            if dry_run:
                people_bound += int(should_bind_person)
                continue

            if should_bind_person:
                update_result = evidence_store.update_people(
                    evidence_id=candidate.evidence_id,
                    person_key=resolution.person_id,
                )
                if update_result is None:
                    session.rollback()
                    rows_skipped += 1
                    continue
                if update_result.changed:
                    people_bound += 1

            if rows_seen % 100 == 0:
                session.commit()

        session.commit()

        result = {
            "dry_run": dry_run,
            "offset": effective_offset,
            "limit": effective_limit,
            "rows_seen": rows_seen,
            "rows_skipped": rows_skipped,
            "people_bound": people_bound,
            "persons_created": persons_created,
            "identities_created": identities_created,
            "aliases_created": aliases_created,
            "aliases_skipped_collision": aliases_skipped_collision,
            "skip_reasons": skip_reasons,
        }

        if json_output:
            typer.echo(json_dumps(result))
        else:
            lines = [f"{k}={v}" for k, v in result.items() if k != "skip_reasons"]
            if skip_reasons:
                lines.append(f"skip_reasons={skip_reasons}")
            typer.echo("\n".join(lines))


def _show_sender_status(evidence_store: EvidenceStore, *, json_output: bool) -> None:
    """Report current sender resolution coverage without mutating."""
    total = 0
    with_people = 0
    skip_counts: dict[str, int] = {}
    for candidate in evidence_store.iter_wechat_sender_candidates(limit=None):
        total += 1
        if candidate.skip_reason is not None:
            skip_counts[candidate.skip_reason] = skip_counts.get(candidate.skip_reason, 0) + 1
        elif candidate.people:
            with_people += 1
        if total >= 25000:
            break  # cap at 25k rows for status check

    result = {
        "total_sampled": total,
        "with_people_bound": with_people,
        "without_people": total - with_people,
        "coverage_pct": round(with_people / total * 100, 1) if total else 0,
        "skip_reasons": skip_counts,
    }
    if json_output:
        typer.echo(json_dumps(result))
    else:
        typer.echo(f"total_sampled={total}")
        typer.echo(f"with_people_bound={with_people}")
        typer.echo(f"without_people={total - with_people}")
        typer.echo(f"coverage_pct={result['coverage_pct']}%")
        if skip_counts:
            typer.echo(f"skip_reasons={skip_counts}")


@db_app.command(
    "audit-log",
    short_help="Show recent operation audit log entries.",
    help=(
        "Query the operation_log table for recent CLI command audit entries. "
        "Filters by --group, --status, and time window; outputs JSONL by default."
    ),
)
def db_audit_log(
    db: str | None = DB_OPTION,
    limit: int = typer.Option(20, "--limit", min=1),
    group: str | None = typer.Option(None, "--group", help="Filter by command group."),
    status: str | None = typer.Option(None, "--status", help="Filter by status (success/error)."),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Filter entries on or after this ISO date.",
    ),
    until: str | None = typer.Option(
        None,
        "--until",
        help="Filter entries on or before this ISO date.",
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:  # noqa: C901
    from openeternal.infrastructure.db.models import OperationLogORM

    with open_session_scope(db, readonly=True) as session:
        query = session.query(OperationLogORM).order_by(OperationLogORM.timestamp.desc())
        if group:
            query = query.filter(OperationLogORM.command_group == group)
        if status:
            query = query.filter(OperationLogORM.status == status)
        if since:
            query = query.filter(OperationLogORM.timestamp >= since)
        if until:
            until_ts = parse_time_filter(until, is_end=True)
            if until_ts:
                query = query.filter(OperationLogORM.timestamp <= until_ts)
        rows = query.limit(limit).all()

        entries = []
        for row in rows:
            entry = {
                "time": row.timestamp,
                "cmd": f"{row.command_group} {row.command_name}",
                "status": row.status,
                "duration_ms": row.duration_ms,
                "rows": row.rows_affected,
                "source": row.source,
            }
            if row.error_message:
                entry["error"] = row.error_message
            entries.append(entry)

        if json_output:
            for entry in entries:
                typer.echo(json_dumps(entry))
        else:
            if not entries:
                typer.echo("No audit log entries found.")
            else:
                for entry in entries:
                    parts = [
                        f"{entry['time']}",
                        f"{entry['cmd']}",
                        f"{entry['status']}",
                        f"{entry['duration_ms']}ms",
                    ]
                    if entry.get("rows") is not None:
                        parts.append(f"rows={entry['rows']}")
                    if entry.get("error"):
                        parts.append(f"error={str(entry['error'])[:80]}")
                    typer.echo(" | ".join(parts))


@db_app.command(
    "audit-log-cleanup",
    short_help="Delete operation_log entries older than N days.",
    help=(
        "Delete operation_log entries older than --days days. "
        "Default 90 days. Returns the number of deleted rows."
    ),
)
@audited_command("db", "audit-log-cleanup")
def db_audit_log_cleanup(
    db: str | None = DB_OPTION,
    days: int = typer.Option(90, "--days", min=1, help="Delete entries older than this many days."),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Report count without deleting.",
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    from datetime import datetime, timedelta, timezone

    from openeternal.infrastructure.db.models import OperationLogORM

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    cutoff_iso = utc_from_timestamp_iso(cutoff.timestamp())

    with open_session_scope(db) as session:
        query = session.query(OperationLogORM).filter(OperationLogORM.timestamp < cutoff_iso)
        count = query.count()
        if not dry_run and count > 0:
            query.delete(synchronize_session=False)
            session.commit()
        payload = {
            "ok": True,
            "days": days,
            "cutoff": cutoff_iso,
            "deleted": 0 if dry_run else count,
            "would_delete": count,
            "dry_run": dry_run,
        }
        _emit(payload, json_output=json_output)


@db_app.command(
    "cleanup-test-data",
    short_help="Remove demo/test evidence, claims, and relations.",
    help=(
        "Remove demo and test data from the database. "
        "Targets evidence with source matching demo:* or test:* patterns, "
        "and claims/relations with IDs matching demo-* or test-* patterns. "
        "Use --dry-run to preview what would be deleted."
    ),
)
@audited_command("db", "cleanup-test-data")
def db_cleanup_test_data(
    db: str | None = DB_OPTION,
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Report counts without deleting.",
    ),
    json_output: bool = typer.Option(True, "--json/--no-json"),
) -> None:
    """清理测试/演示数据（evidence, claims, relations）。"""
    from openeternal.infrastructure.db.evidence_store import EvidenceStore

    with open_session_scope(db) as session:
        evidence_store = EvidenceStore(session)

        # --- Evidence cleanup ---
        # Match evidence with source starting with "demo:" or "test:"
        ev_demo = (
            session.query(EvidenceORM)
            .filter(EvidenceORM.source.like("demo:%") | EvidenceORM.source.like("test:%"))
            .all()
        )
        ev_ids = [ev.id for ev in ev_demo]
        ev_deleted = 0
        if ev_ids and not dry_run:
            ev_deleted = evidence_store.batch_set_deleted(evidence_ids=ev_ids, deleted=True)
        elif dry_run:
            ev_deleted = len(ev_ids)

        # --- Claims cleanup ---
        claim_demo = (
            session.query(ClaimORM)
            .filter(ClaimORM.id.like("demo-%") | ClaimORM.id.like("test-%"))
            .all()
        )
        claim_deleted = 0
        if claim_demo and not dry_run:
            for claim in claim_demo:
                session.delete(claim)
            session.flush()
            claim_deleted = len(claim_demo)
        elif dry_run:
            claim_deleted = len(claim_demo)

        # --- Relations cleanup ---
        rel_demo = (
            session.query(ClaimRelationORM)
            .filter(ClaimRelationORM.id.like("demo-%") | ClaimRelationORM.id.like("test-%"))
            .all()
        )
        rel_deleted = 0
        if rel_demo and not dry_run:
            for rel in rel_demo:
                session.delete(rel)
            session.flush()
            rel_deleted = len(rel_demo)
        elif dry_run:
            rel_deleted = len(rel_demo)

        if not dry_run:
            session.commit()

        payload = {
            "ok": True,
            "dry_run": dry_run,
            "evidence_deleted": ev_deleted,
            "claims_deleted": claim_deleted,
            "relations_deleted": rel_deleted,
            "total_deleted": ev_deleted + claim_deleted + rel_deleted,
        }
        _emit(payload, json_output=json_output)
