# Reliability Smoke Contract

The evaluator must verify:

1. `openeternal db status` resolves the canonical DB path.
2. `openeternal db doctor` reports legacy DB or missing identity tables clearly.
3. For `read_only_real_db`, smoke success means the audit payload is readable and structured; it does not mean the real DB is warning-free.
4. `identity import-aliases` writes to `person_alias`.
5. `recall person` can surface session memories without relying on wall-clock luck.
6. Current same-process MCP server read tools point at the same database path as CLI on seeded temp DB; this is not a stdio / HTTP transport assertion.
7. `recall person` returns a stable `answer_contract` with grounded/speculative/refused semantics.
8. Current same-process MCP `eternal_recall_person` also returns the canonical `answer_contract` block and supports opt-in, read-only `memory_audit` parity instead of forcing callers to infer recall mode or transition state from adjacent fields.
9. `recall person --timeline` returns deterministic, evidence-backed timeline buckets.
10. `recall person --suggest-categories` returns stable, read-only category suggestions limited to the supported namespaces.
11. `recall person --show-memory-audit` returns an opt-in, read-only `memory_audit` surface for base recall, including top-level `scope=visible_claims_only` plus claim-level action-keyed audit data, and it must keep rejecting `--graph --show-memory-audit`.
12. `recall person --graph` returns deterministic multi-neighbor `graph_overview` / `conflict_spotlight` plus stable `related_persons` ranking and `related_claim_ids` / `graph_distance` / `is_direct` / `used_evidence_people_fallback` / `provenance_evidence_count` / `relation_count` / `summary` / `representative_path` fields.
13. `graph explain` / `graph paths` return deterministic, structured explanation payloads plus explicit speculative contract metadata on seeded temp data, and `graph paths.steps[]` include `traversal_direction`.
