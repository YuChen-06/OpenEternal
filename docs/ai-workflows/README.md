# AI Workflows

English · [简体中文](README.zh-CN.md)

> Reusable workflow summaries for common OpenEternal operations.
> Each workflow includes: trigger conditions, CLI/API steps, verification commands, and common issues.

## Workflows

| Workflow | File | Description |
|----------|------|-------------|
| Evidence Ingestion | [evidence-ingestion.md](evidence-ingestion.md) | Import local files, WeChat, or text into evidence store |
| Claim Extraction | [claim-extraction.md](claim-extraction.md) | LLM-powered extraction with context windows and dedup |
| Memory Lifecycle | [memory-lifecycle.md](memory-lifecycle.md) | Promote/demote/dream memory operations |
| Graph Operations | [graph-operations.md](graph-operations.md) | Add relations, query neighbors, explain conflicts |
| Database Maintenance | [database-maintenance.md](database-maintenance.md) | Status checks, doctor, backups, migrations |

## Testing

All workflows can be verified with:

```bash
# Full test suite
uv run pytest -q

# Governance checks
uv run python scripts/run_governance_checks.py

# Specific workflow tests
uv run pytest tests/unit/test_claim_store.py -q
uv run pytest tests/unit/test_extraction_pipeline.py -q
```
