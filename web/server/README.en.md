# OpenEternal Web Server

[简体中文（原文）](README.md)

The FastAPI backend serves the React/Vite frontend. The tables below list 86 operations, counting each HTTP method and path once. See the running server's [OpenAPI docs](http://127.0.0.1:8000/docs) for request parameters and schemas. Web API SSE is separate from MCP server transport.

## Local development

From the repository root, run:

```bash
uv sync --locked --extra web
uv run --no-sync uvicorn web.server.main:app --reload --host 127.0.0.1 --port 8000
```

In a separate terminal, run `npm ci` and `npm run dev` from `web/`. [`vite.config.ts`](../vite.config.ts) proxies `/api` to `http://localhost:8000` by default. Use `VITE_API_TARGET` to override it.

## Authentication and permissions

- `/api/health` is public. Ordinary API routes require Bearer authentication in production and bypass it in development (`OPENETERNAL_ENV=development`).
- `POST /api/upload` and `GET /api/files/{filename}` require a valid Bearer token in both modes. Set `OPENETERNAL_API_KEY` for a stable key and send it as `Authorization: Bearer <key>`. The browser app lacks an API-key flow. Use a client that sends the Bearer token for these file routes in either mode and for all protected API routes in production.
- Routes marked “Yes” have a separate admin check. Configure `OPENETERNAL_ADMIN_TOKEN` and send it in `X-Admin-Token`. Development bypasses this check only when no admin token is configured. Production requires a configured admin token.
- Keep development on loopback and use synthetic data in an isolated database and data directory. See the [usage guide](../../docs/USAGE.en.md).

## API endpoints

### Health

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/health` | Check API and database connectivity. | — |

### Recall / Person

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/persons/{name}/card` | Get a person's memory card. | — |
| POST | `/api/recall/feedback` | Record feedback for recall quality. | — |
| POST | `/api/ingest` | Import a server-side file inside the data directory into the Evidence store using JSON. | Yes |
| POST | `/api/ingest/batch` | Import up to 20 server-side files into the Evidence store. | Yes |
| POST | `/api/tag` | Tag or untag an Evidence–person association. | — |

### Evidence

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/evidence/search` | Search Evidence; supports the `source_type` filter. | — |
| GET | `/api/evidence/list` | List Evidence with pagination and `source_type`, `since`, and `until` filters. | — |
| GET | `/api/evidence/export` | Export Evidence as JSON. | — |
| POST | `/api/evidence/text` | Add text as Evidence. | — |
| GET | `/api/evidence/batch` | Get Evidence by ID in a batch of up to 100. | — |
| POST | `/api/evidence/batch-delete` | Soft-delete multiple Evidence records. | Yes |
| POST | `/api/evidence/vector-search` | Search Evidence by vector similarity. | — |
| GET | `/api/evidence/{evidence_id}` | Get one Evidence record. | — |
| DELETE | `/api/evidence/{evidence_id}` | Soft-delete an Evidence record. | Yes |

### Claims

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/claims` | List and filter Claims. | — |
| GET | `/api/claims/flagged` | List flagged Claims with their associated Evidence. | — |
| GET | `/api/claims/search` | Search Claim text using FTS5 with a fallback. | — |
| GET | `/api/claims/stats` | Aggregate Claim statistics by state, type, namespace, and memory level. | — |
| GET | `/api/claims/batch` | Get Claims by ID in a batch. | — |
| GET | `/api/claims/entities` | List distinct entity keys for autocomplete. | — |
| POST | `/api/claims/batch-update-state` | Update the state of multiple Claims. | Yes |
| POST | `/api/claims/batch-delete` | Soft-delete multiple Claims. | Yes |
| GET | `/api/claims/audit` | Get Claim audit information. | — |
| POST | `/api/claims/review-flags` | Review flagged Claims. | Yes |
| POST | `/api/claims` | Create a Claim manually. | Yes |
| GET | `/api/claims/{claim_id}` | Get a Claim with its Evidence IDs and metadata. | — |
| PATCH | `/api/claims/{claim_id}/state` | Update Claim state: `active`, `superseded`, `flagged`, `incorrect`, or `outdated`. | Yes |
| DELETE | `/api/claims/{claim_id}` | Soft-delete a Claim. | Yes |

