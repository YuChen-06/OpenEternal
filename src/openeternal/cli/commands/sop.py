"""SOP management commands."""

from __future__ import annotations

from pathlib import Path

import typer

from openeternal.cli.utils import DB_OPTION, JSON_OPTION, open_session_scope
from openeternal.infrastructure.db.sop_store import SopStore
from openeternal.infrastructure.paths import get_sqlite_db_path
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps

sop_app = typer.Typer(
    add_completion=False,
    help="Manage and audit Standard Operating Procedures.",
)

def _sops_dir(module_path: Path) -> Path:
    """Find packaged SOPs, or use the canonical docs in a source checkout."""
    commands_path = module_path.resolve()
    package = commands_path.parents[2]
    packaged = package / "_sops"
    if packaged.is_dir():
        return packaged

    # Do not discover arbitrary parent-directory docs from an installed wheel.
    checkout = commands_path.parents[4]
    if package == checkout / "src" / "openeternal" and (checkout / "pyproject.toml").is_file():
        return checkout / "docs" / "sops"
    return packaged


SOPS_DIR = _sops_dir(Path(__file__))


def _parse_sop_frontmatter(filepath: Path) -> dict | None:
    """Parse YAML frontmatter from a SOP file."""
    import re

    text = filepath.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        return None

    result: dict = {}
    for line in match.group(1).split("\n"):
        kv = re.match(r"^(\w[\w_-]*):\s*(.*)", line)
        if kv and not line.startswith(" "):
            key, value = kv.group(1), kv.group(2).strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            elif value == "true":
                value = True
            elif value == "false":
                value = False
            else:
                try:
                    value = int(value)
                except ValueError:
                    try:
                        value = float(value)
                    except ValueError:
                        pass  # keep as string
            result[key] = value
    return result


@sop_app.command("list")
@audited_command("sop", "list")
def sop_list(
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """List all SOPs with their governance metadata and latest execution status."""
    resolved_db = db or str(get_sqlite_db_path(db))
    sop_files = sorted(SOPS_DIR.glob("*.md"))
    sop_files = [f for f in sop_files if f.name != "README.md"]

    with open_session_scope(resolved_db) as session:
        store = SopStore(session)
        entries = []
        for filepath in sop_files:
            meta = _parse_sop_frontmatter(filepath) or {}
            sop_id = meta.get("sop_id", filepath.stem)
            latest = store.get_latest(sop_id)
            stats = store.get_stats(sop_id)
            entries.append(
                {
                    "sop_id": sop_id,
                    "title": meta.get("title", ""),
                    "version": meta.get("version", 0),
                    "confidence": meta.get("confidence"),
                    "last_verified_at": meta.get("last_verified_at"),
                    "last_run_at": latest.run_at if latest else None,
                    "last_run_status": latest.status if latest else None,
                    "total_runs": stats.get("total_runs", 0),
                }
            )

        if json_output:
            typer.echo(json_dumps(entries, indent=2))
        else:
            if not entries:
                typer.echo("No SOPs found.")
                return
            for e in entries:
                conf = f" conf={e['confidence']}" if e["confidence"] is not None else ""
                last = f" last={e['last_run_status'] or 'never'}"
                runs = f" runs={e['total_runs']}"
                typer.echo(f"  {e['sop_id']}: {e['title']}{conf}{last}{runs}")


@sop_app.command("audit")
@audited_command("sop", "audit")
def sop_audit(
    sop_id: str = typer.Argument(..., help="SOP ID to audit"),
    db: str | None = DB_OPTION,
    limit: int = typer.Option(10, "--limit"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Show detailed execution history for a SOP."""
    resolved_db = db or str(get_sqlite_db_path(db))

    with open_session_scope(resolved_db) as session:
        store = SopStore(session)
        executions = store.list_executions(sop_id, limit=limit)
        stats = store.get_stats(sop_id)

        if json_output:
            payload = {
                "stats": stats,
                "executions": [
                    {
                        "id": e.id,
                        "run_at": e.run_at,
                        "status": e.status,
                        "duration_s": e.duration_s,
                        "steps_completed": e.steps_completed,
                        "steps_total": e.steps_total,
                        "evidence_count": e.evidence_count,
                        "error_message": e.error_message,
                    }
                    for e in executions
                ],
            }
            typer.echo(json_dumps(payload, indent=2))
        else:
            typer.echo(f"SOP: {sop_id}")
            typer.echo(f"  Total runs: {stats.get('total_runs', 0)}")
            typer.echo(f"  Success rate: {stats.get('success_rate', 0):.0%}")
            last_at = stats.get("last_run_at", "never")
            last_st = stats.get("last_status", "n/a")
            typer.echo(f"  Last run: {last_at} ({last_st})")
            if executions:
                typer.echo("\n  Recent executions:")
                for e in executions:
                    err = f" ERROR: {e.error_message}" if e.error_message else ""
                    typer.echo(
                        f"    {e.run_at} {e.status} "
                        f"steps={e.steps_completed}/{e.steps_total} "
                        f"dur={e.duration_s:.1f}s{err}"
                    )
