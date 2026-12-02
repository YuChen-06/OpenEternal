# Evidence Ingestion Workflow

English · [简体中文](evidence-ingestion.zh-CN.md)

Use this workflow when you have local text, media, or a WeChat export to add to the evidence store. Keep the original source and verify the resulting evidence before using it for claim extraction.

## Choose an input

| Input | Entry point |
|---|---|
| Raw text | `openeternal ingest --source text --text "My note content"` |
| Text file | `openeternal ingest --source text --text-file /path/to/note.txt` |
| Local media folder | `openeternal ingest --source local_media --roots /path/to/media`; requires ExifTool |
| WeChat export | Follow the [WeChat daily sync SOP](../sops/wechat-daily-sync.md) for backup, preview, apply, and health checks. See [the usage guide](../USAGE.en.md), §5, for incremental sync and rollback. |

## API and MCP

- The [Web API reference](../../web/server/README.en.md) covers file ingestion, text ingestion, uploads, and keyword search. `POST /api/ingest` takes a JSON object with a `file_path` on the server, not a multipart upload. The file must be inside the server's data directory and the caller must have admin permission.
- In an approved MCP host, `eternal_ingest_file(file_path="/path/to/note.txt")` imports a local file within an allowed root. Use `eternal_evidence_search(query="keyword", limit=10)` to verify it. See [MCP tools](../mcp_tools.md) for approval and result handling.

## Verify the record

```bash
openeternal evidence list --limit 10 --json
openeternal evidence search --query "keyword" --limit 10 --json
```

Check the returned ID, source, and type. The JSON output from `evidence list` is one object per line, not an array. If the import appears missing or duplicated, check the source path and encoding before trying again. For expected provenance and WeChat metadata, see [the evidence schema](../api-schema.en.md), §2.
