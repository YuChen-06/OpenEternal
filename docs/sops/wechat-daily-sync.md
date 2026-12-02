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

<a name="overview"></a>
<a name="when-to-use"></a>

# WeChat daily sync

[简体中文](../i18n/sops/wechat-daily-sync.zh-CN.md) · [SOP index](README.md)

Use this procedure to import new or changed files from an existing WeChat export. The normal flow is backup, incremental preview, incremental import, and a database health check. It is not a full replay. If an explicit replay is needed, follow the [usage guide](../USAGE.en.md#5-routine-wechat-sync); batch flags in incremental mode still apply only to changed files.

## Prerequisites

- The WeChat export directory exists and contains files.
- `db status` shows no critical issues for the target database.
- There is enough disk space for a backup.

## Execution

Run each step in order. Stop and investigate if a step marked `fail_action: abort` in the frontmatter fails. Adjust the example source path if your export is elsewhere.

### Step 1: Backup

```bash
uv run openeternal db backup
```

Record the timestamped backup path in `.openeternal/exports/backups/` for a possible rollback.

### Step 2: Dry run

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --dry-run --wechat-incremental
```

Check that `wechat_files_selected` matches expectations and that there are no unexpected parse errors. If the count is `0` and no changes were expected, there is nothing to sync; if changes were expected, check the source directory.

### Step 3: Apply

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --wechat-incremental
```

A successful write updates the ingest state signature. A dry run does not update it.

### Step 4: Doctor

```bash
uv run openeternal db doctor --json --strict
```

Compare warnings and errors with the pre-sync baseline. If `parse_errors` increased, inspect the source file format and consider processing a smaller changed-file batch with `--wechat-start-index` and `--wechat-max-files`.

## Rollback

Investigate new warnings before restoring. If rollback is needed, verify the target database and use the pre-sync backup file recorded in step 1. Replace the example path with that backup; `--force` confirms a destructive restore.

```bash
uv run openeternal db restore --from "/path/to/pre-sync-backup.db" --force
```

After restoring, rerun `db status`, `db doctor --json --strict`, and the dry run for the affected batch.

## References

- [Usage guide: WeChat daily sync](../USAGE.en.md#5-routine-wechat-sync)
- [WeChat identity evaluation contract](../../evals/contracts/identity-wechat.md)
