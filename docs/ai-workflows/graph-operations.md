# Graph Operations Workflow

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

```bash
# Add relation
curl -X POST http://localhost:8000/api/graph/relations \
  -H "Content-Type: application/json" \
  -d '{
    "source_claim_id": "claim-uuid-1",
    "target_claim_id": "claim-uuid-2",
    "relation_type": "IMPLIES"
  }'

# Query neighbors
curl "http://localhost:8000/api/graph/neighbors?claim_id=claim-id-1&depth=2"

# Explain claim
curl "http://localhost:8000/api/graph/explain?claim_id=claim-id-1"

# Show conflicts
curl "http://localhost:8000/api/graph/conflicts?claim_id=claim-id-1"
```

## MCP Steps

```bash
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
| Conflicts not detected | Claims don't share entity_key | Check entity_key naming |

## Related

- [Graph API routes](../../web/server/README.md#graph) and [relation types](../../src/openeternal/infrastructure/db/graph_store.py)
- Graph store: `src/openeternal/infrastructure/db/graph_store.py`
- Conflict audit: `src/openeternal/infrastructure/db/claim_store.py`
