# Evidence / Speculation / Refusal Contract

The evaluator must verify:

1. `recall person` returns a top-level `answer_contract` block.
2. `answer_contract.mode` is limited to `grounded`, `speculative`, or `refused`.
3. `answer_contract.reason_codes` stays machine-assertable and does not rely on free-form prose.
4. `grounded` responses include provenance-backed `grounded_claim_ids` and `grounded_evidence_ids`.
5. `speculative` responses include explicit `speculative_claim_ids` or `speculative_notes`.
6. `refused` responses trigger when support is missing, deleted-only, inactive-only, or conflict-bound.
7. Current same-process MCP `eternal_recall_person` also returns a top-level `answer_contract` block with the same grounded/speculative/refused contract.
8. `recall person --graph` marks relation output as speculative context rather than grounded fact.
