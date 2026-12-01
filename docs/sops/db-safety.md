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

# SOP: Database Safety

**用途**：保护数据库操作安全

## When to Use

- 需要修改数据库 schema 时
- 需要运行 migration 时
- 需要清理测试数据时

## Commands

```bash
# 备份
uv run openeternal db backup

# 查看数据库状态（schema 版本、计数）
uv run openeternal db status

# 应用待执行的版本化 migration
uv run openeternal db migrate

# 健康检查（--strict 时有 warning 也返回非零）
uv run openeternal db doctor --json --strict
```

## Pass/Fail Criteria

- **PASS**：migration 成功、doctor 无错误、备份存在
- **FAIL**：migration 失败、doctor 报错、备份缺失

## Common Failure Modes

1. **Migration 失败**：检查 SQL 语法、表依赖
2. **Doctor 报错**：根据错误类型修复（索引、约束、数据完整性）
3. **备份缺失**：先备份再操作

## Safety Rules

- **禁止手动改 DB**：所有 schema 变更走 migration
- **禁止删除生产数据**：测试数据用测试 DB
- **必须先备份**：migration 前必须有备份
- **恢复要显式确认**：`db restore` 需要 `--force`

## Cleanup

无需特殊清理。确保备份文件存在。
