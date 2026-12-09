# OpenEternal User Guide

[简体中文](USAGE.md) · **English**

Use this guide for daily operation and troubleshooting after the quick start.

See the [documentation index](README.md) for other guides and engineering references.

**Jump to:** [Installation](#1-installation-and-environment) · [Data root](#2-data-root) · [Demo](#3-quick-start) · [Database operations](#4-database-management-cli) · [Routine WeChat sync](#5-routine-wechat-sync) · [Recall, graph, memory, and extraction](#7-recall-and-graph-cheatsheet) · [SOP](#8-standard-operating-procedures) · [LLM](#81-llm-debugging) · [MCP](#82-mcp) · [Troubleshooting](#10-troubleshooting)

## 1. Installation and Environment

Follow the [English quick start](../README.md#quick-start) to prepare the environment, build the frontend, and install from source. When working from the repository root, run the commands below through `uv run openeternal …` unless the example already includes it.

See the [contribution guide](../CONTRIBUTING.md) for development dependencies, tests, and contribution workflow.

## 2. Data Root

The default data root is `~/.openeternal/`. `OPENETERNAL_DATA_DIR` can point to another directory under your home directory or current working directory. Paths shown with the `.openeternal/` prefix illustrate that layout; explicit `./.openeternal/` examples point to the checkout's directory, not to your home directory.
- Canonical database: `.openeternal/db/openeternal.db`
- Shadow or probe databases: `.openeternal/db/openeternal_extract_*.db`
- Source data: `.openeternal/sources/`
  - Full WeChat export: `.openeternal/sources/chat/wechat`
- Sample or probe input: `.openeternal/sources/chat/wechat_sample`
- Exports: `.openeternal/exports/`
- Database backups: `.openeternal/exports/backups/`
- State: `.openeternal/state/`
- Local media cursor: `.openeternal/state/local_media_cursor.json`
- WeChat incremental sync state: `.openeternal/state/wechat_ingest_state.json`
- Vectors: `.openeternal/vector/`
- Logs: `.openeternal/logs/openeternal-YYYY-MM-DD.log`

Current governance rules:

- Only `.openeternal/db/openeternal.db` is the canonical database.
- Keep `openeternal_extract_*.db` for active shadow or probe audit windows only; do not treat these files as a production source of truth.
- Keep backup snapshots referenced explicitly by active or completed checkpoints, or the rollback snapshot taken immediately before the most recent high-risk write to the live database.
- `local_media_cursor.json` only supports incremental local media ingest. Normal operator state should not point at a temporary pytest data root.
- `wechat_ingest_state.json` only supports WeChat changed-file sync and must not be mixed with the local media cursor.

## 3. Quick Start

For a first run, use the isolated demo configuration in the [quick start](../README.md#quick-start), not a database containing your own records. By default, `init` prepares the database schema without adding demo data. Pass `--demo` to load examples into the isolated demo database; `--no-demo` remains supported.

```bash
# Initialize the database and explicitly load demo data
openeternal init --demo

# Initialize the schema without loading demo data
openeternal init

# Return JSON output
openeternal init --demo --json
```

After initialization, try these commands:

```bash
# List all claims (JSON Lines)
openeternal claim list --json

# Retrieve a person card in the default JSON format (no LLM call)
openeternal recall person --name Alice

# Explore a claim's neighbors in the graph
openeternal graph neighbors --claim-id demo-claim-001

# Search the demo's Chinese text
openeternal evidence search --query "咖啡"
```

The demo includes 5 evidence records, 12 claims (preference, event, relation, identity, opinion, and boundary), and 3 graph relations. It models a small personal knowledge store.

## 4. Database Management (CLI)

- Check database status and inspect the migration preflight:
```
uv run openeternal db status
uv run openeternal db doctor --json --strict
uv run openeternal db preflight-claim-relations-unique --json --strict
```
- Logs and debugging:
```
uv run openeternal --verbose db status          # Emit DEBUG logs on stderr
uv run openeternal --log-level INFO db status   # Set the stderr log level
```
 The file logger writes DEBUG logs to `.openeternal/logs/openeternal-YYYY-MM-DD.log`, rotates at midnight, compresses rotated files, and keeps them for 30 days.
- To add the UNIQUE/FK constraints for `claim_relations`, run `db backup`, optionally `db doctor --json --strict`, then `db preflight-claim-relations-unique --json --strict` before explicitly running `db migrate --claim-relations-unique`. The broader doctor audit can exit on warnings unrelated to this migration. The execution gate is a canonical target with `preflight.ready_for_unique_migration=true`. Preflight does not alter schema or clean data. `requires_backup` refers only to the canonical migration path. For an already-migrated canonical target, preflight returns `migration_state=already_applied` and `already_applied=true`; its `recommended_steps` shift to acknowledging the no-op and optional broader auditing. Only the explicit migration command applies this DDL; normal runtime and plain `db migrate` do not. Rerunning it on an already-migrated canonical database returns a successful no-op. Both success paths include the `post_migration_audit` receipt; doctor is not the sole verifier for an already-applied schema.
- Check database health:
```
uv run openeternal db health
uv run openeternal db health --json
```
- Import evidence from a legacy database:
```
uv run openeternal db import-legacy --from /path/to/legacy.db
```
- Minimal ingest and retrieval:
```
uv run openeternal ingest --source text --text "hello world" --db ./.openeternal/db/openeternal.db
uv run openeternal evidence list --json --limit 5
uv run openeternal evidence list --since 2026-04-01 --until 2026-04-30 --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence search --query "hello" --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence search --query "meeting" --since 2026-04-01 --until 2026-04-30 --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence show <evidence_id> --db ./.openeternal/db/openeternal.db
```
- Configure identity:
```
uv run openeternal identity set-self --platform wechat --platform-user-id <wxid>
uv run openeternal identity import-aliases --path ./aliases.json
uv run openeternal identity resolve-wechat-senders --dry-run --offset 0 --limit 100
uv run openeternal identity resolve-wechat-senders --offset 0 --limit 100
uv run openeternal db doctor --json
```
- Keep aliases unambiguous. Do not import the same alias for multiple `person` records. The schema does not enforce global uniqueness, but `db doctor` flags collisions.
- `resolve-wechat-senders` reads existing WeChat evidence, populates canonical sender information in `person/platform_identity/person_alias`, and writes back to `metadata_json.people`. It does not change the ingest contract.
- Within a process, the database runtime reuses the engine and session factory for a resolved database path and initializes its schema once. This stabilizes connections for frequent CLI reads and long-running processes.

## 4.1 Query Entry Points (A/B/C/D)

| Query type | Question | CLI entry points | Status |
|---|---|---|---|
| A. Find an item | Did I record this earlier? | `evidence search`, `evidence show` | Supported |
| B. Inspect a time window | What was I doing then? | `evidence list/search --since --until`; `recall person` with provenance and `captured_at` | Raw evidence can be filtered by time |
| C. Explore a topic | What relates to this person, project, or course? | `recall person`, `tag evidence`, `claim`, `graph` | Supported |
| D. Organize and summarize | Can you organize these fragments? | `recall person`, `recall person --timeline`, `recall person --suggest-categories`, `recall person --graph` | Partial |

Scope:

- There is no general-purpose `ask`, `summary`, or standalone `timeline` command.
- The time filters in B return raw evidence, not semantic summaries. See section 7 for the separate `recall overview` command.
- D provides evidence-backed, person-centered recall and structured timelines, not arbitrary question answering or summarization.
- `recall person --suggest-categories` returns read-only `category_suggestions` in allowlisted namespaces with claim and evidence support. It does not apply them automatically.

## 5. Routine WeChat Sync

For a database whose historical sender canonicalization has completed (`legacy_flat_sender_count=0`), use incremental sync rather than continuing backlog cleanup. Check your own database before assuming it is in that state.

The routine workflow is backup → incremental dry-run → incremental apply → compare doctor results.

Example:
```
uv run openeternal db backup
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --wechat-incremental
uv run openeternal db doctor --json --strict
```

Backup and rollback:

- Backups default to `.openeternal/exports/backups/`.
- Restore command: `uv run openeternal db restore --from <backup.db> --force`.
- Restore creates a pre-restore safety backup. Use the returned `safety_backup_path` to recover from a failed restore or roll back manually.
- Restore invalidates the target database's runtime cache; subsequent CLI invocations do not need an extra runtime restart.
- Consider rollback when post-sync doctor results change unexpectedly or `parse_errors` increase abnormally.
- Preserve snapshots referenced by active or completed plans and the latest rollback snapshot before a high-risk write. The operator can archive or remove temporary snapshots superseded by later verified checkpoints.
- After rollback, rerun `db status`, `db doctor --json --strict`, and the target batch's `--dry-run`.

Prefer changed-file incremental sync over rescanning a growing export. After applying, a second dry run can check whether work remains:

```bash
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
```

Incremental behavior:

- Selects only changed or new files to reduce repeated work and exposure to large rescans.
- `--wechat-start-index` and `--wechat-max-files` apply only to the changed subset.
- State signatures live in `.openeternal/state/wechat_ingest_state.json`.
- `--dry-run` never writes state. Signatures update only after a successful live write.
- If no files changed, the normal summary reports `wechat_files_selected=0`, suitable for unattended checks.
- If many files changed, use small windows. Changed files not yet processed are not marked synced.

Operating defaults:

- Use `--wechat-incremental` for routine sync and source refresh.
- Treat explicit `--wechat-start-index` / `--wechat-max-files` repair batches as tools for known schema drift, parsing fixes, or source replay, not as the default workflow.

## 6. Manual and Live Probes (Optional)

These scripts are outside the default tests and CI. They require real API credentials and skip when required credentials or dependencies are missing. Only use data you are authorized to send to the configured provider.

- `uv run python tests/manual/run_miniset.py 5`: assess extraction quality on a small sample; reports go to `.openeternal/reports/miniset/`.
- `OPENETERNAL_RUN_MANUAL_TESTS=1 uv run python tests/manual/run_openrouter_embedder.py`: OpenRouter embedding live probe. Without the environment flag, this returns `skipped=true`.

See the [manual test guide](../tests/manual/README.md) for scope and restrictions.

## 7. Recall and Graph Cheatsheet

### Evidence and Claims

Inspect source evidence and make targeted corrections:
```
uv run openeternal evidence show <evidence_id>
uv run openeternal evidence search --query "关键词" --limit 20 --json
uv run openeternal evidence search --query "关键词" --since 2026-04-01 --until 2026-04-30 --limit 20 --json
uv run openeternal evidence list --since 2026-04-01 --until 2026-04-30 --limit 50 --json
uv run openeternal evidence delete <evidence_id>
uv run openeternal evidence delete <evidence_id> --restore
uv run openeternal claim show <claim_id>
uv run openeternal claim update-state <claim_id> flagged
uv run openeternal claim update-state <claim_id> incorrect
uv run openeternal tag evidence --evidence-id <id> --person-key person:mother --remove
```
- `evidence delete` soft-deletes evidence. It preserves the audit trail while excluding the record from default list, search, and recall.
- `evidence list/search --since --until` provides direct time-window filtering for query type B. It returns raw evidence, not a period summary.
- Export evidence with a time range: `uv run openeternal evidence export --out evidence.json --since 2026-04-01 --until 2026-04-30`.
- Use `claim update-state` when a claim should no longer appear as a current fact.
- List claims: `uv run openeternal claim list --json --limit 20`.
- Filter claims by time: `uv run openeternal claim list --since 2026-04-01 --until 2026-04-30 --json`.
- Export claims with a time range: `uv run openeternal claim export --out claims.json --since 2026-04-01 --until 2026-04-30`.
- Search claims: `uv run openeternal claim search --query "关键词" --json`.
- Audit claim integrity (including orphans): `uv run openeternal claim audit`. Preview repairs with `uv run openeternal claim audit --fix-orphans --dry-run` or apply them with `uv run openeternal claim audit --fix-orphans`.
- Claim statistics: `uv run openeternal claim stats` or `uv run openeternal claim stats --json`.
- Review claim flags: `uv run openeternal claim review-flags --claim-id <id> --dismiss PII`.
- Deduplicate claims: preview with `uv run openeternal claim dedup --dry-run`; apply with `uv run openeternal claim dedup --apply`.
- List entities: `uv run openeternal entity list` or `uv run openeternal entity list --namespace person --state active --limit 50 --json`.
### Graph Exploration

- Graph neighbors: `uv run openeternal graph neighbors --claim-id <claim_id>`.
- Explain a graph relation: `uv run openeternal graph explain --claim-id <claim_id>`.
- Explain graph conflicts: `uv run openeternal graph explain-conflicts --claim-id <claim_id>`.
- Explain graph paths: `uv run openeternal graph paths --from-claim-id <source> --to-claim-id <target>`.
- Remove low-confidence edges: preview with `uv run openeternal graph prune --min-confidence 0.5 --dry-run`; apply with `uv run openeternal graph prune --min-confidence 0.5`.
- Inspect relation quality statistics: `uv run openeternal graph audit --json`.
- `graph link/add` only accepts existing claim IDs. Missing endpoints are rejected rather than saved as dangling edges.
- Failed `graph link/add` JSON includes a stable `reason`: at minimum `missing_claim_endpoint`, `invalid_relation_type`, or `referential_integrity_lost`. Unexpected failures still use generic `write_error`.
- In databases with the explicit `claim_relations` UNIQUE/FK migration applied, a repeated write to the same directed edge first uses a conflict-aware insert or no-op, then existing application-level merge rules. Bootstrap and legacy databases retain compatibility behavior.
- In the bootstrap or legacy compatibility path, rare recovery drift returns `referential_integrity_lost`, not bare `None` or a generic caller error.
- Associate evidence with people:
```
uv run openeternal tag evidence --evidence-id <id> --person-key person:mother
uv run openeternal tag evidence --batch ./tags.jsonl
```
- `recall person --graph` first uses a related claim's own `person:*` key. If the related claim lacks a person key but its evidence has `metadata_json.people`, the graph may use that only when exactly one fallback person remains after excluding the source person. Multiple candidates are ambiguous and excluded.
- `graph explain` returns stable `relation`, `direction`, `source_claim`, `target_claim`, and `explanation` fields for examining a single hop.
- `graph paths` returns stable `rank`, `hop_count`, `path_confidence`, `node_path`, `relation_path`, `relation_ids`, and `steps` fields; each step also returns `traversal_direction=forward|reverse`. This is a bounded path between two claims, not an open-ended summary.
- `graph explain`, `graph explain-conflicts`, and `graph paths` return `support_mode=speculative` and `support_note`. These graph relationships are inferred context, not grounded facts.
- `recall person` and `recall person --graph` show only `state=active` claims by default. Non-active claims remain available for audit and operator workflows.
- The `related_persons` JSON from `recall person --graph` includes `related_claim_ids`, `relation_ids`, `evidence_ids`, `inferred_by`, `graph_distance`, `is_direct`, `used_evidence_people_fallback`, `claim_count`, `provenance_evidence_count`, `relation_count`, `summary`, and a minimal `representative_path` receipt. Use `related_claim_ids` for claim-level inspection. `claim_count` counts canonical related claims at the relation level; `evidence_count` remains an alias for that value, while `provenance_evidence_count` counts actual evidence. The receipt includes `node_path`, `relation_ids`, `relation_path`, `path_confidence`, and step anchors for follow-up with `graph paths`, `graph explain`, or `graph explain-conflicts`.
- Top-level `graph_overview` exposes `related_person_count`, `direct_relation_count`, `fallback_relation_count`, and `top_related_person_keys`. These are stable, read-only aggregates of sorted `related_persons`.
- Top-level `graph_stats.total_relations`, `implies`, `contradicts`, and `related_to` count distinct stored relations projected into the same filtered graph. These are not interchangeable with `graph_overview.related_person_count` and exclude relations omitted by the active-claim and fallback filters.
- Top-level `conflict_spotlight` aggregates only `related_persons` with `relation=CONTRADICTS`. Its `top_conflicts[]` shares the relation-level `claim_count` and `evidence_count` alias, `related_claim_ids`, and `representative_path` receipt with `related_persons[]` for claim-level inspection. This is speculative graph context, not a grounded conflict judgment.
- `related_persons` ranks closer `graph_distance` first, then `CONTRADICTS > IMPLIES > RELATED_TO`, then `used_evidence_people_fallback=false`, greater `relation_count`, higher representative confidence, and finally `target_person_key`.
- `related_persons[].relation` and `summary` reflect the nearest hop's relation type. `confidence` is also representative of the nearest hop, not an average across hops.
- `recall person --graph --format markdown` prints distance, direct and fallback status, provenance, summary, and a minimal `representative_path` hint for each related person. Use JSON for detailed structured fields.
### Person Recall, Timelines, and Categories

- `recall person --timeline` returns timeline buckets grouped by `day` or by month with `--timeline-granularity month`. Buckets include `evidence_ids`, `claim_ids`, `claim_highlights`, and `session_memory_ids`. This is deterministic organization, not an open-ended summary.
- Timeline bucket `claim_ids` and `claim_highlights` use the full visible evidence support and are not truncated by `--limit-claims`. The top-level `claims[]` remains a display window.
- Timeline `session_memory_ids` and `session_memory_count` use all eligible sessions and are not truncated by `--limit-session-memories`. The top-level `session_memories[]` remains a display window.
- `recall person --suggest-categories` builds suggestions from the full eligible active recall support, independently of `--limit-claims` and the top-level `claims[]` display window.
- Structured `category_suggestions` are limited to the `topic:*`, `user.project.*`, and `user.preference.*` namespaces. Each includes `support_claim_ids`, `support_evidence_ids`, `support_claim_count`, and `support_evidence_count`.
- Suggestions are person-centered and read-only, and require human review. They are not applied or written back automatically and do not include free-form classifier output.
### Memory Inspection and Maintenance

- Read-only `memory inspect --claim-id <claim_id>` returns action-keyed JSON, with eligibility and separate `suggested_next_level` and `decision_basis` for `promote` and `demote`. If supplied, `--now-iso` must be an ISO-8601 timestamp.
- `recall topic --query "关键词"` retrieves relevant claims for a topic and returns structured results.
- `recall overview` provides a semantic time-window review across people: `uv run openeternal recall overview --since 2026-01-01 --until 2026-12-31` or `uv run openeternal recall overview --since 2026-01-01 --until 2026-12-31 --format json`.
- `recall feedback --claim-id <claim_id> --signal positive|negative|neutral` submits claim quality feedback, which affects memory promotion weighting.
- Read-only `memory candidates --action promote|demote` lists eligible candidates before running `memory promote/demote/cleanup`. If supplied, `--now-iso` must be an ISO-8601 timestamp.
- `memory promote-candidates` promotes currently eligible candidates in a batch and records transitions. A claim that also qualifies for demotion, or whose level changed before the write, returns `skipped` or `unchanged` with a small action-keyed inspection receipt rather than conflicting with stale cleanup. If supplied, `--now-iso` must be an ISO-8601 timestamp.
- `memory cleanup --level working` selects stale working claims by last-seen cutoff, rather than sampling recently created rows. Its audit reports `demoted`, `unchanged`, and `skipped`. Overlapping promotion eligibility or a concurrent level change produces an action-keyed inspection receipt instead of a silent write. If supplied, `--now-iso` must be an ISO-8601 timestamp.
- `memory transitions --json` reports `decision_basis` for each transition. It is recorded for recall auto-promotion and stale cleanup demotion; manual CLI promotion/demotion and historical rows retain `decision_basis=null` for compatibility.
- Filter memory by time:
  - `uv run openeternal memory list --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory transitions --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory stats --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory session-list --session-id <id> --since 2026-04-01 --until 2026-04-30`
- Add session memory: `uv run openeternal memory session-add --session-id demo --user-id user:default --content "用户提到喜欢咖啡"`.
- Inspect session memory: `uv run openeternal memory session-inspect --session-memory-id <id>`.
- `memory auto-maintain --interval 3600` loops through promotion, demotion, and expiry. For a single pass, use `memory maintain`; use a single pass if scheduling with cron, or the looping command in a long-running process.
- `memory dream` consolidates memory through batch deduplication and confidence decay:
  - Dry run is the default; it reports statistics without writing data.
  - `--no-dry-run` applies changes: merge fuzzy duplicates (Jaccard ≥ 0.8) and decay confidence on stale claims exponentially.
  - `--halflife-days 180` sets the half-life (default: 180 days).
  - `--outdated-threshold 0.3` sets the outdated threshold (default: 0.3).
  - `config.toml` supplies defaults from `[dream]`; CLI arguments override them.
  - Examples: `uv run openeternal memory dream --dry-run`; `uv run openeternal memory dream --no-dry-run --halflife-days 90`.
- `recall person --track-access` is the person-recall CLI path that can trigger automatic promotion; ordinary person recall is read-only by default. When a claim is actually promoted, the corresponding item includes `auto_promotion` with `from_level`, `to_level`, `reason`, `triggered_by`, and a minimal decision basis. No-op paths omit the field.
- `recall person --show-memory-audit` adds an opt-in, read-only `memory_audit` section to base JSON recall:
  - Top-level `memory_audit.scope` is always `visible_claims_only`.
  - It summarizes memory levels and promote, demote, and mixed eligibility for the visible `claims[]`, plus the actual `auto_promoted_claim_count` from this recall.
  - Each visible claim also gets a `memory_audit` block that reuses the `MemoryLevelManager.inspect_claim()` contract for `eligible_actions` and action-keyed `decision_basis`.
  - This is not a scheduler or a database-wide automation plan. It is off by default and cannot be combined with `--graph`.
- If recall promotes a claim into a level the current view excludes, the claim will not remain in that response.
### Recall Answer Boundaries

- `recall person` and `recall person --graph` return an explicit `answer_contract`:
  - `grounded`: supported by active claims and traceable evidence.
  - `speculative`: partial support, flagged or inferred support, or graph clues only.
  - `refused`: not enough evidence to answer safely, or an unresolved conflict.
- The top-level `answer_contract` uses all eligible active claim and evidence support, not the `--limit-claims` display window. `grounded_claim_ids` can therefore include claims absent from `claims[]`.
- In graph recall, `related_persons` and `conflict_spotlight` do not change the top-level `answer_contract`. Their inferred nature is noted separately in `support_mode/support_note`.
- Graph recall uses full eligible active support for `related_persons`, `graph_overview`, and `conflict_spotlight`, not the `--limit-claims` view.
- Graph recall retains the base top-level `claim_count`, `claims[]`, `evidence_count`, and `evidences[]` fields and compatibility fields `claims_count`, `mentions_count`, and `evidence_ids`. See the following item for the distinction between total matched evidence and the display window.
- In graph recall, `first_seen` and `last_seen` use all visible matched evidence, regardless of `--limit-evidence`. Top-level `evidence_count` counts all matched visible evidence as in base recall, while `evidences[]` and `evidence_ids` reflect the display window.
- `recall person --graph --show-scores` passes reranking diagnostics through to top-level `claims[]`.
- Base and graph recall do not show another `person:*` entity's claims as facts about the requested person merely because evidence overlaps. Shared evidence may still surface non-person side claims, such as topics, projects, preferences, and relations.
- When refusal is due to `conflict_detected`, `answer_contract` includes a representative `conflict_receipt`: `grounded_claim_id`, `counterparty_claim_id`, `counterparty_claim`, `relation_ids`, `distance`, `conflict_count`, `max_confidence`, and `summary`. Follow up with `graph explain-conflicts` or claim inspection.
- This `conflict_receipt` records an evidence-grounded refusal. It is not the same as the speculative graph `conflict_spotlight`.
- Graph relations in `recall person --graph` are speculative context by default, not grounded facts.

### Claim Extraction and Relation Write-back

For higher-signal extraction candidates, narrow the evidence explicitly rather than processing recent evidence indiscriminately:
```
uv run openeternal extract run --limit 20 --source-type chat_text --self-only --min-content-length 120
```
- Filter extraction by time: `uv run openeternal extract run --since 2026-04-01 --until 2026-04-30 --limit 20`.

By default, extraction skips evidence already cited by an active claim. Override this only when intentionally revisiting earlier inputs:
```
uv run openeternal extract run --limit 20 --source-type chat_text --self-only --min-content-length 120 --include-claimed-evidence
```

If a new claim exactly matches an active claim by `entity_key`, `claim_type`, and normalized `content`, `extract run` merges the new `evidence_ids` into the existing row instead of inserting a duplicate. `claims_merged_exact_duplicates` reports the matches. For `--infer-relations` or `--write-relations`, the merged active claim still counts as touched in this batch, and the bridge lookback uses the current touch time rather than the original `created_at`.

For `claim_type=relation`, the candidate bridge uses a bridge-only `relation_scope_key`. For example, `user.relation.xiaoli.history` and `user.relation.xiaoli.current` can share scope `user.relation.xiaoli` for candidate selection, inference, or optional write-back. This neither rewrites persisted `entity_key` nor weakens exact duplicate matching.

`graph_candidate_preview_json` includes `left_entity_key` and `right_entity_key` to distinguish the shared candidate scope from each persisted claim key.

With `--infer-relations` or `--write-relations`, relation auditing, inference, and write-back use only the current batch's `state=active` claims. Claims marked `flagged` by `MemorySafetyGate` are saved for auditing but excluded from proposals and write-back.

When `--write-relations` hits a known rejection, `relation_write_failure_preview_json` returns a stable `failure_reason` where available. The minimum contract includes `missing_claim_endpoint` and `referential_integrity_lost`; unexpected failures use generic `write_error`.

Relation auditing, inference, and write-back may pair a current active claim with a persisted active claim matching the batch's `entity_key`. At least one endpoint must be an active claim from this batch; existing-to-existing relations are not backfilled.

Writing back an existing relation merges old and new `evidence_ids` with stable deduplication rather than replacing previous provenance.

If an existing relation has `inferred_by=user`, automated rule or model writes preserve its writer and confidence. They only merge provenance and update `updated_at`.

For other relations, automation never lowers confidence. Only a result that actually raises stored `confidence` can update stored `inferred_by`; an equal- or lower-confidence result preserves the writer.

## 8. Standard Operating Procedures

- List procedures: `uv run openeternal sop list --json`.
- Inspect audit history for a procedure by ID, for example `uv run openeternal sop audit db-safety --json`.

The CLI includes the [canonical procedures](sops/README.md) in the Python wheel and reads them from `docs/sops/` in a source checkout when packaged copies are absent.

## 8.1 LLM Debugging

- Generate text through the configured LLM: `uv run openeternal llm generate --prompt "你好"`.
- Ordinary JSON person recall does not need an LLM. To generate a narrative via `recall person --format summary`, configure a provider and review what content it may receive.

## 8.2 MCP

OpenEternal can act as an MCP server for hosts such as Claude Desktop and Cursor. See the [setup guide](mcp_setup.en.md).

**Server mode** (for a host such as Claude Desktop):
- Installed entry point: `openeternal mcp serve`.
- Exposes 11 tools across ingest, recall, claims, evidence search, graph, and person tagging.
- Includes privacy and injection checks and an audit trail.
- Transport: stdio.
- For tool groups and approval policies, see the [tool reference](mcp_tools.md) and [setup guide](mcp_setup.en.md).

**Built-in MCP client CLI** (connects to configured external servers):
- List tools: `openeternal mcp list-tools --server <name>`.
- Call a tool: `openeternal mcp call-tool --server <name> --tool <tool_name> --args '{"key": "value"}'`.
- Batch calls: `openeternal mcp batch --server <name> --tools '[{"tool":"<tool_name>","args":{}}]'`.
- `list-tools` does not accept `--transport` or `--command`; both values come from the MCP configuration.

## 9. Quality Checks and Audit Logs

- Run governance checks: `uv run python scripts/run_governance_checks.py`. The checks include ruff, mypy, pytest, coverage, temporary database smoke tests, and shadow database `db doctor --strict`.
- Install optional hooks with `uv run pre-commit install` to run governance checks and Gitleaks on commit.
- Run reliability smoke checks with `uv run python scripts/run_reliability_smoke.py --mode temp_db_mutation --no-output`. This uses a temporary database and does not read live data.
- View the operator audit log: `uv run openeternal db audit-log --limit 20`.
  - Filter by group and status: `uv run openeternal db audit-log --group ingest --status success`.
  - Filter by time: `uv run openeternal db audit-log --since 2026-04-01 --until 2026-04-30`.
  - The log records writes such as ingest, extraction, claim modifications, graph linking, evidence removal, identity, memory, and tagging.
- Preview audit log pruning with `uv run openeternal db audit-log-cleanup --days 90 --dry-run`. Remove `--dry-run` to delete matching entries only after reviewing the preview.

## 10. Troubleshooting

- If LiteLLM reports `Failed to fetch remote model cost map` at startup on a network that blocks the pricing lookup, you can set `LITELLM_LOCAL_MODEL_COST_MAP=true` in the process environment before starting OpenEternal. LiteLLM then uses the bundled price map, which can lag current prices. This only skips the price-map lookup; configured remote model calls still use the network.
- If doctor flags legacy files, review what is no longer needed in `.openeternal/exports/legacy-archive/` before archiving or removing it.
- If WeChat self identity is missing, run `identity set-self` before applying writes.
- To associate WeChat senders and contacts with people, first preview `identity resolve-wechat-senders --dry-run`, review the expected writes, and then run the actual command.
- If `db doctor` reports alias collisions or multiple self identities, correct the authoritative identity records before extending recall or contact matching.
- If `db doctor` reports duplicate directed edges or orphan claim endpoints in `claim_relations`, treat them as structural data problems. Doctor reports risks; it does not imply UNIQUE/FK enforcement.
- Before the `claim_relations` migration, use `db preflight-claim-relations-unique --json --strict`. It reports readiness and blockers as well as `migration_state`, `already_applied`, `schema_contract_enforced`, `canonical_db_path`, `resolved_db_is_canonical`, `audit_target_has_relevant_tables`, `explicit_execution`, `mutation_boundary`, and `recommended_steps`. It does not perform the migration. Non-canonical targets may be audited but never return `ready_for_unique_migration=true`.
- Follow the migration order in [Database Management](#4-database-management-cli). Even a non-canonical target that already has the migrated schema is audit-only: `preflight --strict` does not report it as success, and explicit migration rejects it. `requires_backup` describes the canonical migration path only. Both canonical success paths return `post_migration_audit`.
- To restore manually, choose the relevant backup from `.openeternal/exports/backups/` and pass it to `db restore --from ... --force`.
- Keep `openeternal_extract_*.db` for shadow audits and probes, not as a production source. Check `.openeternal/db/openeternal.db` to verify live state.
- `db import-legacy` and `db restore` change the SQLite file directly. Subsequent commands use fresh database state without a manual cache reset.
- If expanding the extraction window, retain the default `--skip-claimed-evidence`. Set `--include-claimed-evidence` only to revisit previously processed evidence.
- Fewer `claims_extracted` alongside more `claims_merged_exact_duplicates` usually means provenance was merged rather than extraction failed. Active claims merged this way can still participate in this batch's relation audit or inference.
- If a mem0 probe is missing credentials, either supply the configured provider's API key through the environment or leave the probe skipped.
- If the mem0 embedder call fails, check for duplicate definitions of `OPENETERNAL_MEM0_EMBEDDER_API_KEY`, such as a later placeholder overriding the real setting.

## 11. References

- [Documentation index](README.md)
- [Architecture overview](architecture/overview.md)
- [MCP setup](mcp_setup.en.md)
