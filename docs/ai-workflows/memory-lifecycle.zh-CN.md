# 记忆生命周期工作流

[English](memory-lifecycle.md) · 简体中文

> 管理声明的记忆层级，并预览或执行 dream 整理。

## 适用场景

- 已有 `memory_level` 为 `working` 的声明。
- 需要把重要声明提升到长期记忆。
- 需要用 dream 合并重复记录或衰减置信度。

## 记忆层级

| 层级 | 说明 | 访问场景 |
|---|---|---|
| `session` | 当前会话使用的临时内容 | 短期使用 |
| `working` | 活跃、经常访问的内容 | 活跃记忆 |
| `long_term` | 作为长期记忆保留的重要声明 | 长期回忆 |

## CLI 操作

```bash
# List claims by memory level
openeternal memory list --level working --json
openeternal memory list --level long_term --json

# Promote a claim to long-term
openeternal memory promote --claim-id "claim-id"

# Demote a claim from long-term to working
openeternal memory demote --claim-id "claim-id"

# Run dream operation (consolidate memories)
openeternal memory dream                # Preview changes (default)
openeternal memory dream --no-dry-run   # Apply changes

# Check memory stats
openeternal claim stats --json | jq '.by_memory_level'
```

## API 操作

调用启用鉴权的服务器时，提交已配置的 bearer token。提升层级和 dream 还需要管理员权限。

```bash
# List claims by memory level
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/claims?memory_level=working&limit=20"

# Promote a claim
curl -X POST http://localhost:8000/api/memory/promote \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"claim_id": "claim-uuid"}'

# Run dream operation
curl -X POST http://localhost:8000/api/memory/dream \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"dry_run": true}'
```

## MCP 操作

以下是 MCP 工具调用示例，不是 shell 命令。

```python
# List claims
eternal_claim_list(memory_level="working", limit=20)
```

提升、降低层级和 dream 不是 [MCP 工具](../mcp_tools.zh-CN.md)。使用 CLI 或 [Web API](../../web/server/README.md)执行这些操作。

## 验证

```bash
# Check memory level distribution
openeternal claim stats --json | jq '.by_memory_level'

# Verify promotion worked
openeternal memory list --level long_term --json | jq -r '.[].id' | grep -Fx "claim-id"

# Inspect recent memory audit entries for dream runs
openeternal db audit-log --group memory --limit 20 --json | jq 'select(.cmd == "memory dream")'
```

## 常见问题

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| 提升失败 | 声明不在预期的层级 | 检查当前 `memory_level` |
| Dream 报告没有改动 | 没有声明符合去重或置信度衰减条件 | 修改设置前核对预览计数和规则 |

## 相关文档

- [声明存储和记忆层级转换](../../src/openeternal/infrastructure/db/claim_store.py)
- [Dream 实现](../../src/openeternal/core/memory/dream.py)
- [Pipeline 首页](../../web/src/pages/PipelineHome.tsx)
