# OpenEternal

![OpenEternal](docs/assets/openeternal-lockup.svg)

**English** · [简体中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/README.ja.md) · [Português (Brasil)](docs/i18n/README.pt-BR.md) · [Français](docs/i18n/README.fr.md) · [Русский](docs/i18n/README.ru.md)

OpenEternal is a local-first (本地优先) tool for turning notes, files, and chat exports into evidence-linked claims. Search and explore the result through the CLI, the local web app, or a local MCP server.

OpenEternal is alpha software for one local operator per instance. It is not a hosted multi-user service. The default SQLite database is `~/.openeternal/db/openeternal.db`.

![OpenEternal web app showing synthetic demo data](docs/assets/openeternal-demo.png)

## Quick start

Use Python 3.11+, [`uv`](https://docs.astral.sh/uv/), Node.js 24.15+ in the 24.x line, and npm from the repository root. This path builds from source, creates a temporary database containing synthetic demo data, and needs no provider credentials.

```sh
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp

DEMO_DIR="$(mktemp -d)"
trap 'rm -rf "$DEMO_DIR"' EXIT
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

Open [the local web app](http://127.0.0.1:8000) or its [API docs](http://127.0.0.1:8000/docs). Development mode disables authentication, so keep this demo on loopback and use only its synthetic data. Stop the server with `Ctrl+C`; the temporary directory is removed when the shell exits.

The CLI also supports an empty database with `uv run openeternal init`. For a local MCP client, stop the demo server and run `uv run openeternal mcp serve`. Configure Codex, Claude Code, or Claude Desktop with the [MCP setup guide](docs/mcp_setup.en.md).

## Current boundaries

- **Privacy.** Imported notes, chat exports, databases, logs, backups, screenshots, and provider responses may contain sensitive data. Remote language-model features can send relevant content to the provider you configure. Review the [security policy](SECURITY.md) and [usage guide](docs/USAGE.en.md) before using real data.
- **Web uploads.** The browser client currently has no API-key flow, so uploads and private attachment previews require an authenticated API client that sends a Bearer token. Reserve development mode for isolated synthetic data on loopback. See the [Web API reference](web/server/README.en.md).
- **Public contributions.** Use synthetic or redacted reproductions and follow the [contributing guide](CONTRIBUTING.md). Do not commit personal records, databases, credentials, or provider keys.

## Documentation

- [Documentation index](docs/README.md), [usage guide](docs/USAGE.en.md), and [architecture](docs/architecture/overview.md)
- [MCP setup](docs/mcp_setup.en.md), [tool inventory](docs/mcp_tools.md), and [Web API reference](web/server/README.en.md)
- [Workflow guides](docs/ai-workflows/README.md), [changelog](docs/CHANGELOG.en.md), and [contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md) and [third-party notices](web/public/THIRD_PARTY_NOTICES.txt)

## License

[MIT](LICENSE). Web components and assets also carry the notices in [web/public/THIRD_PARTY_NOTICES.txt](web/public/THIRD_PARTY_NOTICES.txt).
