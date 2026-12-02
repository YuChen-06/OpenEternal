---
sop_id: db-safety
version: 1
title: "Database Safety"
description: "Protect database operations from destructive actions"
confidence: 0.95
evidence_refs: []
last_verified_at: "2026-06-06"
applicable_when:
  - "modifying database schema"
  - "running migrations"
  - "cleaning test data"
preconditions:
  - "database backup exists"
steps:
  - name: backup-database
    command: "uv run openeternal db backup"
    description: "Create backup before any schema changes"
    fail_action: abort
  - name: check-status
    command: "uv run openeternal db status"
    description: "Run health check before changes"
    fail_action: warn
  - name: run-migration
    command: "uv run openeternal db migrate"
    description: "Apply pending versioned migrations"
    fail_action: abort
inputs: []
outputs:
  - name: safety-verdict
    description: "Backup exists, doctor passes, migration succeeds"
failure_modes:
  - condition: "migration failure"
    action: "Check SQL syntax and table dependencies"
  - condition: "doctor error"
    action: "Fix based on error type (index, constraint, data integrity)"
  - condition: "backup missing"
    action: "Create backup before proceeding"
documentation_ref: "docs/USAGE.md"
contract_ref: ""

---

<a name="sop-database-safety"></a>
<a name="when-to-use"></a>

# Database safety

[简体中文](../i18n/sops/db-safety.zh-CN.md) · [SOP index](README.md)

Use this procedure before changing the database schema, running migrations, or cleaning test data. Confirm that you are targeting the intended database and that a backup exists before modifying it.

## Commands

```bash
# Create a backup
uv run openeternal db backup

# Check the schema version and database counts
uv run openeternal db status

# Apply pending versioned migrations
uv run openeternal db migrate

# Check database health (strict mode exits nonzero on warnings too)
uv run openeternal db doctor --json --strict
```

## Pass/fail criteria

- **Pass:** the backup exists, migration succeeds, and the strict health check passes.
- **Fail:** the backup is missing, migration fails, or the strict health check fails.

<a name="common-failure-modes"></a>

## Common failures

1. **Migration fails:** check SQL syntax and table dependencies.
2. **Doctor reports an issue:** investigate the reported index, constraint, or integrity problem.
3. **No backup:** create one before proceeding.

<a name="cleanup"></a>

## Safety rules

- Do not edit the database schema by hand. Use versioned migrations.
- Do not delete production data. Use a test database to clean up test data.
- Back up before migration.
- Restoring replaces data. Confirm the target and backup before running `db restore` with `--force`.

No cleanup is required. Verify that the backup file is present. For more on database commands and recovery, see the [usage guide](../USAGE.en.md).
