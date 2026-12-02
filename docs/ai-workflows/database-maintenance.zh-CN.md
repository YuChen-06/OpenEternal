# 数据库维护工作流

[English](database-maintenance.md) · 简体中文

> 检查数据库健康状况、运行诊断、创建备份并管理迁移。

## 适用场景

- 怀疑数据库损坏。
- 升级后需要迁移。
- 高风险操作前需要备份。
- 日常监控需要检查健康状况。

## CLI 操作

先确认目标数据库。任何写操作前先读[数据库安全 SOP](../i18n/sops/db-safety.zh-CN.md)。恢复与迁移是两种操作，恢复会替换目标数据库；使用 `--force` 前必须核对备份和目标。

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

若要恢复而不是迁移，把 `openeternal db restore --from /path/to/backup.db --force` 中的路径换成已核验的备份文件。

## API 操作

启用鉴权时，数据库诊断和看板需要管理员权限。HTTP 诊断用 `ok` 返回结果，没有 `strict` 参数。需要以非零退出码表示诊断失败时，使用 CLI 的 `--strict`。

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

## 验证

```bash
# Full health check
openeternal db doctor --json --strict | jq -e '.ok'

# Check table counts
openeternal db status --json | jq '{evidence: .counts.evidence, claims: .counts.claim}'

# Verify current schema version
openeternal db status --json | jq '.schema_version'
```

## 诊断范围

CLI 的 `db doctor` 使数据库路径、表是否存在及其计数、schema 版本、SQLite PRAGMA 以及审计警告可见。审计覆盖证据引用、身份和图谱关系的完整性，不验证备份是否可恢复，也不是全文索引完整性测试。显式声明关系迁移使用单独的 `db preflight-claim-relations-unique` 预检。

## 常见问题

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| Doctor 报警告 | 取决于审计结果 | 查看 `warnings`，先确认目标数据库再处理 |
| 备份失败 | 剩余空间不足或没有写权限 | 检查目标位置并保留最近一份已知可用的备份 |
| 迁移失败 | 取决于具体迁移 | 查阅错误；重试前核验备份和预检结果 |

## 相关文档

- [数据库模型](../../src/openeternal/infrastructure/db/models.py)和[迁移实现](../../src/openeternal/infrastructure/db/migrations.py)
- [数据库诊断实现](../../src/openeternal/infrastructure/db/diagnostics.py)和 [Web API 参考](../../web/server/README.md)
