# OpenEternal MCP Setup Guide

[简体中文（原文）](mcp_setup.md)

> The server only supports local STDIO. Historical transport support in the bundled MCP client does not mean that the server exposes SSE or HTTP.

## Install from the v0.2.0 wheel

For the published Alpha release, download the wheel and `SHA256SUMS` from the [v0.2.0 release](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0), verify the recorded SHA-256, and install the optional extras:

```bash
python -m pip install './openeternal-0.2.0-py3-none-any.whl[web,mcp]'
openeternal mcp serve
```

This is the installed-wheel path. Do not use the source-checkout `uv run` command below unless you are developing from a checkout. The v0.2.0 release is an immutable Alpha tag; later main-branch documentation changes do not modify that tag.

## Install and start

Follow the [source quickstart](../README.md#from-source-for-development) to build the frontend and install the `mcp` extra. From the repository root, check that the local STDIO server starts:

```bash
uv run --no-sync openeternal mcp serve
```

To try the demo, follow the quickstart and set an isolated data directory. Do not load demo data into an existing database. Keep stdout free of extra log output in the server process because it carries the STDIO protocol.

In the examples below, the MCP host must find `openeternal` on its PATH. If you created an environment with `uv sync`, set `command` to the absolute path of the executable in that environment (macOS/Linux: `.venv/bin/openeternal`; Windows: `.venv\\Scripts\\openeternal.exe`; escape backslashes in JSON). Do not assume a desktop host inherits the virtual environment activated in your terminal.

The default database is `.openeternal/db/openeternal.db` under the user's home directory. For a separate workspace data directory, set `OPENETERNAL_DATA_DIR` in the environment the MCP host uses to launch the server. Choose a fresh directory under the user's home or the server's working directory. SQLite defaults to `db/openeternal.db` within that directory; `OPENETERNAL_DB_PATH` overrides only the SQLite path. If SQLite, Qdrant, or local media cursor overrides are already set, verify that none point to another instance's data.

## Codex

Add this to the project-level `.codex/config.toml` or the user-level `~/.codex/config.toml`:

```toml
[mcp_servers.openeternal]
command = "openeternal"
args = ["mcp", "serve"]
```

Verify it:

```bash
codex mcp list
```

Inside Codex, use `/mcp` to inspect the tools. Start with a read tool such as `eternal_claim_list`. Keep write tools subject to approval on every call.

## Claude Code

Project-level `.mcp.json`:

```json
{
  "mcpServers": {
    "openeternal": {
      "command": "openeternal",
      "args": ["mcp", "serve"]
    }
  }
}
```

Verify:

```bash
claude mcp list
```

Inside Claude Code, use `/mcp` to inspect connections and tools. When using the server in a workspace for the first time, verify workspace trust and the executable path.

## Claude Desktop

macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`

Windows: `%APPDATA%\\Claude\\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "openeternal": {
      "command": "openeternal",
      "args": ["mcp", "serve"]
    }
  }
}
```

Quit Claude Desktop completely and reopen it to apply the configuration.

## Tool approval policy

- Allow the following read paths by default: `eternal_claim_list`, `eternal_evidence_search`, the four graph read tools, and `eternal_recall_person` with `track_access=false`.
- Require approval on every call: `eternal_ingest_file`, `eternal_tag_person`, `eternal_claim_add`, and `eternal_graph_add_relation`.
- `eternal_recall_person(track_access=true)` writes application state. The host should deny it unless that specific write has been approved. The STDIO server does not enforce host approval.
- Restore, delete, and purge are not available through MCP.
- STDIO has no remote authentication layer. Its boundary depends on the local account, workspace trust, host approval, and database file permissions.

The server currently does not enforce an upper bound for `eternal_evidence_search(limit)`. Hosts and integrations must clamp `limit` before invoking it; this is a host-side safety boundary, not a server-side guarantee.

For all tools, see the [tool inventory](mcp_tools.md). For risks, idempotence, tests, and known gaps, see the [contract matrix](mcp/tool-contract-matrix.en.md).

## Bundled MCP client CLI

These commands connect to external MCP servers configured in `config.toml`. They are not aliases for calling the OpenEternal server:

```bash
openeternal mcp list-tools --server <name>
openeternal mcp list-resources --server <name>
openeternal mcp list-prompts --server <name>
openeternal mcp call-tool --server <name> --tool <tool_name> --args '{"key":"value"}'
openeternal mcp batch --server <name> --tools '[{"tool":"<tool_name>","args":{}}]'
```

## Troubleshooting

1. If `openeternal mcp serve` reports a missing dependency, return to the source checkout and run `uv sync --locked --extra web --extra mcp` as described in the installation steps.
2. If the host cannot find `openeternal`, use its absolute executable path from the current virtual environment in the host's configuration.
3. For a database error, run `openeternal db status` to check the data directory and database path.
4. If a tool cannot read a file, check that the path is inside a permitted root. Do not extend access to untrusted directories.

`fastmcp run src/openeternal/interfaces/mcp/server.py` is for debugging a source checkout, not release configuration.
