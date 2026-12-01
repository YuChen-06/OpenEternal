"""CLI mcp command - MCP server inspection and tool listing"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import typer

from openeternal.cli.utils import JSON_OPTION
from openeternal.infrastructure.mcp.client import MCPConfigLoader
from openeternal.utils.audit import audited_command
from openeternal.utils.json import json_dumps

mcp_app = typer.Typer(
    add_completion=False,
    help="Inspect MCP server connections and list available tools.",
)


@mcp_app.command("serve")
def serve() -> None:
    """Serve OpenEternal MCP tools over local STDIO."""
    try:
        from openeternal.interfaces.mcp.server import mcp
    except ImportError:
        typer.echo("MCP dependencies missing. Install openeternal[mcp].", err=True)
        raise typer.Exit(code=1) from None

    mcp.run(transport="stdio")


async def _list_endpoint(
    config: str | None,
    server: str | None,
    timeout: int,
    json_output: bool,
    endpoint_key: str,
    call_fn: Callable[..., Any],
    empty_msg: str,
    item_key: str,
) -> None:
    """Shared logic for list-tools / list-resources / list-prompts."""
    try:
        from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK
    except ImportError:
        typer.echo(
            "mcp package not installed. Install with: pip install openeternal[mcp]",
            err=True,
        )
        raise typer.Exit(code=1) from None

    raw_config = MCPConfigLoader.load(config)
    server_configs = MCPConfigLoader.parse_server_configs(raw_config)

    if not server_configs:
        typer.echo("No MCP servers configured.", err=True)
        raise typer.Exit(code=1)

    if server:
        server_configs = [s for s in server_configs if s.name == server]
        if not server_configs:
            typer.echo(f"Server not found: {server}", err=True)
            raise typer.Exit(code=1)

    results: list[dict[str, Any]] = []

    for sc in server_configs:
        if not sc.enabled:
            continue

        client = MCPClientSDK(sc)
        server_result: dict[str, Any] = {
            "server": sc.name,
            "description": sc.description,
            endpoint_key: [],
            "error": None,
        }

        try:
            connected = await asyncio.wait_for(client.connect(), timeout=timeout)
            if not connected:
                server_result["error"] = "connection failed"
            else:
                items = await asyncio.wait_for(call_fn(client), timeout=timeout)
                server_result[endpoint_key] = items
        except TimeoutError:
            server_result["error"] = f"timed out after {timeout}s"
        except Exception as exc:
            server_result["error"] = str(exc)
        finally:
            await client.disconnect()

        results.append(server_result)

    if json_output:
        typer.echo(json_dumps(results, indent=2))
        raise typer.Exit(code=0)

    for r in results:
        typer.echo(f"Server: {r['server']}")
        if r["description"]:
            typer.echo(f"  Description: {r['description']}")
        if r["error"]:
            typer.echo(f"  Error: {r['error']}")
        elif r[endpoint_key]:
            typer.echo(f"  {endpoint_key.title()} ({len(r[endpoint_key])}):")
            for item in r[endpoint_key]:
                name = item.get(item_key, item.get("name", "?"))
                desc = item.get("description") or ""
                typer.echo(f"    - {name}: {desc}" if desc else f"    - {name}")
        else:
            typer.echo(f"  {empty_msg}")
        typer.echo("")


@mcp_app.command("list-tools")
def list_tools(
    config: str | None = typer.Option(None, "--config", help="Path to MCP config file"),
    server: str | None = typer.Option(None, "--server", help="Filter to a specific server"),
    timeout: int = typer.Option(30, "--timeout", help="Connection timeout in seconds"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List tools available from configured MCP servers."""
    asyncio.run(
        _list_endpoint(
            config,
            server,
            timeout,
            json_output,
            "tools",
            lambda c: c.list_tools(),
            "No tools available.",
            "name",
        )
    )


