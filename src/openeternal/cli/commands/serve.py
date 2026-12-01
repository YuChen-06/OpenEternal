from __future__ import annotations

import typer


def serve_cmd(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host."),
    port: int = typer.Option(8000, "--port", min=1, max=65535, help="Bind port."),
) -> None:
    """Serve the Web API and packaged frontend."""
    try:
        import uvicorn
    except ImportError:
        typer.echo("Web dependencies missing. Install openeternal[web].", err=True)
        raise typer.Exit(code=1) from None

    uvicorn.run("web.server.main:app", host=host, port=port)
