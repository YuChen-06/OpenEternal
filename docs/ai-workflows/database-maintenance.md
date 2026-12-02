# Database Maintenance Workflow

English · [简体中文](database-maintenance.zh-CN.md)

> Check database health, run doctor diagnostics, create backups, and manage migrations.

## Trigger Conditions

- Database corruption suspected
- Migration needed after upgrade
- Backup required before high-risk operation
- Health check for production monitoring

## CLI Steps

Confirm the target database first. Follow the [database safety SOP](../sops/db-safety.md) before any write. Restore is a separate, destructive operation: confirm the backup and target before using `--force`.

```bash
# Check database status
openeternal db status

# Run doctor diagnostics
openeternal db doctor --json --strict

# Create backup
openeternal db backup

# Run migrations
openeternal db migrate

# Re-check schema and integrity after migration
openeternal db status
openeternal db doctor --json --strict
```

To restore instead of migrating, substitute the path to a verified backup in `openeternal db restore --from /path/to/backup.db --force`.

## API Steps

The database doctor and dashboard require admin access on an authenticated server. The HTTP doctor reports its result in `ok` and has no `strict` parameter. Use CLI `--strict` when a nonzero exit status is needed.

```bash
# Check database status
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" http://localhost:8000/api/db/status

# Run doctor
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" http://localhost:8000/api/db/doctor

# Dashboard with activity
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" http://localhost:8000/api/db/dashboard
```

## Verification

```bash
# Full health check
openeternal db doctor --json --strict | jq -e '.ok'

# Check table counts
openeternal db status --json | jq '{evidence: .counts.evidence, claims: .counts.claim}'

# Verify current schema version
openeternal db status --json | jq '.schema_version'
```

## Doctor Checks

CLI `db doctor` reports database paths, table presence and counts, schema version, SQLite PRAGMAs and audit warnings. The audits cover evidence references, identity and graph-relation integrity. This is not a backup verification or a full-text-index integrity test. An explicit claim-relations migration has a separate `db preflight-claim-relations-unique` gate.

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Doctor reports warnings | Depends on the audit | Read `warnings` and confirm the target before acting |
| Backup fails | Insufficient space or write permission | Check the destination and keep the last known-good backup |
| Migration fails | Depends on the migration | Read the error and verify the backup and preflight before retrying |

## Related

- [Database models](../../src/openeternal/infrastructure/db/models.py) and [migrations](../../src/openeternal/infrastructure/db/migrations.py)
- [Database diagnostics](../../src/openeternal/infrastructure/db/diagnostics.py) and [Web API reference](../../web/server/README.en.md)
