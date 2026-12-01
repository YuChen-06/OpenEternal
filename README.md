# OpenEternal

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![CI](https://github.com/YuChen-06/OpenEternal/actions/workflows/ci.yml/badge.svg)](https://github.com/YuChen-06/OpenEternal/actions/workflows/ci.yml)

> OpenEternal is a local-first personal memory organization tool. It turns raw evidence (notes, chat exports, files) into structured, evidence-backed claims, links them in a graph, and lets you recall them later through a CLI, a web app, or an MCP server for AI agents. All data stays in a local SQLite database that you own.
>
> OpenEternal 是本地优先的个人记忆整理工具。它把原始证据（笔记、聊天记录、文件）整理成带证据支撑的结构化结论（claim），用图谱把它们关联起来，并支持通过 CLI、Web 应用或 MCP server（供 AI agent 调用）检索。所有数据保存在你本地的 SQLite 数据库中。

---

## Features

- **CLI** — full command surface for ingest, extraction, recall, graph, and memory operations
- **Web API + React frontend** — FastAPI backend with a Vite/React/Tailwind/shadcn-ui frontend, zh/en support
- **MCP server** — local STDIO server exposing read/write tools to MCP-compatible AI hosts (Claude Desktop, Claude Code, Codex)
- **Evidence ingestion** — local files, text, WeChat chat exports
- **Claim extraction** — LLM-powered, with context windows and auto-grouping by person
- **Graph linking** — claim relations, neighbor queries, conflict and path explanations
- **Multi-layer memory** — working/promote/demote/dream lifecycle with confidence decay
- **Database governance** — versioned migrations, doctor/health checks, backup and restore
- **LLM providers** — DeepSeek, Ollama, OpenAI-compatible endpoints, and others via LiteLLM

**Data flow**: Evidence -> Claim -> Recall / Graph -> Memory

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Node.js 20+ and npm (only needed to build the frontend)

## Install from source

OpenEternal is not published to PyPI yet. Install it from a clone:

```bash
git clone https://github.com/YuChen-06/OpenEternal.git
cd OpenEternal

# 1. Build the frontend first — the Python package ships the built SPA
cd web && npm ci && npm run build && cd ..

# 2. Install the Python package with the extras you need
uv sync --extra web --extra mcp
```

- `web` extra: FastAPI + uvicorn (needed for `openeternal serve`)
- `mcp` extra: FastMCP (needed for `openeternal mcp serve`)
- `all` extra: everything (`dev`, `llm`, `mcp`, `web`)

## Quick start

```bash
# Initialize the database and seed demo data
uv run openeternal init --demo

# Start the web server (serves the API and the built frontend)
uv run openeternal serve
```

- **Web app**: `http://127.0.0.1:8000`
- **API docs (Swagger)**: `http://127.0.0.1:8000/docs`

Demo data seeds 5 evidence records, 12 claims, and 3 graph relations.

Try a few CLI commands once the database is initialized:

```bash
openeternal claim list --json
openeternal recall person --name Alice
openeternal graph neighbors --claim-id <id>
openeternal evidence search --query "keyword"
```

### Stopping the server

- Press `Ctrl+C` in the terminal running `openeternal serve` — works on all platforms.
- Alternatively, find and kill the process bound to your port:
  - Linux/macOS: `lsof -i :8000` then `kill <PID>`
  - Windows: `netstat -ano | findstr :8000` then `taskkill /PID <PID> /F`

## Configuration

OpenEternal uses a layered configuration system:

1. `.openeternal/config.toml` — primary application settings (rate limits, extraction defaults, pagination limits, dream/memory decay). Manage it via the Web UI (Settings -> TOML Editor) or `openeternal init`.
2. Environment variables — secrets and deployment overrides. Copy `.env.example` to `.env` and fill in real values (never commit real secrets):
   - `OPENETERNAL_*_API_KEY` — LLM/provider API keys
   - `OPENETERNAL_ENV` — `development` or `production`
   - `OPENETERNAL_CORS_ORIGINS` — allowed CORS origins
   - `HTTP_PROXY` / `HTTPS_PROXY` — network proxy

### Data directory

Default data root: `~/.openeternal/` in your home directory. Set `OPENETERNAL_DATA_DIR` to use another location (it must be under your home directory or the current directory); set `OPENETERNAL_DB_PATH` to point at a specific database file.

```
~/.openeternal/
  db/          # SQLite database (.openeternal/db/openeternal.db)
  state/       # Incremental sync state
  exports/     # Exports + backups
  logs/        # Logs (10MB rotation)
  sources/     # Raw data sources
  vector/      # Vector store
```

本地优先：所有数据默认只写入你本机用户目录下的 `~/.openeternal/`，核心数据库文件是 `.openeternal/db/openeternal.db`（即 `~/.openeternal/db/openeternal.db`）。

## MCP server

OpenEternal can act as a local MCP server for AI hosts such as Claude Desktop, Claude Code, or Codex, exposing tools for recall, claim search, graph queries, evidence ingestion, and tagging.

```bash
uv sync --extra mcp
openeternal mcp serve
```

See [docs/mcp_setup.md](docs/mcp_setup.md) for host configuration (Codex, Claude Code, Claude Desktop) and [docs/mcp_tools.md](docs/mcp_tools.md) for the tool inventory and approval policy.

## Docker

```bash
docker compose up
```

This builds the frontend (`node:20-slim`), then the Python image, and runs `openeternal serve --host 0.0.0.0 --port 8000`. Data persists to `~/.openeternal` on the host (see `docker-compose.yml`).

## Development

```bash
# Install all extras (dev, llm, mcp, web)
uv sync --all-extras

# Run tests and governance checks
uv run pytest -q
uv run python scripts/run_governance_checks.py
```

Frontend:

```bash
cd web
npm install
npm run dev     # Vite dev server on :5173, proxies /api to :8000
npm run test    # Vitest
npm run lint    # ESLint
npm run build   # production build -> web/dist/
```

Run the backend separately for frontend development:

```bash
export OPENETERNAL_ENV=development
uv run uvicorn web.server.main:app --reload --host 0.0.0.0 --port 8000
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.

## Project layout

```
src/openeternal/   # Python package: CLI, core domain logic, infrastructure, adapters
web/                # FastAPI backend (web/server/) + React frontend (web/src/)
tests/              # Unit, integration, and manual test suites
scripts/            # Governance, maintenance, and smoke-test scripts
evals/              # Retrieval/contradiction eval harness and reports
docs/               # User-facing documentation
```

## Documentation

- Usage guide: [docs/USAGE.md](docs/USAGE.md)
- Documentation index: [docs/README.md](docs/README.md)
- AI workflows (extraction, memory, graph, DB maintenance): [docs/ai-workflows/](docs/ai-workflows/)
- Architecture: [docs/architecture/overview.md](docs/architecture/overview.md)
- MCP setup: [docs/mcp_setup.md](docs/mcp_setup.md)
- MCP tool inventory: [docs/mcp_tools.md](docs/mcp_tools.md)
- Changelog: [docs/CHANGELOG.md](docs/CHANGELOG.md)

## License

MIT — see [LICENSE](LICENSE).
