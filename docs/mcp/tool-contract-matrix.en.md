# MCP Tool Contract Matrix

[简体中文（原文）](tool-contract-matrix.md)

> Audit date: 2026-07-13.
> The installed package exposes local STDIO through `openeternal mcp serve`. Protocol smoke coverage on a clean wheel includes initialization, listing 11 tools, and a read call.

## Common contract

- Success returns a JSON object. The current runtime output schema is permissive, with `additionalProperties: true`.
- Failure returns `{"success": false, "error": "string", "error_code": "string"}`. Protocol-level `isError=true` has not been verified.
- Tool annotations are currently empty; clients cannot infer read, write, destructive, or idempotent behavior from the protocol.
- Tools use `ServiceContext` for application data. Read-only calls can still write to `operation_log` through `audited_mcp_tool`.
- MCP entries in `operation_log` contain only operation metadata such as tool name, timestamp, duration, status, and optional affected row count, plus a failure code when applicable. `params_json` is unset, and `error_message` stores only the failure's `error_code`, falling back to `internal_error`. These entries omit argument values, tool error messages, and raw exception text.
- STDIO permissions depend on workspace trust in the MCP host. There is no remote authentication.

## Matrix

| Tool | Purpose / service method | Classification | Inputs and limits | Key success fields | Idempotence and approval | Risk | Tests, gaps, and disposition |
|---|---|---|---|---|---|---|---|
| `eternal_ingest_file` | Import a file / `ingest_evidence` | Write | `file_path`, `source_type=file`, UTF-8 regular files under allowed roots | `success,evidence_id,source` | Upsert by source. Host approves every call. | Evidence stores the imported content and original path | Direct and security tests plus protocol inventory. Exposed. |
| `eternal_recall_person` | Recall a person / `recall_person` | Read; write with `track_access=true` | Person, session and audit flags; caps are not uniform across count parameters | Card, claims, evidence, answer contract, optional audit | Idempotent by default; `track_access=true` is not idempotent and can promote memory | Private data, large payloads, hidden writes | Direct tests. Host should deny `track_access=true` unless explicitly approved; server does not enforce host approval. |
| `eternal_claim_list` | Query claims / `list_claims` | Read | Filters; limit 1–1000; no offset | Counts, has_more, claims | Idempotent; allow by default | Large first page; cannot continue pagination | Direct tests. Exposed; add a pagination contract or explicitly retain the first-page contract. |
| `eternal_evidence_search` | Search evidence / `search_evidence` | Read | Query and source; no current MCP cap on limit; no offset | Total, count, has_more, evidence snippets | Idempotent; allow by default | Private content and oversized requests | Direct tests. Exposed; add a limit/offset contract. |
| `eternal_graph_neighbors` | Get graph neighbors / `graph_neighbors` | Read | Claim; depth 1–10; no schema enum for relation type | Relations, conflicts | Idempotent; allow by default | No cap on total results | Direct tests. Exposed; add an enum and result cap. |
| `eternal_graph_explain` | Explain graph relations / `graph_explain` | Read | Claim, depth, relation; max depth is not uniform | Explanations | Idempotent; allow by default | No result cap | Direct tests. Exposed; add bounds. |
| `eternal_graph_explain_conflicts` | Explain conflicts / `graph_explain_conflicts` | Read | Claim and depth; max depth is not uniform | Conflicts, groups | Idempotent; allow by default | No result cap | Direct tests. Exposed; add bounds. |
| `eternal_graph_paths` | Find paths between claims / `graph_paths` | Read | Depth 1–10; max_paths 1–20 | Paths | Idempotent; allow by default | Relatively bounded | Direct tests and protocol inventory. Exposed. |
| `eternal_tag_person` | Tag evidence with a person / `tag_person` | Reversible write | Evidence, person, remove | Changed, people | Semantically idempotent; approve every call | Changes metadata without a preview | Direct tests. Suitable for exposure as a write with idempotence annotation. |
| `eternal_claim_add` | Add a claim manually / `add_claim` | Write | Type, entity, content, evidence, confidence | Flat claim fields | Not idempotent; approve every call | Duplicate claims and privacy; Evidence-first safety gate | Direct and security tests; duplicate/approval contract remains a gap. Audit recommendation: tighten the boundary before wider exposure. See the [current inventory](../mcp_tools.md) for tool availability. |
| `eternal_graph_add_relation` | Upsert a claim relation / `add_relation` | Write | Source, target, type, confidence, evidence IDs string | ID, created, updated, relation | Semantically idempotent; approve every call | Can overwrite confidence or merge evidence; input format is fragile | Direct tests. Suitable for exposure as a write with idempotence annotation. |

## Default approval policy

The MCP host is responsible for approving each call to ingest, tag a person, add a claim, add a relation, or recall with `track_access=true`. The STDIO server does not enforce host approval. With `track_access` enabled, the server updates access statistics in a writable application context and may promote memories. See the [host approval policy](../mcp_setup.en.md#tool-approval-policy).

## Architecture audit

The primary path is:

```text
MCP host -> FastMCP STDIO adapter -> ServiceContext -> domain/store -> SQLite
```

- The ingest adapter opens a regular file under the allowed roots and reads it once as UTF-8. Configure the roots with `OPENETERNAL_MCP_ALLOWED_ROOTS`. The defaults are the data directory and current working directory. The adapter builds one Evidence object for the safety gate. If the gate permits ingestion, the adapter passes the same object to `ServiceContext.ingest_evidence` for storage and preserves the legacy `cli:<source_type>:<file_path>` source format.
- `ServiceContext.add_claim` hard-codes MCP trust. Passing it explicitly at the call boundary is a future refactor.

## Test coverage

Direct tests cover the DB error envelope, some bounds, ingest path and file validation, consistency between evidence checked by the safety gate and stored evidence, MCP log fields, and the claim safety gate. Clean-wheel subprocess STDIO smoke covers initialization, `tools/list`, and an `eternal_claim_list` read call.

Open items:

- Output/error schema snapshots and tool annotations.
- A protocol-level contract and automated test for write approval.
- Consistent bounds.

Host approvals are documented in [the setup guide](../mcp_setup.en.md#tool-approval-policy). Live Codex/Claude smoke remains opt-in and has been deferred. Remote CI that did not run is not counted as passing.
