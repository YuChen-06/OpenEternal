"""CLI entity commands — entity_key 列表与统计。"""

from __future__ import annotations

import typer
from sqlalchemy import func

from openeternal.cli.utils import DB_OPTION, JSON_OPTION, open_session_scope
from openeternal.infrastructure.db.models import ClaimORM
from openeternal.utils.json import json_dumps

entity_app = typer.Typer(
    add_completion=False,
    help="List and inspect entities (person, user, topic, etc.)",
)


@entity_app.command("list")
def list_entities(
    namespace: str | None = typer.Option(
        None, "--namespace", help="Filter by namespace prefix (person, user, topic)"
    ),
    state: str | None = typer.Option(
        "active", "--state", help="Filter by claim state (active, flagged, etc.)"
    ),
    limit: int = typer.Option(50, "--limit"),
    db: str | None = DB_OPTION,
    json_output: bool = JSON_OPTION,
) -> None:
    """列出所有 entity_key 及其 claim 数量。"""
    with open_session_scope(db, readonly=True) as session:
        query = (
            session.query(
                ClaimORM.entity_key,
                func.count(ClaimORM.id).label("claim_count"),
            )
            .group_by(ClaimORM.entity_key)
            .order_by(func.count(ClaimORM.id).desc())
        )

        if state:
            query = query.filter(ClaimORM.state == state)
        if namespace:
            query = query.filter(ClaimORM.entity_key.like(f"{namespace}:%"))

        rows = query.limit(limit).all()

        if json_output:
            for entity_key, count in rows:
                typer.echo(
                    json_dumps(
                        {"entity_key": entity_key, "claim_count": count},
                    )
                )
        else:
            typer.echo("ENTITY_KEY\tCLAIMS")
            for entity_key, count in rows:
                typer.echo(f"{entity_key}\t{count}")
