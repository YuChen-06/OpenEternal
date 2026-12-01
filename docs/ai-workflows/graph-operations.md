# Graph Operations Workflow

> Manage claim relations, query neighbors, and explain conflicts in the knowledge graph.

## Trigger Conditions

- Claims exist in the store
- User wants to link related claims
- Conflict detection needed between contradictory claims

## CLI Steps

```bash
# Add a relation between claims
openeternal graph add-relation \
  --from-claim-id <id1> \
  --to-claim-id <id2> \
  --relation-type supports

# Query neighbors of a claim
openeternal graph neighbors --claim-id <id> --depth 2

# Explain a claim (show evidence chain)
openeternal graph explain --claim-id <id>

# Show conflicts
openeternal graph conflicts --claim-id <id>

# Find paths between claims
openeternal graph paths --from-claim-id <id1> --to-claim-id <id2>
```

## API Steps

```bash
# Add relation
curl -X POST http://localhost:8000/api/graph/relations \
  -H "Content-Type: application/json" \
  -d '{
    "from_claim_id": "claim-uuid-1",
    "to_claim_id": "claim-uuid-2",
    "relation_type": "supports"
  }'

# Query neighbors
curl "http://localhost:8000/api/graph/neighbors?claim_id=<id>&depth=2"

# Explain claim
curl "http://localhost:8000/api/graph/explain?claim_id=<id>"

# Show conflicts
curl "http://localhost:8000/api/graph/conflicts?claim_id=<id>"
```

## MCP Steps

```bash
# Add relation
eternal_graph_add_relation(
  from_claim_id="claim-uuid-1",
  to_claim_id="claim-uuid-2",
  relation_type="supports"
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
| `supports` | Claim A supports Claim B |
| `contradicts` | Claim A contradicts Claim B |
| `related` | Claim A is related to Claim B |
| `supersedes` | Claim A supersedes Claim B |

## Verification

```bash
# Check relation count
openeternal graph stats --json | jq '.relation_count'

# Verify relation exists
openeternal graph neighbors --claim-id <id> --json | jq '.relations'

# Check conflict detection
openeternal graph conflicts --claim-id <id> --json
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Relation not created | Invalid claim IDs | Verify claim IDs exist |
| No neighbors found | Claim has no relations | Add relations first |
| Conflicts not detected | Claims don't share entity_key | Check entity_key naming |

## Related

- Graph schema: `docs/api-schema.md` section 3
- Graph store: `src/openeternal/infrastructure/db/graph_store.py`
- Conflict audit: `src/openeternal/infrastructure/db/claim_store.py`
