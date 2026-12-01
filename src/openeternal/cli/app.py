import sys

import typer

# Ensure UTF-8 output on Windows (default GBK causes UnicodeEncodeError for CJK)
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

from openeternal.cli.commands.claim import claim_app
from openeternal.cli.commands.db import db_app
from openeternal.cli.commands.entity import entity_app
from openeternal.cli.commands.evidence import evidence_app
from openeternal.cli.commands.extract import extract_app
from openeternal.cli.commands.graph import graph_app
from openeternal.cli.commands.identity import identity_app
from openeternal.cli.commands.ingest import ingest_app
from openeternal.cli.commands.init import init_cmd
from openeternal.cli.commands.llm import llm_app
from openeternal.cli.commands.mcp import mcp_app
from openeternal.cli.commands.memory import memory_app
from openeternal.cli.commands.recall import recall_app
from openeternal.cli.commands.serve import serve_cmd
from openeternal.cli.commands.sop import sop_app
from openeternal.cli.commands.tag import tag_app
from openeternal.utils.logging_config import setup_logging

app = typer.Typer(
    add_completion=False,
    help=(
        "CLI-first personal memory tool.\n\n"
        "Current query guide:\n"
        "A find something -> evidence search/show\n"
        "B review a time period -> evidence list/search --since/--until\n"
        "C inspect a person or topic -> recall person, tag, claim, graph\n"
        "D get an evidence-backed summary/timeline -> recall person / recall person --graph"
    ),
)

app.command(name="init")(init_cmd)
app.command(name="serve")(serve_cmd)
app.add_typer(entity_app, name="entity")
app.add_typer(ingest_app, name="ingest")
app.add_typer(evidence_app, name="evidence")
app.add_typer(db_app, name="db")
app.add_typer(extract_app, name="extract")
app.add_typer(claim_app, name="claim")
app.add_typer(tag_app, name="tag")
app.add_typer(memory_app, name="memory")
app.add_typer(recall_app, name="recall")
app.add_typer(graph_app, name="graph")
app.add_typer(identity_app, name="identity")
app.add_typer(mcp_app, name="mcp")
app.add_typer(llm_app, name="llm")
app.add_typer(sop_app, name="sop")


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable debug logging output."),
    log_level: str | None = typer.Option(
        None,
        "--log-level",
        help="Log level for stderr output (DEBUG/INFO/WARNING/ERROR).",
    ),
    json_log: bool = typer.Option(
        False,
        "--json-log",
        help="Output logs as structured JSON (for production / log aggregation).",
    ),
) -> None:
    level = "DEBUG" if verbose else log_level
    setup_logging(log_level=level, json_mode=json_log)
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit(code=0)