### Graph

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/graph/neighbors` | Find neighboring Claims in the graph. | — |
| GET | `/api/graph/explain` | Explain graph relations for a Claim. | — |
| GET | `/api/graph/conflicts` | Explain Claim conflicts. | — |
| GET | `/api/graph/paths` | Find graph paths between two Claims. | — |
| POST | `/api/graph/relations` | Create a graph relation between Claims. | — |
| POST | `/api/graph/prune` | Prune low-confidence or outdated graph relations. | Yes |
| GET | `/api/graph/stats` | Get graph statistics. | — |
| GET | `/api/graph/audit` | Audit graph health. | — |

### Extraction

| Method | Path | Description | Admin |
|---|---|---|---|
| POST | `/api/extract` | Run extraction synchronously. | Yes |
| GET | `/api/extract/persons` | List people available for extraction. | — |
| POST | `/api/extract/preview` | Preview extraction results without writing them to the database. | Yes |
| POST | `/api/extract/stream` | Stream extraction progress via SSE. | Yes |

### Conversations

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/conversations` | List conversations. | — |
| POST | `/api/conversations` | Create a conversation. | Yes |
| GET | `/api/conversations/{conversation_id}` | Get conversation details. | — |
| DELETE | `/api/conversations/{conversation_id}` | Delete a conversation. | Yes |
| PATCH | `/api/conversations/{conversation_id}` | Update a conversation. | Yes |
| POST | `/api/conversations/{conversation_id}/messages` | Send a message. | — |
| POST | `/api/conversations/{conversation_id}/stream` | Stream a conversation response via SSE. | — |
| GET | `/api/conversations/{conversation_id}/messages` | List messages. | — |

### Settings

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/settings/llm` | Get LLM settings. | — |
| PUT | `/api/settings/llm` | Update LLM settings. | Yes |
| GET | `/api/settings/llm/health` | Check whether an LLM provider is configured without contacting it. | — |
| POST | `/api/settings/llm/test` | Test LLM provider connectivity. | Yes |
| GET | `/api/settings/dream` | Get Dream settings. | — |
| PUT | `/api/settings/dream` | Update Dream settings. | Yes |
| GET | `/api/settings/toml` | Read the raw `config.toml`. | — |
| PUT | `/api/settings/toml` | Write the raw `config.toml`. | Yes |
| POST | `/api/settings/open-file` | Open a file in the system file manager. | Yes |
| GET | `/api/settings/data-dir` | Get the data directory's path and whether it exists. | — |

### Logs

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/logs` | Read application logs with optional severity filtering. | Yes |
| GET | `/api/logs/list` | List log files. | Yes |
| POST | `/api/logs/clear` | Clear logs. | Yes |
| DELETE | `/api/logs/{filename}` | Delete a log file. | Yes |

### Identity

| Method | Path | Description | Admin |
|---|---|---|---|
| POST | `/api/identity/set-self` | Set the current user's identity. | Yes |
| GET | `/api/identity/persons` | List known people. | — |
| POST | `/api/identity/resolve-wechat` | Resolve WeChat contact identities. | Yes |

### Memory

| Method | Path | Description | Admin |
|---|---|---|---|
| GET | `/api/memory/stats` | Get statistics by memory level. | — |
| GET | `/api/memory/list` | List Claims by memory level. | — |
| POST | `/api/memory/promote` | Promote a Claim to a higher level. | Yes |
| POST | `/api/memory/demote` | Demote a Claim to a lower level. | Yes |
| POST | `/api/memory/maintain` | Run memory maintenance, including demotion when entries expire. | Yes |
| GET | `/api/memory/candidates` | List candidates for memory promotion. | — |
| POST | `/api/memory/promote-candidates` | Promote candidate Claims in a batch. | Yes |
| GET | `/api/memory/inspect/{claim_id}` | Inspect a Claim's memory level. | — |
| GET | `/api/memory/transitions` | Get memory level transition history. | — |
| POST | `/api/memory/cleanup` | Clean up expired or low-confidence memory. | Yes |
| POST | `/api/memory/dream` | Run Dream memory consolidation. | Yes |

### Database

| Method | Path | Description | Admin |
|---|---|---|---|
| POST | `/api/db/backup` | Back up the database. | Yes |
| POST | `/api/db/restore` | Restore from a path within the backup directory; requires `confirm: "RESTORE"`. | Yes |
| GET | `/api/db/doctor` | Check database health. | Yes |
| GET | `/api/db/doctor/history` | Get recent database doctor runs. | Yes |
| GET | `/api/db/dashboard` | Get dashboard statistics. | Yes |
| POST | `/api/db/cleanup` | Run database cleanup. | Yes |
| GET | `/api/db/status` | Get database paths, schema version, table counts, and integrity status. | — |

### Upload

| Method | Path | Description | Admin |
|---|---|---|---|
| POST | `/api/upload` | Upload a file to the ingestion queue. | — |
| GET | `/api/files/{filename}` | Retrieve an uploaded file. | — |

The database status route is registered twice in source and is counted once above. Requests match the included database router first; use that route and its service as the reference for the returned data.

## Architecture

Routes use shared core logic whenever applicable. Most use `ServiceContext`; some endpoints, including the lightweight health check, work directly with an infrastructure dependency. Request and response models mainly live in [`schemas.py`](schemas.py); some are defined in their routers. For data contracts, see the [API/schema reference](../../docs/api-schema.en.md).
