# 声明抽取工作流

[English](claim-extraction.md) · 简体中文

> 使用 LLM 从证据中抽取结构化声明，支持上下文窗口和自动去重。

## 适用场景

- 证据库已有待处理的记录。
- 已配置 DeepSeek、Ollama 或兼容 OpenAI API 的 LLM 服务。
- 从 CLI 发起抽取，或调用对应的 Web API。

## CLI 操作

```bash
# Run extraction with default settings
openeternal extract run

# Run with context window (batch related evidence)
openeternal extract run --context-window 4 --limit 50

# Inspect a specific claim type after extraction
openeternal claim list --type preference --limit 20 --json

# Check extraction results
openeternal claim list --json --limit 20
openeternal claim stats --json
```

## API 操作

使用已配置的认证标头。流式抽取需要管理员权限；启用鉴权的服务器需要同时提交 bearer token 和 `X-Admin-Token`。

```bash
# Start extraction (SSE streaming)
curl -N http://localhost:8000/api/extract/stream \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "X-Admin-Token: ${OPENETERNAL_ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"context_window": 4, "limit": 50}'

# Check claim stats
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" http://localhost:8000/api/claims/stats
```

## MCP 操作

下面是 MCP 工具调用示例，不是 shell 命令。

```python
# List claims
eternal_claim_list(limit=20)

# Add a claim manually after host approval
eternal_claim_add(
  content="User prefers dark mode",
  claim_type="preference",
  entity_key="user.preference.ui.theme",
  evidence_id="evidence-id-1"
)
```

## 去重行为

抽取过程中发现完全重复的声明时：

1. 调用 `merge_reinforce`。
2. 将新声明的 `evidence_ids` 合并到已有声明中。
3. 保留已有引用的顺序，只追加尚未存在的新 ID。
4. 不修改内容、置信度等其他字段。

## 声明列表返回示例

`/api/claims` 返回的声明条目包含 `evidence_ids` 字段：

```json
{
  "id": "claim-uuid",
  "content": "User prefers dark mode",
  "claim_type": "preference",
  "entity_key": "user.preference.ui.theme",
  "evidence_ids": ["evidence-id-1", "evidence-id-2"],
  "confidence": 0.85,
  "state": "active",
  "memory_level": "working",
  "created_at": "2026-06-05T10:00:00Z"
}
```

## 验证

```bash
# Check claim count by type
openeternal claim stats --json | jq '.by_claim_type'

# Check claim count by memory level
openeternal claim stats --json | jq '.by_memory_level'

# Verify evidence_ids are populated
openeternal claim list --json --limit 5 | jq '.evidence_ids'

# Find possible repeats for review (the list may truncate content)
openeternal claim list --json | jq -s 'group_by([.entity_key, .claim_type, .content]) | map(select(length > 1))'
```

## 常见问题

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| 未抽取出声明 | 未配置 LLM 服务 | 检查数据根目录下的 `config.toml`（默认根目录为 `~/.openeternal/`） |
| 抽取迟迟没有返回 | 上下文窗口过大 | 调小 `--context-window` |
| 疑似重复声明 | 精确匹配去重未把这些记录视作同一项 | 对照完整声明文本、类型和实体键 |
| 缺少证据引用 | 需先检查数据库中的记录 | 运行 `openeternal claim audit`，并参阅[声明可追溯性 SOP](../i18n/sops/claim-traceability.zh-CN.md) |

## 相关文档

- [API 和 schema 参考](../api-schema.md)第 1 和 1.3 节
- [声明存储](../../src/openeternal/infrastructure/db/claim_store.py)和[引用合并实现](../../src/openeternal/infrastructure/db/claim_crud.py)
