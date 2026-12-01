# Critical-Path Behavior Contract

The evaluator must verify:

1. `openeternal db status` resolves the canonical DB path.
2. `identity import-aliases` writes rows into `person_alias`.
3. `recall person` can surface session memories without relying on wall-clock luck.
4. `graph neighbors` can read seeded claim relations.
5. `graph explain` and `graph paths` return stable explanation/path payloads with explicit speculative contract metadata on seeded temp data, and `graph paths.steps[]` include `traversal_direction`.
6. `recall person --graph` returns stable multi-neighbor `related_persons` ordering plus deterministic `graph_overview` and `conflict_spotlight` consumption metadata derived from the current ranking, including claim-level navigation anchors via `related_claim_ids` and minimal `representative_path` receipts.
7. Current same-process MCP server read tools point at the same database path as CLI on seeded temp DB; this is not a stdio / HTTP transport assertion.
8. `recall person` keeps its answer payload evidence-first and provenance-backed.
