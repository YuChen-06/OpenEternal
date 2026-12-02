# Memory Lifecycle Workflow

> Manage the lifecycle of memories: working -> promote -> long_term -> demote -> dream.

## Trigger Conditions

- Claims exist with memory_level = "working"
- User wants to promote important claims to long-term memory
- Dream operation needed to consolidate memories

## Memory Levels

| Level | Description | Access Pattern |
|-------|-------------|----------------|
| `session` | Temporary, current session only | Ephemeral |
| `working` | Active, frequently accessed | Hot storage |
| `long_term` | Important, retained permanently | Cold storage |

## CLI Steps

```bash
# List claims by memory level
openeternal memory list --level working --json
openeternal memory list --level long_term --json

# Promote a claim to long-term
openeternal memory promote --claim-id <claim-id>

# Demote a claim from long-term to working
openeternal memory demote --claim-id <claim-id>

# Run dream operation (consolidate memories)
openeternal memory dream                # Preview changes (default)
openeternal memory dream --no-dry-run   # Apply changes

# Check memory stats
openeternal claim stats --json | jq '.by_memory_level'
```

## API Steps

```bash
# List claims by memory level
curl "http://localhost:8000/api/claims?memory_level=working&limit=20"

# Promote a claim
curl -X POST http://localhost:8000/api/memory/promote \
  -H "Content-Type: application/json" \
  -d '{"claim_id": "claim-uuid"}'

# Run dream operation
curl -X POST http://localhost:8000/api/memory/dream \
  -H "Content-Type: application/json" \
  -d '{"dry_run": true}'
```

## MCP Steps

```bash
# List claims
eternal_claim_list(memory_level="working", limit=20)
```

Promotion, demotion, and dream are not exposed as [MCP tools](../mcp_tools.md). Use the CLI or [Web API](../../web/server/README.md) for those operations.

## Verification

```bash
# Check memory level distribution
openeternal claim stats --json | jq '.by_memory_level'

# Verify promotion worked
openeternal memory list --level long_term --json | jq '.[].id' | grep <claim-id>

# Check dream last run
openeternal db status --json | jq '.last_dream'
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Promotion fails | Claim not in working level | Check claim's current memory_level |
| Dream does nothing | No claims eligible | Check access_count and last_accessed_at |
| Memory leak | Claims stuck in working | Run dream with lower thresholds |

## Related

- Memory level transitions: `src/openeternal/infrastructure/db/claim_store.py`
- Dream operation: `src/openeternal/core/memory/dream.py`
- Pipeline homepage shows memory stats: `web/src/pages/PipelineHome.tsx`
