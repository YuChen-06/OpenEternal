# Architecture Overview (L2)

English · [简体中文](overview.zh-CN.md)

> Current architecture map. Runtime route/tool counts should be recomputed from the assembled app/server objects rather than taken from this doc; historical operator counts do not belong here.

## Goals

- Local-first evidence and knowledge storage.
- Traceable path from Evidence to Claim to Recall/Graph.
- SQLite default runtime with explicit backup/restore safety.
- One application-service boundary reused where practical by CLI, FastAPI, and MCP.

## Runtime components

- `src/openeternal/core/`: domain policies for extraction, graph, recall, memory, chat, and safety.
- `src/openeternal/interfaces/service.py`: `ServiceContext` application-service facade.
- `src/openeternal/cli/`: Typer commands, including `openeternal serve` and `openeternal mcp serve`.
- `src/openeternal/interfaces/mcp/`: FastMCP local STDIO adapter.
- `web/server/`: FastAPI adapter and packaged SPA static serving.
- `web/src/`: React/Vite frontend.
- `src/openeternal/infrastructure/`: SQLite stores/migrations, config, LLM, MCP client, logging.
- `src/openeternal/adapters/`: source adapters such as local media, Obsidian, WeChat, and mem0.

Runtime route/tool counts must be recomputed from the assembled FastAPI app and MCP server; file or decorator counts are not contracts.

## Data flow

```text
Source adapters
    |
    v
Evidence store -> extraction/safety -> Claims -> graph relations
       |                              |
       +------------- recall --------+

Domain + application services
       |             |              |
      CLI         FastAPI        MCP STDIO
```

Target rule: protocol adapters own parsing, permission checks, and error mapping; domain/application services own business validation, transactions, and persistence. Current gaps are explicit in the [agent integration boundary](agent-integration-boundary.en.md); some Web routes still use session/store directly, and MCP audit logging writes outside `ServiceContext`.

## Storage

Default data root: `~/.openeternal/` (override with `OPENETERNAL_DATA_DIR`).

```text
~/.openeternal/
  db/openeternal.db
  exports/backups/
  logs/
  sources/
  state/
  vector/
```

- SQLite is the canonical local DB.
- Versioned migrations live in [migrations.py](../../src/openeternal/infrastructure/db/migrations.py).
- Connections enable foreign keys, WAL, busy timeout, and normal synchronous mode.
- File-level restore/import invalidates cached DB runtimes before replacement.
- Restore validates a staging copy, creates a pre-restore safety backup, then atomically replaces the target.
- Probe/shadow DBs and reports are runtime artifacts, not current capability truth sources.

## Main data contracts

- `evidence`: immutable-source-oriented raw records plus metadata and soft-delete state.
- `claim`: structured conclusions with evidence references, confidence, state, and memory fields.
- `claim_relations`: directed graph edges with provenance and confidence.
- Identity: `user`, `person`, `platform_identity`, `person_alias`.
- Conversation/memory/audit tables support Chat, memory lifecycle, and operation history.

Evidence/Claim JSON fields remain application-validated; not every JSON shape is enforced by SQLite. Database migrations must remain explicit and versioned.

## Public adapters

### CLI

Primary operator surface. Package entry point is `openeternal`. Public commands must be validated from a built wheel, not only an editable checkout.

### Web

`openeternal serve` starts FastAPI and packaged frontend assets. Source development may use uvicorn/Vite directly; published setup must not depend on repository paths.

### MCP

`openeternal mcp serve` provides local STDIO only. Exact tool inventory, approval policy, and known risks are documented in [MCP tools](../mcp_tools.md), [MCP setup](../mcp_setup.en.md), and the [tool contract matrix](../mcp/tool-contract-matrix.en.md).

Remote MCP, OAuth, multi-user hosting, plugins, and multi-provider Chat are not provided yet.

## Verification boundary

- Backend/governance: `uv run pytest -q` and `uv run python scripts/run_governance_checks.py`.
- Frontend: Vitest and production build.
- Artifact: wheel content check and clean-environment smoke for CLI/Web/SPA/MCP.
- Data safety: deep backup/restore round trip and injected replacement failure.
