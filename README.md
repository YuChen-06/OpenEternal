# OpenEternal

**English** · [简体中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/README.ja.md) · [Português (Brasil)](docs/i18n/README.pt-BR.md) · [Français](docs/i18n/README.fr.md) · [Русский](docs/i18n/README.ru.md)

OpenEternal is a local-first (本地优先) tool for organizing personal notes, files, and chat exports. It turns source material into structured claims, links each claim to its evidence, and lets you search or explore those connections later from a CLI, a web app, or a local MCP server.

- **Collect and trace.** Import text, files, and WeChat exports. Use the configured language model to extract claims that point back to their sources.
- **Recall and connect.** Search evidence, revisit claims about a person, and explore relationships or contradictions in the graph.
- **Manage your database.** Check its health, back it up, and restore it using the CLI. The web app is available in English and Simplified Chinese.

## Quick start

From the repository root, use Python 3.11+ and `uv`. To build the web app, use npm with Node.js 24 LTS (24.15.0 or newer within the 24.x line).

```sh
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
```

Try the built-in demo in a separate directory, then start the web app. This example does not import your personal data:

```sh
export OPENETERNAL_DATA_DIR="$PWD/.openeternal/demo"
export OPENETERNAL_DB_PATH="$OPENETERNAL_DATA_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
uv run openeternal serve
```

The claim list prints one JSON object per line (JSON Lines). Open [the web app](http://127.0.0.1:8000) or [the API reference](http://127.0.0.1:8000/docs). Use `uv run openeternal init --no-demo` instead if you want to initialize without sample data. Start a new shell before switching back to your normal data directory.

To connect an MCP-compatible host, use `uv run openeternal mcp serve`. The server uses local STDIO; see the [MCP setup guide](docs/mcp_setup.en.md) for host configuration and approval boundaries.

## Data and privacy

The default SQLite database is `~/.openeternal/db/openeternal.db`. See the [usage guide](docs/USAGE.en.md) for changing the data location, configuring extraction and recall, and managing imports, backups, and migrations. Local storage does not mean all processing is offline: features that use a remote language model may send relevant content to the provider you configure.

## Documentation

- [Documentation index](docs/README.md) and [usage guide](docs/USAGE.en.md)
- [Architecture](docs/architecture/overview.md), [data model](docs/api-schema.en.md), and [Web API](web/server/README.en.md)
- [MCP setup](docs/mcp_setup.en.md) and [tool inventory](docs/mcp_tools.md)
- [Workflow guides](docs/ai-workflows/README.md), [changelog](docs/CHANGELOG.en.md), and [contributing](CONTRIBUTING.md)

The [Docker Compose configuration](docker-compose.yml) builds and starts the app with `docker compose up --build`. It publishes port 8000 and mounts the host’s `~/.openeternal` directory. Review the port binding and mount before using it with personal data.

## License

[MIT](LICENSE).