@mcp_app.command("list-resources")
def list_resources(
    config: str | None = typer.Option(None, "--config", help="Path to MCP config file"),
    server: str | None = typer.Option(None, "--server", help="Filter to a specific server"),
    timeout: int = typer.Option(30, "--timeout", help="Connection timeout in seconds"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List resources available from configured MCP servers."""
    asyncio.run(
        _list_endpoint(
            config,
            server,
            timeout,
            json_output,
            "resources",
            lambda c: c.list_resources(),
            "No resources available.",
            "uri",
        )
    )


@mcp_app.command("list-prompts")
def list_prompts(
    config: str | None = typer.Option(None, "--config", help="Path to MCP config file"),
    server: str | None = typer.Option(None, "--server", help="Filter to a specific server"),
    timeout: int = typer.Option(30, "--timeout", help="Connection timeout in seconds"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List prompts available from configured MCP servers."""
    asyncio.run(
        _list_endpoint(
            config,
            server,
            timeout,
            json_output,
            "prompts",
            lambda c: c.list_prompts(),
            "No prompts available.",
            "name",
        )
    )


@mcp_app.command("call-tool")
@audited_command("mcp", "call-tool")
def call_tool(
    server: str = typer.Option(..., "--server", help="Server name to call the tool on"),
    tool: str = typer.Option(..., "--tool", help="Tool name to call"),
    args_json: str | None = typer.Option(None, "--args", help="Tool arguments as a JSON string"),
    config: str | None = typer.Option(None, "--config", help="Path to MCP config file"),
    timeout: int = typer.Option(60, "--timeout", help="Call timeout in seconds"),
    retry: bool = typer.Option(False, "--retry", help="Auto-retry on connection/timeout errors"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Call a tool on a configured MCP server."""

    arguments: dict[str, Any] = {}
    if args_json:
        try:
            arguments = json.loads(args_json)
            if not isinstance(arguments, dict):
                typer.echo("--args must be a JSON object", err=True)
                raise typer.Exit(code=1)
        except json.JSONDecodeError as exc:
            typer.echo(f"Invalid JSON in --args: {exc}", err=True)
            raise typer.Exit(code=1) from None

    raw_config = MCPConfigLoader.load(config)
    server_configs = MCPConfigLoader.parse_server_configs(raw_config)

    target = None
    for sc in server_configs:
        if sc.name == server:
            target = sc
            break

    if target is None:
        typer.echo(f"Server not found: {server}", err=True)
        raise typer.Exit(code=1)

    if not target.enabled:
        typer.echo(f"Server is disabled: {server}", err=True)
        raise typer.Exit(code=1)

    async def _run() -> None:
        try:
            from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK
        except ImportError:
            typer.echo(
                "mcp package not installed. Install with: pip install openeternal[mcp]",
                err=True,
            )
            raise typer.Exit(code=1) from None

        client = MCPClientSDK(target)
        max_attempts = 2 if retry else 1

        for attempt in range(1, max_attempts + 1):
            try:
                connected = await asyncio.wait_for(client.connect(), timeout=timeout)
                if not connected:
                    if attempt < max_attempts:
                        await client.disconnect()
                        continue
                    typer.echo("Connection failed", err=True)
                    raise typer.Exit(code=1)

                result = await asyncio.wait_for(
                    client.call_tool(tool, arguments),
                    timeout=timeout,
                )

                if json_output:
                    typer.echo(json_dumps(result, indent=2))
                else:
                    content = result.get("content", [])
                    for item in content:
                        if isinstance(item, dict) and item.get("type") == "text":
                            typer.echo(item.get("text", ""))
                    if result.get("isError"):
                        typer.echo(f"Error: {result.get('error_message', 'unknown')}", err=True)
                break

            except TimeoutError:
                if attempt < max_attempts:
                    await client.disconnect()
                    continue
                typer.echo(f"Timed out after {timeout}s", err=True)
                raise typer.Exit(code=1) from None
            except Exception as exc:
                if attempt < max_attempts:
                    await client.disconnect()
                    continue
                typer.echo(f"Error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
            finally:
                await client.disconnect()

    asyncio.run(_run())


@mcp_app.command("batch")
@audited_command("mcp", "batch")
def batch_call(
    server: str = typer.Option(..., "--server", help="Server name"),
    tools_json: str = typer.Option(..., "--tools", help="JSON array of {tool, args} objects"),
    config: str | None = typer.Option(None, "--config", help="Path to MCP config file"),
    timeout: int = typer.Option(60, "--timeout", help="Call timeout in seconds"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Call multiple tools in sequence on a configured MCP server."""

    try:
        tools_list = json.loads(tools_json)
        if not isinstance(tools_list, list):
            typer.echo("--tools must be a JSON array", err=True)
            raise typer.Exit(code=1)
    except json.JSONDecodeError as exc:
        typer.echo(f"Invalid JSON in --tools: {exc}", err=True)
        raise typer.Exit(code=1) from None

    # Validate items before spawning/connecting to the server.
    for index, item in enumerate(tools_list):
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str) or not item["tool"]:
            typer.echo(f"--tools[{index}] must be an object with a non-empty 'tool' key", err=True)
            raise typer.Exit(code=1)
        if not isinstance(item.get("args", {}), dict):
            typer.echo(f"--tools[{index}].args must be an object", err=True)
            raise typer.Exit(code=1)

    raw_config = MCPConfigLoader.load(config)
    server_configs = MCPConfigLoader.parse_server_configs(raw_config)

    target = None
    for sc in server_configs:
        if sc.name == server:
            target = sc
            break

    if target is None:
        typer.echo(f"Server not found: {server}", err=True)
        raise typer.Exit(code=1)

    async def _run() -> None:
        try:
            from openeternal.infrastructure.mcp.client_sdk import MCPClientSDK
        except ImportError:
            typer.echo(
                "mcp package not installed. Install with: pip install openeternal[mcp]",
                err=True,
            )
            raise typer.Exit(code=1) from None

        client = MCPClientSDK(target)
        try:
            connected = await asyncio.wait_for(client.connect(), timeout=timeout)
            if not connected:
                typer.echo("Connection failed", err=True)
                raise typer.Exit(code=1)

            results = []
            for item in tools_list:
                tool_name = item.get("tool", "")
                tool_args = item.get("args", {})
                try:
                    result = await asyncio.wait_for(
                        client.call_tool(tool_name, tool_args),
                        timeout=timeout,
                    )
                    results.append({"tool": tool_name, "result": result})
                except Exception as exc:
                    results.append({"tool": tool_name, "error": str(exc)})

            if json_output:
                typer.echo(json_dumps(results, indent=2))
            else:
                for r in results:
                    if "error" in r:
                        typer.echo(f"  {r['tool']}: ERROR - {r['error']}")
                    else:
                        content = r["result"].get("content", [])
                        text = ""
                        for i in content:
                            if isinstance(i, dict) and i.get("type") == "text":
                                text = i.get("text", "")
                                break
                        typer.echo(f"  {r['tool']}: {text[:200]}")
        finally:
            await client.disconnect()

    asyncio.run(_run())
