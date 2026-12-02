# Memory Lifecycle Workflow

English · [简体中文](memory-lifecycle.zh-CN.md)

> Manage claim memory levels and preview or apply dream-mode consolidation.

## Trigger Conditions

- Claims exist with memory_level = "working"
- User wants to promote important claims to long-term memory
- Dream operation needed to consolidate memories

## Memory Levels

| Level | Description | Access Pattern |
|-------|-------------|----------------|
| `session` | Temporary, current session only | Ephemeral |
| `working` | Active, frequently accessed | Hot storage |
| `long_term` | Important claims retained as long-term memory | Long-term recall |

## CLI Steps

```bash
# List claims by memory level
openeternal memory list --level working --json
openeternal memory list --level long_term --json

# Promote a claim to long-term
openeternal memory promote --claim-id "claim-id"

# Demote a claim from long-term to working
openeternal memory demote --claim-id "claim-id"

# Run dream operation (consolidate memories)
openeternal memory dream                # Preview changes (default)
openeternal memory dream --no-dry-run   # Apply changes

# Check memory stats
openeternal claim stats --json | jq '.by_memory_level'
```

## API Steps

On an authenticated server, include the configured bearer token. Promotion and dream also require admin access.

```bash
# List claims by memory level
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/claims?memory_level=working&limit=20"

# Promote a claim
curl -X POST http://localhost:8000/api/memory/promote \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"claim_id": "claim-uuid"}'

# Run dream operation
curl -X POST http://localhost:8000/api/memory/dream \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"dry_run": true}'
```

## MCP Steps

This is an MCP tool-call example, not a shell command.

```python
# List claims
eternal_claim_list(memory_level="working", limit=20)
```

Promotion, demotion, and dream are not exposed as [MCP tools](../mcp_tools.md). Use the CLI or [Web API](../../web/server/README.en.md) for those operations.

## Verification

```bash
# Check memory level distribution
openeternal claim stats --json | jq '.by_memory_level'

# Verify promotion worked
openeternal memory list --level long_term --json | jq -r '.[].id' | grep -Fx "claim-id"

# Inspect recent memory audit entries for dream runs
openeternal db audit-log --group memory --limit 20 --json | jq 'select(.cmd == "memory dream")'
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Promotion fails | Claim not in working level | Check claim's current memory_level |
| Dream reports no changes | No claims meet its deduplication or confidence-decay conditions | Check the preview counters and criteria before changing settings |

## Related

- [Claim store and memory transitions](../../src/openeternal/infrastructure/db/claim_store.py)
- [Dream implementation](../../src/openeternal/core/memory/dream.py)
- [Pipeline homepage](../../web/src/pages/PipelineHome.tsx)
