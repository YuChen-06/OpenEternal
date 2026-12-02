# 图谱操作工作流

[English](graph-operations.md) · 简体中文

> 管理知识图谱中的声明关系、查询邻居并解释冲突。

## 适用场景

- 已有可查询的声明。
- 需要为相关声明建立关系。
- 需要调查互相矛盾的声明。

## CLI 操作

```bash
# Add a relation between claims
openeternal graph link \
  --source "claim-id-1" \
  --target "claim-id-2" \
  --relation IMPLIES

# Query neighbors of a claim
openeternal graph neighbors --claim-id "claim-id-1" --depth 2

# Explain a claim (show evidence chain)
openeternal graph explain --claim-id "claim-id-1"

# Show conflicts
openeternal graph conflicts --claim-id "claim-id-1"

# Find paths between claims
openeternal graph paths --source "claim-id-1" --target "claim-id-2"
```

## API 操作

调用启用鉴权的服务器时，提交已配置的 bearer token。

```bash
# Add relation
curl -X POST http://localhost:8000/api/graph/relations \
  -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "source_claim_id": "claim-uuid-1",
    "target_claim_id": "claim-uuid-2",
    "relation_type": "IMPLIES"
  }'

# Query neighbors
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/neighbors?claim_id=claim-id-1&depth=2"

# Explain claim
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/explain?claim_id=claim-id-1"

# Show conflicts
curl -H "Authorization: Bearer ${OPENETERNAL_API_KEY}" "http://localhost:8000/api/graph/conflicts?claim_id=claim-id-1"
```

## MCP 操作

以下是 MCP 工具调用示例，不是 shell 命令。创建关系前先取得宿主审批。

```python
# Add relation
eternal_graph_add_relation(
  source_claim_id="claim-uuid-1",
  target_claim_id="claim-uuid-2",
  relation_type="IMPLIES"
)

# Query neighbors
eternal_graph_neighbors(claim_id="claim-uuid", depth=2)

# Explain claim
eternal_graph_explain(claim_id="claim-uuid")

# Show conflicts
eternal_graph_explain_conflicts(claim_id="claim-uuid")
```

## 关系类型

| 类型 | 说明 |
|---|---|
| `IMPLIES` | 声明 A 蕴含声明 B |
| `CONTRADICTS` | 声明 A 与声明 B 矛盾 |
| `RELATED_TO` | 声明 A 和声明 B 相关 |

## 验证

```bash
# Check relation count
openeternal graph stats --json | jq '.total_relations'

# Verify relation exists
openeternal graph neighbors --claim-id "claim-id-1" --json | jq '.relations'

# Check conflict detection
openeternal graph conflicts --claim-id "claim-id-1"
```

## 常见问题

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| 未创建关系 | 声明 ID 无效 | 确认两个声明 ID 都存在 |
| 未找到邻居 | 声明没有关系 | 如有证据支持，先添加关系 |
| 未返回冲突 | 指定深度内没有找到已存储的 `CONTRADICTS` 关系 | 核对关系类型和查询深度 |

## 相关文档

- [图谱 API 路由](../../web/server/README.md#graph)
- [图谱存储和冲突遍历](../../src/openeternal/infrastructure/db/graph_store.py)
