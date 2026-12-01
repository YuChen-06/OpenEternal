# Evidence Ingestion Workflow

> Import local files, WeChat exports, or raw text into the evidence store.

## Trigger Conditions

- User provides a file path, directory, or raw text
- WeChat export directory is available
- MCP tool `eternal_ingest_file` is called

## CLI Steps

```bash
# Import a single file
openeternal ingest /path/to/file.txt

# Import a directory (recursive)
openeternal ingest /path/to/directory/

# Import WeChat export
openeternal ingest wechat --source /path/to/wechat/export/

# Import raw text
openeternal ingest text --content "My note content"

# Check ingestion status
openeternal evidence list --limit 10 --json
```

## API Steps

```bash
# Import via API
curl -X POST http://localhost:8000/api/ingest \
  -F "file=@/path/to/file.txt"

# Search evidence
curl "http://localhost:8000/api/evidence/search?query=keyword&limit=10"
```

## MCP Steps

```bash
# Using MCP tool
eternal_ingest_file(file_path="/path/to/file.txt")
eternal_evidence_search(query="keyword", limit=10)
```

## Verification

```bash
# Check evidence count
openeternal db status --json | jq '.evidence_count'

# Search for imported content
openeternal evidence search --query "imported content" --json

# Verify evidence has correct source
openeternal evidence list --limit 1 --json | jq '.[0].source'
```

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Empty evidence after import | File encoding not supported | Convert to UTF-8 first |
| Duplicate evidence | Same file imported twice | Check `source` field for dedup |
| WeChat import fails | Invalid export directory structure | Verify WeChat export format |

## Related

- Evidence schema: `docs/api-schema.md` section 2
- WeChat-specific metadata: `docs/api-schema.md` section 2.3
