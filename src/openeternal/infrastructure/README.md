# Infrastructure Module (L2)

English · [简体中文](README.zh-CN.md) · [Documentation index](../../../docs/README.md)

Purpose: provide persistence, external gateways, MCP plumbing, and shared paths for a CLI-first MVP.

## Submodules
- `db/`
  - `models.py`: ORM entities (Evidence, Claim, ClaimRelation, ConflictAudit, SessionMemory, MemoryLevelTransition, User/Person/Identity/Alias)
  - `session.py`: engine factory + PRAGMA on connect (FK/WAL/timeout/synchronous)
  - `migrations.py`: lightweight versioned migrations and schema version table
  - `diagnostics.py`: `db status/doctor/backup/restore/import-legacy`; audits evidence schema and PRAGMAs
  - `evidence_store.py`, `claim_store.py`, `graph_store.py`: EvidenceStore (upserts/planning, people tagging), Claim/Graph stores (see code)
- `llm/`: provider-agnostic LLM gateway (OpenRouter/Ollama/etc.)
- `mcp/`: client and client SDK; the server entry point lives in [the MCP interface](../interfaces/mcp/server.py)
- `paths.py`: data root and conventional paths

## Inputs/Outputs
- Inputs: adapter payloads (evidence), CLI command options, env vars (`OPENETERNAL_*`)
- Outputs: SQLite rows; JSON exports; CLI structured prints (`--json`)

## Invariants
- UTC timestamps (ISO-8601 with Z)
- Deterministic JSON serialization for metadata fields
- Doctor must surface all drift and runtime PRAGMA status; `--strict` treats warnings as non-OK

## Contracts
- Engine creation always routes through `create_sqlite_engine` to ensure PRAGMAs
- Stores never bypass session factory

## Runtime Artifacts
- Canonical DB: `.openeternal/db/openeternal.db`
- Probe / shadow DBs: `.openeternal/db/openeternal_extract_*.db`
  - Retain only while they still support an active audit or extract window
- Backups: `.openeternal/exports/backups/openeternal-*.db`
  - Keep snapshots referenced by active/done checkpoints, plus the latest risky-mutation rollback point
- State:
  - `.openeternal/state/local_media_cursor.json` is only for local media incremental ingest
  - `.openeternal/state/wechat_ingest_state.json` is only for changed-file WeChat sync
  - Normal operator state for the local media cursor must not retain pytest temp roots
- Legacy archive: `.openeternal/exports/legacy-archive/` is archive-only, not current runtime truth

## Edge Cases
- Legacy DB coexistence `.openeternal/core/main.db`: doctor warns, import tool migrates selected tables
- Mixed path styles in evidence metadata: reported as drift with samples

## Verification
- Unit tests pass (`uv run pytest -q`)
- `uv run openeternal db status` and `uv run openeternal db doctor` show tables, counts, evidence audits, and PRAGMAs
