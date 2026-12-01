---
sop_id: wechat-daily-sync
version: 1
title: "WeChat Daily Sync"
description: "Daily incremental WeChat ingestion with backup and verification"
confidence: 0.9
evidence_refs: []
last_verified_at: "2026-05-13"
applicable_when:
  - "wechat source has new or changed files"
  - "routine daily sync or source refresh"
preconditions:
  - "db status shows healthy"
  - "wechat export directory exists and contains files"
steps:
  - name: backup
    command: "uv run openeternal db backup"
    description: "Create timestamped backup before sync"
    fail_action: abort
  - name: dry-run
    command: "uv run openeternal ingest --source wechat --wechat-db {wechat_db_path} --dry-run --wechat-incremental"
    description: "Preview ingestion changes without writing"
    fail_action: abort
  - name: apply
    command: "uv run openeternal ingest --source wechat --wechat-db {wechat_db_path} --wechat-incremental"
    description: "Apply incremental ingestion"
    rollback: "uv run openeternal db restore --from <backup.db> --force"
    fail_action: abort
  - name: doctor
    command: "uv run openeternal db doctor --json --strict"
    description: "Verify database health after sync"
    fail_action: warn
inputs:
  - name: wechat_db_path
    description: "Path to WeChat export directory"
    default: ".openeternal/sources/chat/wechat"
outputs:
  - name: backup_path
    description: "Path to created backup in .openeternal/exports/backups/"
  - name: doctor_report
    description: "Doctor JSON report with warnings and errors"
failure_modes:
  - condition: "doctor reports new warnings not present before sync"
    action: "Review doctor output. If warnings indicate data corruption, restore from backup."
  - condition: "parse_errors count increased"
    action: "Check source files for format issues. Consider targeted batch with --wechat-start-index/--wechat-max-files."
  - condition: "wechat_files_selected=0 in dry-run"
    action: "Normal - no changed files. Verify source directory if unexpected."
documentation_ref: "docs/USAGE.md"
contract_ref: "evals/contracts/identity-wechat.md"
---

# WeChat Daily Sync

## Overview

Standard daily workflow for syncing WeChat chat data into OpenEternal. Uses incremental mode to process only changed files, with automatic backup and health verification.

## When to Use

- Daily routine sync when WeChat export directory has new or changed files
- Source refresh after adding new chat exports
- NOT for full resync (use `--wechat-start-index`/`--wechat-max-files` for that)

## Prerequisites

- WeChat export directory exists at configured path
- Database is healthy (`db status` shows no critical issues)
- Sufficient disk space for backup

## Execution

Run each step in order. If a step with `fail_action: abort` fails, stop and investigate.

### Step 1: Backup

```bash
uv run openeternal db backup
```

Creates a timestamped backup in `.openeternal/exports/backups/`. Record the backup path for potential rollback.

### Step 2: Dry Run

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --dry-run --wechat-incremental
```

Preview what will be ingested. Check:
- `wechat_files_selected` count is reasonable
- No unexpected parse errors
- If `wechat_files_selected=0`, no sync needed

### Step 3: Apply

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --wechat-incremental
```

Apply the ingestion. This updates the ingest state signature.

### Step 4: Doctor

```bash
uv run openeternal db doctor --json --strict
```

Verify database health. Compare warnings with pre-sync state.

## Rollback

If doctor reports issues:

```bash
uv run openeternal db restore --from <backup.db> --force
```

Then re-run `db status` and `db doctor --json --strict` to confirm.

## References

- Detailed usage: `docs/USAGE.md` section 4
- Eval contract: `evals/contracts/identity-wechat.md`
