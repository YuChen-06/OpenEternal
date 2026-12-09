# Changelog

[原始变更记录](CHANGELOG.md) · [Documentation index](README.md)

The original record retains the detailed chronology. This English version groups related entries for easier reading; release notes are not a substitute for the current CLI or API reference.

<a name="unreleased-v020-alpha"></a>

## v0.2.0 Alpha (2026-12-09)

The first tagged public Alpha was [published on GitHub](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0) on December 9, 2026 at 13:24:58 UTC. These notes cover changes after the May 21, 2026 development milestone.

### Install, demo, and safety

- Added `openeternal serve`. The wheel includes the FastAPI server and built SPA. A clean Windows virtual environment was used to verify Web health, the homepage, and a deep SPA link.
- Added packaged MCP over STDIO with `openeternal mcp serve`. A clean-wheel check covered initialization, the 11-tool inventory, and a read-only `eternal_claim_list` call.
- Restore first validates a staged database, creates a pre-restore safety backup, then replaces the database atomically. The CLI requires `--force`; Web requires `confirm: "RESTORE"`.
- `openeternal init` now prepares the schema without seeding sample data; use `--demo` explicitly to load samples. The `--no-demo` flag remains supported.
- `openeternal init --demo` creates 5 evidence records, 12 claims, and 3 relations. The browser demo covers inspecting evidence and claims, recalling a person, and correcting a result.
- Added wheel-content, MCP STDIO, and clean-install artifact smoke checks. GitHub Actions runs frontend and backend checks on Linux. The minimum Python version is 3.11, including for standard-library `tomllib`.
- Added a [manual release dry run and owner publication process](release.md). The workflow binds the full ref and SHA to the reviewed candidate, confirms the release tag is on canonical `main` history, and records the exact attempt and SHA-256 fingerprints. It checks both the direct and sdist-rebuilt wheels with synthetic state and includes the bundled web dependency license inventory.
- Uploads and attachment downloads now require a Bearer key in every environment. Uploads have size and type limits, and attachments are served through the authenticated endpoint. Use a trusted loopback deployment with an API key and a separate admin token for production file ingestion. The bundled browser lacks built-in API key handling for production requests, uploads, and attachment previews. See [the Alpha limits](release.md#alpha-limits-and-evidence).
- MCP file ingestion reads an approved file under configured roots once as UTF-8 and uses the same content for validation and storage. The host remains responsible for approving writes. MCP operation logs retain metadata and failure codes while omitting content. Docker builds exclude nested hidden runtime files.

### Extraction and Web API

- `extract run` separates static system instructions from user evidence to make provider prefix caching possible; use `--no-system-prompt` to revert. `LLMGateway.generate()` takes optional `system` for OpenAI-compatible and Ollama providers. The original record notes automatic prefix caching for DeepSeek.
- `--context-window N` attaches neighboring messages from the same conversation when N is positive (the original recommendation is 4). `EvidenceStore.get_context_window()` groups by conversation source prefix and sorts by capture time. `--auto-group-by-person` iterates known persons without a manually supplied `--person-key`.
- Added asynchronous `POST /api/extract`, using the CLI extraction parameters, and `POST /api/extract/preview`, which does not write results to the database.
- Added claim search, stats, detail, state change, batch lookup, and entity-key suggestions: `GET /api/claims/search`, `GET /api/claims/stats`, `GET /api/claims/{id}`, `PATCH /api/claims/{id}/state`, `GET /api/claims/batch`, and `GET /api/claims/entities`.
- Added paginated evidence listing, detail, soft deletion, JSON export, and vector search: `GET /api/evidence/list`, `GET /api/evidence/{id}`, `DELETE /api/evidence/{id}`, `GET /api/evidence/export`, and `POST /api/evidence/vector-search`. Added file upload and retrieval at `POST /api/upload` and `GET /api/files/{filename}`.
- Added `POST /api/db/backup`, `POST /api/db/restore`, `GET /api/db/doctor`, and `GET /api/db/status`. Status returns table counts and sizes, coverage, recent errors, and database file size.
- Added identity routes for setting self, listing people, and resolving WeChat identities: `POST /api/identity/set-self`, `GET /api/identity/persons`, and `POST /api/identity/resolve-wechat`.
- Added memory stats, listing, promote, demote, maintain, dream, candidates, candidate promotion, inspection, transitions, and cleanup under `/api/memory`. Added `POST /api/recall/feedback`.
- Added graph stats and audit, direction filtering on `GET /api/graph/neighbors` (incoming, outgoing, both), and `POST /api/graph/prune` for expired or low-confidence relations.
- Added `GET/PUT /api/settings/toml`, `POST /api/settings/open-file`, `GET /api/settings/data-dir`, and severity-filtered `GET /api/logs`. The frontend client and TypeScript types cover the main Web workflows; count actual routes from the assembled FastAPI app rather than a hand-maintained total.

### Web interface and reliability

- Chat gained LLM settings, pinned conversations, shared conversation hooks, one-click code copy, Markdown, drag-and-drop uploads, image display, quick new conversations, stop and retry controls, and export. Other improvements include avatars, SSE indicators, time grouping, empty/loading states, a growing input, and graph node details.
- Added `/persons` with search, sorting, and person-card navigation, plus a thread-safe person-card LRU cache (256 entries, five-minute TTL). Added clickable Claim → Evidence → source lineage and multi-select actions for claims and evidence.
- Settings gained a Chinese/English selector, a raw TOML editor and a reusable numeric input. The extraction page gained a conversation selector; the claims page gained entity-key autocomplete.
- Added keyboard/ARIA support for tabs and an error boundary for lazy routes. Fixed graph node rendering and audited dark mode, responsive layouts, mobile use, translations, types, and response shape. Removed duplicate and dead code. Fixed SQL LIKE/FTS5 input handling and restricted ingest file paths.

## v0.2.0 (2026-05-21 development milestone)

### Evaluation, retrieval, and integrations

- Added 20-case retrieval regression (precision@K and set-Jaccard@k), a contradiction probe with an LLM judge and Wilson 95% intervals, and an evaluation glossary.
- Introduced `TrustContext` for trusted CLI and untrusted MCP inputs and the operation registry (28 operations and 11 MCP tools at that milestone). Added MCP write tools to add and update claims and tag evidence. MCP client integration covers STDIO, SSE, and Streamable HTTP.
- Added FTS5 search with the unicode61 tokenizer and sync triggers, one-hop graph augmentation, and regex extraction for wiki links, mentions, Chinese kinship terms, and frontmatter metadata. Added recall summarization and a feedback loop with promotion weights; graph thresholds changed from 2 to 3 shared tokens and from 0.65 to 0.70 confidence.
- Integrated incremental vector indexing through the mem0 adapter and `extract run --vector-index`. Expanded claim extraction coverage; the internal run is not a public benchmark.

### Graph, extraction, and operational details

- Graph explanations gained conflict groups, stable sorting by distance/confidence/relation ID, and bounded paths with `rank`, `relation_path`, `relation_ids`, hops, and stepwise explanations. Exposed CLI `graph explain`, `graph explain-conflicts`, and `graph paths` with their MCP counterparts.
- Adopted `graph link` as the recommended write entry point while keeping `graph add` compatible. Graph writes report actual stored relation IDs and `created` / `updated`. Multi-hop depth is implemented in graph neighbors and conflicts, `recall person --graph`, and `eternal_graph_neighbors`.
- Added the `ClaimRelationInferencer` protocol and explicit proposal, outcome, and audit shapes, distinguishing `unsupported_pair`, `insufficient_overlap`, and `no_relation`. `--infer-relations` is audit-only unless `--write-relations` is set; provider inference with `--relation-inference-mode llm` is also opt-in, with `rule` the default. Audits report candidates, proposals, skipped, failed, written, and previews; conflict resolution audits read the persisted claim.
- Enforced direction for explicit `--to-level` on `memory promote` / `memory demote`. Improved type constraints in person cards, graph reads, recall, and memory. Corrected gate checks to compare `GateDecision` values.
- Fixed lookups for `--evidence-ids` using `EvidenceStore.get_by_id`, warning on missing IDs, and reporting `llm_failures`. Persisted conflict audits via `ClaimStore.insert_conflict_audit`.
- Made cursor-reset failures visible and nonzero; ingest write errors include the database path, stage, and written count. Invalid `EvidenceStore.upsert_many` metadata now identifies evidence ID and source. Added filtered log tail access for `.openeternal/logs/openeternal.log`.
