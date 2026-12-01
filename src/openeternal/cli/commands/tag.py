from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import typer

from openeternal.cli.utils import DB_OPTION, open_session_scope
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps

tag_app = typer.Typer(
    add_completion=False,
    help="Bind evidence records to person keys.",
)


@tag_app.command("evidence")
@audited_command("tag", "evidence")
def tag_evidence(
    evidence_id: str | None = typer.Option(None, "--evidence-id"),
    person_key: str | None = typer.Option(None, "--person-key"),
    remove: bool = typer.Option(False, "--remove"),
    batch: Path | None = typer.Option(None, "--batch"),
    db: str | None = DB_OPTION,
) -> None:
    """Tag evidence with person_key (writes to Evidence.metadata_json.people).

    Usage:
      openeternal tag evidence --evidence-id <id> --person-key person:mother
      openeternal tag evidence --batch ./tags.jsonl

    Batch jsonl format (one JSON per line):
      {"evidence_id": "...", "person_key": "person:mother", "remove": false}
    """

    if batch is None:
        if not evidence_id:
            raise typer.BadParameter("--evidence-id is required when --batch is not provided")
        if not person_key:
            raise typer.BadParameter("--person-key is required when --batch is not provided")
        assert evidence_id is not None
        assert person_key is not None

    with open_session_scope(db) as session:
        store = EvidenceStore(session)

        def _apply_one(*, eid: str, pkey: str, rm: bool) -> dict[str, object]:
            try:
                result = store.update_people(evidence_id=eid, person_key=pkey, remove=rm)
                if result is None:
                    typer.echo(f"Evidence not found: {eid}", err=True)
                    raise typer.Exit(code=1)
                return {
                    "evidence_id": result.evidence_id,
                    "person_key": pkey,
                    "remove": rm,
                    "changed": result.changed,
                    "people": result.people,
                    "ok": True,
                }
            except ValueError as e:
                typer.echo(f"Data error: {e}", err=True)
                raise typer.Exit(code=2) from None
            except RuntimeError as e:
                typer.echo(f"Concurrent modification: {e}", err=True)
                raise typer.Exit(code=3) from None

        if batch is None:
            single = _apply_one(eid=cast(str, evidence_id), pkey=cast(str, person_key), rm=remove)
            typer.echo(json_dumps(single))
            raise typer.Exit(code=0)

        if not batch.exists():
            raise typer.BadParameter(f"--batch file not found: {batch}")

        applied = 0
        changed = 0
        results: list[dict[str, object]] = []
        with batch.open("r", encoding="utf-8") as f:
            for line_no, line in enumerate(f, start=1):
                raw = line.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError as e:
                    raise typer.BadParameter(f"Invalid JSON at line {line_no}: {e}") from e

                if not isinstance(item, dict):
                    raise typer.BadParameter(f"Invalid item at line {line_no}: must be JSON object")

                eid = str(item.get("evidence_id") or "").strip()
                pkey = str(item.get("person_key") or "").strip()
                rm = bool(item.get("remove", False))

                if not eid or not pkey:
                    raise typer.BadParameter(
                        f"Invalid item at line {line_no}: evidence_id/person_key required"
                    )

                result = _apply_one(eid=eid, pkey=pkey, rm=rm)
                results.append(result)
                applied += 1
                changed += 1 if result["changed"] else 0

        typer.echo(
            json_dumps(
                {
                    "ok": True,
                    "applied": applied,
                    "changed": changed,
                    "results": results,
                },
            )
        )
