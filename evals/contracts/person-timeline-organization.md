# Person Timeline Organization Contract

The evaluator must verify:

1. `recall person --timeline` returns a structured timeline block instead of inventing a freeform summary.
2. Timeline buckets are deterministic; evidence-backed buckets include traceable `evidence_ids`, and session-only buckets may include `session_memory_ids`.
3. Timeline organization may include claim and session-memory references, but it must stay subordinate to the main `answer_contract`.
4. `recall person --graph --timeline --format markdown` exposes a readable timeline section without pretending inferred graph relations are grounded facts.
