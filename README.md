# OpenEternal

![OpenEternal](docs/assets/openeternal-lockup.svg)

**English** · [简体中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/README.ja.md) · [Português (Brasil)](docs/i18n/README.pt-BR.md) · [Français](docs/i18n/README.fr.md) · [Русский](docs/i18n/README.ru.md)

OpenEternal is a local-first (本地优先) tool for turning notes, files, and chat exports into evidence-linked claims. Search and explore the result through the CLI, the local web app, or a local MCP server.

OpenEternal is alpha software for one local operator per instance. It is not a hosted multi-user service. The default SQLite database is `~/.openeternal/db/openeternal.db`.

![OpenEternal web app showing synthetic demo data](docs/assets/openeternal-demo.png)

## Quick start

### Install the Alpha release

Download the [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) and [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS) from the immutable [v0.2.0 Alpha GitHub prerelease](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0). In the download directory, with a fresh Python 3.11+ virtual environment active, compute the wheel hash.

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

Once the SHA-256 matches the wheel entry in `SHA256SUMS` (`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`), install the local wheel.

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

Omit `[web,mcp]` for CLI-only use. The `web` extra enables `openeternal serve` with the bundled frontend. The `mcp` extra enables `openeternal mcp serve` over local STDIO.

### From source for development

Use Python 3.11+, [`uv`](https://docs.astral.sh/uv/), Node.js 24.15+ in the 24.x line, and npm. Run these commands from the root of a fresh checkout in a dedicated shell. The demo uses synthetic data and needs no provider credentials.

```sh
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp

DEMO_DIR="$(mktemp -d "$PWD/.openeternal-demo.XXXXXX")" || exit 1
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir "$DEMO_DIR/home" || exit 1
export HOME="$DEMO_DIR/home"
unset OPENETERNAL_QDRANT_PATH OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH OPENETERNAL_MCP_CONFIG_PATH
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

Open [the local web app](http://127.0.0.1:8000) or its [API docs](http://127.0.0.1:8000/docs). Development mode bypasses Bearer authentication for ordinary API routes. Keep the demo on loopback and use only its synthetic data. Stop the server with `Ctrl+C`. Exiting the demo shell removes the temporary directory.

The CLI also supports an empty database with `uv run openeternal init`. To use the synthetic data from Codex, Claude Code, or Claude Desktop, follow the [MCP setup guide](docs/mcp_setup.en.md) so the client starts `openeternal mcp serve` over STDIO. Set `OPENETERNAL_DATA_DIR` and `OPENETERNAL_DB_PATH` for the server to the same demo paths, and keep the demo shell open while using it.

## Current boundaries

- **Privacy.** Imported notes, chat exports, databases, logs, backups, screenshots, and provider responses may contain sensitive data. Remote language-model features can send relevant content to the provider you configure. Review the [security policy](SECURITY.md) and [usage guide](docs/USAGE.en.md) before using real data.
- **Web API access.** Uploads and private file access require a valid Bearer token in both development and production. The browser app lacks an API-key flow. Use a client that sends the Bearer token for those file routes in either mode and for all protected API routes in production. See the [Web API reference](web/server/README.en.md).
- **Public contributions.** Use synthetic or redacted reproductions and follow the [contributing guide](CONTRIBUTING.md). Do not commit personal records, databases, credentials, or provider keys.

## Documentation

- [Documentation index](docs/README.md), [usage guide](docs/USAGE.en.md), and [architecture](docs/architecture/overview.md)
- [MCP setup](docs/mcp_setup.en.md), [tool inventory](docs/mcp_tools.md), and [Web API reference](web/server/README.en.md)
- [Workflow guides](docs/ai-workflows/README.md), [changelog](docs/CHANGELOG.en.md), and [contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md) and [third-party notices](web/public/THIRD_PARTY_NOTICES.txt)

## Docker (optional)

[Docker Compose](docker-compose.yml) publishes to `127.0.0.1:8000` by default and stores data in a Docker-managed volume. `OPENETERNAL_HTTP_PORT` changes the host port. For production API access, set `OPENETERNAL_API_KEY` before running `docker compose up --build`. Admin operations also require a separately configured `OPENETERNAL_ADMIN_TOKEN` sent in `X-Admin-Token`.

To try the browser app with synthetic data, choose an unused Compose project name and keep the default loopback binding. These commands use `openeternal-demo` as the project name.

```sh
export OPENETERNAL_DOCKER_ENV=development
docker compose -p openeternal-demo build
docker compose -p openeternal-demo run --rm openeternal openeternal init --demo
docker compose -p openeternal-demo up
```

Open the [local demo](http://127.0.0.1:8000). Run `docker compose -p openeternal-demo down` to stop it. The data volume persists.

## License

[MIT](LICENSE). Web components and assets also carry the notices in [web/public/THIRD_PARTY_NOTICES.txt](web/public/THIRD_PARTY_NOTICES.txt).
