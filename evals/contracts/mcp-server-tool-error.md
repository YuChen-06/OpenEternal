# MCP Server Tool Error Contract

The evaluator must verify:

1. Current same-process MCP server tool failures stay machine-assertable instead of leaking raw exceptions into the smoke harness.
2. `eternal_recall_person` returns a structured failure payload for an unknown person.
3. The failure payload keeps the current repo-local contract shape:
   - `success: false`
   - stable person-not-found signal inside `error`
4. This contract does not claim stdio / HTTP transport-level `isError` coverage.
