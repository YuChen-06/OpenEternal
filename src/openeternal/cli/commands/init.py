"""Initialize the database with optional, explicitly requested demo data."""

from __future__ import annotations

import typer

from openeternal.cli.utils import JSON_OPTION


def init_cmd(
    db: str | None = typer.Option(
        None, "--db", help="Database path (default: .openeternal/db/openeternal.db)"
    ),
    demo: bool = typer.Option(
        False, "--demo/--no-demo", help="Seed demo data only when --demo is passed."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Initialize the database schema. Demo data requires explicit opt-in.

    Examples:
        openeternal init
        openeternal init --no-demo
        openeternal init --db /tmp/test.db --demo
    """
    import json as json_mod

    from sqlalchemy import inspect

    from openeternal.infrastructure.db.connection import prepare_database
    from openeternal.infrastructure.paths import get_sqlite_db_path

    db_path = str(get_sqlite_db_path(db))

    # Step 1: create database schema
    try:
        engine, applied = prepare_database(db)
    except Exception as e:
        typer.echo(f"Error preparing database: {e}", err=True)
        raise typer.Exit(code=1) from None

    # Count tables
    inspector = inspect(engine)
    table_names = inspector.get_table_names()
    table_count = len(table_names)

    result: dict[str, object] = {
        "db_path": db_path,
        "tables": table_count,
        "migrations_applied": len(applied),
    }

    # Step 2: seed demo data if requested
    counts: dict[str, int] | None = None
    if demo:
        from openeternal.cli.demo_seed import seed_demo_data

        try:
            counts = seed_demo_data(db)
        except Exception as e:
            typer.echo(f"Error seeding demo data: {e}", err=True)
            raise typer.Exit(code=1) from None
    result["demo"] = counts

    if json_output:
        typer.echo(json_mod.dumps(result, ensure_ascii=False, indent=2))
    else:
        typer.echo(f"Database initialized: {db_path}")
        typer.echo(f"  Tables: {table_count}")
        if demo and counts:
            typer.echo(
                f"  Demo data: {counts['evidence']} evidence, "
                f"{counts['claims']} claims, {counts['relations']} relations"
            )
            typer.echo()
            typer.echo("Try these commands:")
            typer.echo("  openeternal claim list --json")
            typer.echo("  openeternal recall person --name Alice")
            typer.echo("  openeternal graph neighbors --claim-id demo-claim-001")
        else:
            typer.echo("  Demo data: skipped (use --demo to load sample data)")
