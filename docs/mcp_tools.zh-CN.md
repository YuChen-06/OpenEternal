# OpenEternal MCP 工具

[English (canonical)](mcp_tools.md)

> 清洁 wheel 安装通过 STDIO 的 `tools/list` 返回以下 11 个工具。
> 输入字段以运行时 schema 为准。配置见 [MCP 配置指南](mcp_setup.md)，风险与测试见[工具契约矩阵](mcp/tool-contract-matrix.md)。

## 读操作

| 工具 | 用途 | 重要边界 |
|---|---|---|
| `eternal_recall_person` | 召回人物卡片 | 默认 `track_access=false` 是读操作；`true` 可能修改访问记录或记忆状态，未经明确批准时 host 应拒绝。 |
| `eternal_claim_list` | 列出或筛选 Claim | 只返回第一页；调用者应限制 `limit`。 |
| `eternal_evidence_search` | 搜索 Evidence | 可能返回本机私密内容；服务端当前不限制 `limit` 上限，host/integration 必须在调用前自行 clamp。 |
| `eternal_graph_neighbors` | 在指定深度内查找相邻 Claim | 结果量随搜索深度增加。 |
| `eternal_graph_explain` | 解释 Claim 关系 | 结果量随搜索深度增加。 |
| `eternal_graph_explain_conflicts` | 解释冲突分组 | 结果量随搜索深度增加。 |
| `eternal_graph_paths` | 在限定范围内查找 Claim 之间的路径 | `depth` 和 `max_paths` 均有限制。 |

MCP 审计可能向 `operation_log` 追加日志。“读”指工具不主动修改 Evidence、Claim 或关系等业务数据，并不表示数据库完全无写入。

## 写操作

| 工具 | 用途 | 审批 |
|---|---|---|
| `eternal_ingest_file` | 把本机文件导入为 Evidence | 每次调用都需批准；注意文件路径和私密内容。 |
| `eternal_tag_person` | 新增或移除 Evidence 与人物的关联元数据 | 每次调用都需批准；操作可逆，且语义上幂等。 |
| `eternal_claim_add` | 新增有 Evidence 支持的 Claim | 每次调用都需批准；操作不幂等。 |
| `eternal_graph_add_relation` | 新增或更新 Claim 关系 | 每次调用都需批准；可能更新置信度或证据来源。 |

MCP 不提供恢复、删除或永久清除工具。

## 通用响应格式

- 成功：包含 `success: true` 和工具特定字段的 JSON 对象。
- 失败：`{"success": false, "error": "...", "error_code": "..."}`。
- 输出 schema 目前有意留宽（`additionalProperties: true`）。调用者应依赖已记录的稳定字段，并能容纳新增字段。
- 现有协议没有可靠的读写或破坏性操作注解。Host 必须按上述分类应用[审批策略](mcp_setup.md#tool-approval-policy)；服务端不执行 host 的审批。

如需查看确切输入 schema，可通过 MCP host 检查安装后的服务端，或运行仓库中的冒烟测试：

```bash
openeternal mcp serve
python scripts/smoke_mcp_stdio.py
```

仓库脚本仅供源码开发。客户端应配置为调用安装后的 `openeternal mcp serve`，不要指向仓库里的源码文件。
