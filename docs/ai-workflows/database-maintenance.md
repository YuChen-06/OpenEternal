# Database Maintenance Workflow

> Check database health, run doctor diagnostics, create backups, and manage migrations.

## Trigger Conditions

- Database corruption suspected
- Migration needed after upgrade
- Backup required before high-risk operation
- Health check for production monitoring

## CLI Steps

```bash
# Check database status
openeternal db status

# Run doctor diagnostics
openeternal db doctor --json --strict

# Create backup
openeternal db backup

# Restore from backup
openeternal db restore --from <backup.db> --force

# Run migrations
openeternal db migrate

# Re-check schema and integrity after migration
openeternal db status
openeternal db doctor --json --strict
```

## API Steps

```bash
# Check database status
curl http://localhost:8000/api/db/status

# Run doctor
curl http://localhost:8000/api/db/doctor?strict=true

# Dashboard with activity
curl http://localhost:8000/api/db/dashboard
```

## Verification

```bash
# Full health check
openeternal db doctor --json --strict | jq '.status'

# Check table counts
openeternal db status --json | jq '{evidence: .evidence_count, claims: .claim_count}'

# Verify current schema version
openeternal db status --json | jq '.schema_version'
```

## Doctor Checks

The `db doctor` command performs:

1. **Schema integrity** - Verify all tables exist with correct columns
2. **Foreign key consistency** - Check all FK references are valid
3. **FTS5 index health** - Verify full-text search indexes are intact
4. **Orphan detection** - Find claims without evidence, evidence without claims
5. **Backup status** - Check if recent backup exists

## Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Doctor fails | Schema mismatch | Run `db migrate` first |
| Backup fails | Disk space full | Clean old backups |
| Migration fails | Pending changes | Check git status, stash changes |

## Related

- Database schema: `src/openeternal/infrastructure/db/models.py`
- Migrations: `src/openeternal/infrastructure/db/migrations/`
- Doctor implementation: `src/openeternal/cli/db.py`
