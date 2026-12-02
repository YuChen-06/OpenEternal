# MCP Tool Contract Matrix

[简体中文（原文）](tool-contract-matrix.md)

> Audit date: 2026-07-13.
> The installed package exposes local STDIO through `openeternal mcp serve`. Protocol smoke coverage on a clean wheel includes initialization, listing 11 tools, and a read call.

## Common contract

- Success returns a JSON object. The current runtime output schema is permissive, with `additionalProperties: true`.
- Failure returns `{"success": false, "error": "string", "error_code": "string"}`. Protocol-level `isError=true` has not been verified.
- Tool annotations are currently empty; clients cannot infer read, write, destructive, or idempotent behavior from the protocol.
- All tools use `ServiceContext`, but `audited_mcp_tool` writes to `operation_log`. “Read-only” refers to application data, not a complete absence of database writes.
- STDIO permissions depend on workspace trust in the MCP host. There is no remote authentication.

## Matrix

| Tool | Purpose / service method | Classification | Inputs and limits | Key success fields | Idempotence and approval | Risk | Tests, gaps, and disposition |
|---|---|---|---|---|---|---|---|
| `eternal_ingest_file` | Import a file / `ingest_file` | Write | `file_path`, `source_type=file` | `success,evidence_id,source` | Upsert by source; approve every call | File paths and privacy; adapter and service read separately (TOCTOU); gate and persisted source differ | Direct and security tests plus protocol inventory. Exposed; TOCTOU/privacy remain high-priority backlog items. |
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

Follow the [host approval policy](../mcp_setup.en.md#tool-approval-policy). Approval is the host's responsibility, not a runtime server denial. The server uses a writable application context when it receives `eternal_recall_person(track_access=true)`.

## Architecture audit

The primary path is:

```text
MCP host -> FastMCP STDIO adapter -> ServiceContext -> domain/store -> SQLite
```

Current exceptions:

1. The ingestion adapter reads the file for its gate, then `ServiceContext.ingest_file` reads it again. This leaves a time-of-check/time-of-use (TOCTOU) gap.
2. The gate's temporary evidence uses an `mcp:*` source, but the service persists a `cli:*` source.
3. `ServiceContext.add_claim` hard-codes MCP trust. Passing it explicitly at the call boundary is a future refactor.
4. The audit writes directly to the operation log and currently records full arguments such as query, person, content, and file path. A data-minimization and redaction contract is still needed.

## Test coverage

Covered: direct function tests, the DB error envelope, some bounds, path traversal, the claim safety gate, and clean-wheel subprocess STDIO initialization, `tools/list`, and an `eternal_claim_list` read call.

Open items:

- Output/error schema snapshots and tool annotations.
- A protocol-level contract and automated test for write approval.
- Audit privacy, ingestion TOCTOU, and consistent bounds.

Host approvals are documented in [the setup guide](../mcp_setup.en.md#tool-approval-policy). Live Codex/Claude smoke remains opt-in and has been deferred. Remote CI that did not run is not counted as passing.
