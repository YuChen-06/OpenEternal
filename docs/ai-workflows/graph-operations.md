# Graph Operations Workflow

English · [简体中文](graph-operations.zh-CN.md)

> Manage claim relations, query neighbors, and explain conflicts in the knowledge graph.

## Trigger Conditions

- Claims exist in the store
- User wants to link related claims
- Conflict detection needed between contradictory claims

## CLI Steps

```bash
# Add a relation between claims
openeternal graph link \
  --source "claim-id-1" \
  --target "claim-id-2" \
  --relation IMPLIES

# Query neighbors of a claim
openeternal graph neighbors --claim-id "claim-id-1" --depth 2

# Explain a claim (show evidence chain)
openeternal graph explain --claim-id "claim-id-1"

# Show conflicts
openeternal graph conflicts --claim-id "claim-id-1"

# Find paths between claims
openeternal graph paths --source "claim-id-1" --target "claim-id-2"
```

## API Steps

On an authenticated server, include the configured bearer token.

```bash
# Add relation
curl -X POST http://localhost:8000/api/graph/relations \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "source_claim_id": "claim-uuid-1",
    "target_claim_id": "claim-uuid-2",
    "relation_type": "IMPLIES"
  }'

# Query neighbors
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/neighbors?claim_id=claim-id-1&depth=2"

# Explain claim
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/explain?claim_id=claim-id-1"

# Show conflicts
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/conflicts?claim_id=claim-id-1"
```

## MCP Steps

These are MCP tool-call examples, not shell commands. Obtain host approval before creating a relation.

```python
# Add relation
eternal_graph_add_relation(
  source_claim_id="claim-uuid-1",
  target_claim_id="claim-uuid-2",
  relation_type="IMPLIES"
)

# Query neighbors
eternal_graph_neighbors(claim_id="claim-uuid", depth=2)

# Explain claim
eternal_graph_explain(claim_id="claim-uuid")

# Show conflicts
eternal_graph_explain_conflicts(claim_id="claim-uuid")
```

## Relation Types

| Type | Description |
|------|-------------|
| `IMPLIES` | Claim A implies Claim B |
| `CONTRADICTS` | Claim A contradicts Claim B |
| `RELATED_TO` | Claim A is related to Claim B |

## Verification

```bash
# Check relation count
openeternal graph stats --json | jq '.total_relations'

# Verify relation exists
openeternal graph neighbors --claim-id "claim-id-1" --json | jq '.relations'

# Check conflict detection
openeternal graph conflicts --claim-id "claim-id-1"
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Relation not created | Invalid claim IDs | Verify claim IDs exist |
| No neighbors found | Claim has no relations | Add relations first |
| No conflicts returned | No stored `CONTRADICTS` relation was found at the requested depth | Verify the relation type and traversal depth |

## Related

- [Graph API routes](../../web/server/README.en.md#graph)
- [Graph store and conflict traversal](../../src/openeternal/infrastructure/db/graph_store.py)
