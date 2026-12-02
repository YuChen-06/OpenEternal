# Claim Extraction Workflow

English · [简体中文](claim-extraction.zh-CN.md)

> LLM-powered extraction of structured claims from evidence with context windows and automatic deduplication.

## Trigger Conditions

- Evidence exists in the store
- LLM provider is configured (DeepSeek, Ollama, or OpenAI-compatible)
- User runs extraction or API endpoint is called

## CLI Steps

```bash
# Run extraction with default settings
openeternal extract run

# Run with context window (batch related evidence)
openeternal extract run --context-window 4 --limit 50

# Inspect a specific claim type after extraction
openeternal claim list --type preference --limit 20 --json

# Check extraction results
openeternal claim list --json --limit 20
openeternal claim stats --json
```

## API Steps

Use the configured authentication headers. Streaming extraction requires admin access; on an authenticated server include the bearer token and `X-Admin-Token`.

```bash
# Start extraction (SSE streaming)
curl -N http://localhost:8000/api/extract/stream \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"context_window": 4, "limit": 50}'

# Check claim stats
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" http://localhost:8000/api/claims/stats
```

## MCP Steps

The following are MCP tool-call examples, not shell commands.

```python
# List claims
eternal_claim_list(limit=20)

# Add a claim manually after host approval
eternal_claim_add(
  content="User prefers dark mode",
  claim_type="preference",
  entity_key="user.preference.ui.theme",
  evidence_id="evidence-id-1"
)
```

## Deduplication Behavior

When an exact duplicate claim is found during extraction:

1. **merge_reinforce** method is called
2. `evidence_ids` from the new claim are merged into the existing claim
3. Deduplication ensures no duplicate evidence references
4. Other fields (content, confidence, etc.) are NOT modified

The implementation preserves the existing order of references and appends only new IDs.

## Claim Summary API Response

The `/api/claims` endpoint returns claims with `evidence_ids` field:

```json
{
  "id": "claim-uuid",
  "content": "User prefers dark mode",
  "claim_type": "preference",
  "entity_key": "user.preference.ui.theme",
  "evidence_ids": ["evidence-id-1", "evidence-id-2"],
  "confidence": 0.85,
  "state": "active",
  "memory_level": "working",
  "created_at": "2026-06-05T10:00:00Z"
}
```

## Verification

```bash
# Check claim count by type
openeternal claim stats --json | jq '.by_claim_type'

# Check claim count by memory level
openeternal claim stats --json | jq '.by_memory_level'

# Verify evidence_ids are populated
openeternal claim list --json --limit 5 | jq '.evidence_ids'

# Find possible repeats for review (the list may truncate content)
openeternal claim list --json | jq -s 'group_by([.entity_key, .claim_type, .content]) | map(select(length > 1))'
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| No claims extracted | LLM provider not configured | Check `config.toml` under the configured data root (defaults to `~/.openeternal/`) |
| Extraction hangs | Large context window | Reduce `--context-window` value |
| Possible duplicate claims | Exact-match deduplication did not treat the records as identical | Compare the full claim text, type, and entity key |
| Missing evidence references | Inspect the stored records before drawing a conclusion | Run `openeternal claim audit` and consult the [claim traceability SOP](../sops/claim-traceability.md) |

## Related

- [API and schema reference](../api-schema.en.md), §§1 and 1.3
- [Claim store](../../src/openeternal/infrastructure/db/claim_store.py) and [reference merge implementation](../../src/openeternal/infrastructure/db/claim_crud.py)
