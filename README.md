# OpenEternal

**English** · [简体中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/README.ja.md) · [Português (Brasil)](docs/i18n/README.pt-BR.md) · [Français](docs/i18n/README.fr.md) · [Русский](docs/i18n/README.ru.md)

OpenEternal is a local-first (本地优先) tool for organizing personal notes, files, and chat exports. It turns source material into structured claims, links each claim to its evidence, and lets you search or explore those connections later from a CLI, a web app, or a local MCP server.

OpenEternal is in alpha and intended for local, single-user use. The quick start below builds from source.

> **Public-release boundary:** this repository contains source code, documentation, and synthetic demo assets only. Do not commit personal notes, chat exports, databases, API keys, provider credentials, or other private records. See [the security policy](SECURITY.md) and [the contributing guide](CONTRIBUTING.md) before opening an issue or pull request.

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
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

The last command disables authentication for this demo only. Keep it on loopback and use sample data only.

The claim list prints one JSON object per line (JSON Lines). Open [the web app](http://127.0.0.1:8000) or [the API reference](http://127.0.0.1:8000/docs). To initialize without sample data, use `uv run openeternal init`. Demo data requires `--demo`; `--no-demo` remains supported. Start a new shell before switching back to your normal data directory.

To connect an MCP-compatible host, use `uv run openeternal mcp serve`. The server uses local STDIO; see the [MCP setup guide](docs/mcp_setup.en.md) for host configuration and approval boundaries.

## Data and privacy

The default SQLite database is `~/.openeternal/db/openeternal.db`. See the [usage guide](docs/USAGE.en.md) for changing the data location, configuring extraction and recall, and managing imports, backups, and migrations. Local storage does not mean all processing is offline: features that use a remote language model may send relevant content to the provider you configure.

## Documentation

- [Documentation index](docs/README.md) and [usage guide](docs/USAGE.en.md)
- [Security policy](SECURITY.md) and [third-party notices](web/public/THIRD_PARTY_NOTICES.txt)
- [Architecture](docs/architecture/overview.md), [data model](docs/api-schema.en.md), and [Web API](web/server/README.en.md)
- [MCP setup](docs/mcp_setup.en.md) and [tool inventory](docs/mcp_tools.md)
- [Workflow guides](docs/ai-workflows/README.md), [changelog](docs/CHANGELOG.en.md), and [contributing](CONTRIBUTING.md)

## Docker (optional)

[Docker Compose](docker-compose.yml) publishes only on `127.0.0.1:8000` by default and uses a Docker-managed data volume. It does not mount your host's `~/.openeternal`. Set `OPENETERNAL_HTTP_PORT` to change the host port without changing the loopback binding.

For local API use, set a non-placeholder `OPENETERNAL_API_KEY` before `docker compose up --build` and enter the key using **Authorize** in the [API reference](http://127.0.0.1:8000/docs). Admin operations also need a separately configured `OPENETERNAL_ADMIN_TOKEN`. The browser app does not yet send a Bearer token to protected routes.

To try the browser app with only built-in sample data, stop any existing instance on that port and use a separate project:

```sh
export OPENETERNAL_DOCKER_ENV=development
docker compose -p openeternal-demo build
docker compose -p openeternal-demo run --rm openeternal openeternal init --demo
docker compose -p openeternal-demo up
```

Open [the demo](http://127.0.0.1:8000). Development mode disables authentication: do not expose it beyond localhost or use it with personal data. Run `docker compose -p openeternal-demo down` to stop the demo; this keeps its volume.

## License

[MIT](LICENSE).

Third-party web components and assets: [notices](web/public/THIRD_PARTY_NOTICES.txt).
