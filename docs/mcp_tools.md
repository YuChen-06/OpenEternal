# OpenEternal MCP Tools

[简体中文](mcp_tools.zh-CN.md)

> Stable public inventory for the 11 tools returned by clean-wheel STDIO `tools/list`.
> Runtime input schema is authoritative. Setup: [MCP setup guide](mcp_setup.en.md). Risk/test matrix: [MCP tool contract matrix](mcp/tool-contract-matrix.en.md).

## Read paths

| Tool | Purpose | Important boundary |
|---|---|---|
| `eternal_recall_person` | Recall a person card | `track_access=false` is the default read path; `true` can mutate access/memory state and should be denied by the host unless explicitly approved. |
| `eternal_claim_list` | List/filter claims | First-page contract; caller must keep `limit` bounded. |
| `eternal_evidence_search` | Search evidence | Can expose private local content; the server does not cap `limit`, so the host/integration must clamp it before invocation. |
| `eternal_graph_neighbors` | Read bounded claim neighbors | Result size grows with depth. |
| `eternal_graph_explain` | Explain claim relations | Result size grows with depth. |
| `eternal_graph_explain_conflicts` | Explain conflict groups | Result size grows with depth. |
| `eternal_graph_paths` | Find bounded paths between claims | `depth` and `max_paths` are bounded. |

MCP audit logging may append to `operation_log`; “read” means no intended evidence/claim/relation mutation, not zero database writes.

## Write paths

| Tool | Purpose | Approval |
|---|---|---|
| `eternal_ingest_file` | Import a local file as Evidence | Every call; file path and private content risk. |
| `eternal_tag_person` | Add/remove Evidence-person metadata | Every call; reversible and semantically idempotent. |
| `eternal_claim_add` | Add an Evidence-backed Claim | Every call; non-idempotent. |
| `eternal_graph_add_relation` | Upsert a Claim relation | Every call; may update confidence/provenance. |

Restore, delete, and purge are not exposed as MCP tools.

## Common result envelope

- Success: JSON object containing `success: true` plus tool-specific fields.
- Failure: `{"success": false, "error": "...", "error_code": "..."}`.
- Current output schema remains intentionally broad (`additionalProperties: true`); consumers should use documented stable fields and tolerate additive fields.
- Current protocol does not provide reliable read/write/destructive annotations. Hosts must apply the [approval policy](mcp_setup.en.md#tool-approval-policy) using the classification above; the server does not enforce host approvals.

To inspect exact current input schemas, run the installed server through an MCP host or the repository smoke:

```bash
openeternal mcp serve
python scripts/smoke_mcp_stdio.py
```

The repository script is source-development tooling. Client configuration must invoke installed `openeternal mcp serve`, never a repository source path.
