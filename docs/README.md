# OpenEternal Docs

For a quick start in your preferred language, see [English](../README.md), [简体中文](i18n/README.zh-CN.md), [日本語](i18n/README.ja.md), [Português (Brasil)](i18n/README.pt-BR.md), [Français](i18n/README.fr.md), or [Русский](i18n/README.ru.md). These are translated entry points, not full translations of the reference guides below.

| Doc | Purpose |
|---|---|
| [USAGE.md](USAGE.md) | Full CLI usage guide: install, data layout, quick start, database management, WeChat sync, recall/graph cheatsheet, troubleshooting |
| [mcp_setup.md](mcp_setup.md) | How to configure OpenEternal as an MCP server for Codex, Claude Code, and Claude Desktop |
| [mcp_tools.md](mcp_tools.md) | Public inventory of the MCP tools exposed by `openeternal mcp serve` |
| [mcp/tool-contract-matrix.md](mcp/tool-contract-matrix.md) | Per-tool risk, idempotency, and test coverage matrix for the MCP server |
| [api-schema.md](api-schema.md) | Evidence / Claim / Identity data model and the adapter boundary used to integrate with mem0-style memory engines |
| [architecture/overview.md](architecture/overview.md) | High-level architecture: runtime components, data flow, storage layout, public adapters |
| [architecture/agent-integration-boundary.md](architecture/agent-integration-boundary.md) | Boundary between domain/application services and the CLI, FastAPI, and MCP adapters |
| [ai-workflows/](ai-workflows/) | Reusable workflow summaries (evidence ingestion, claim extraction, memory lifecycle, graph operations, database maintenance) for agents and operators |
| [eval-metrics.md](eval-metrics.md) | Metric definitions used by the retrieval regression and contradiction-probe eval harness |
| [CHANGELOG.md](CHANGELOG.md) | Notable changes across releases |

See also: [web/server/README.md](../web/server/README.md) for the Web API route reference, [evals/README.md](../evals/README.md) for the eval harness, and [tests/manual/README.md](../tests/manual/README.md) for manual/live test runners.
