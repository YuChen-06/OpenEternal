# MCP Tool Contract Matrix

[English](tool-contract-matrix.en.md)

> 审计日期：2026-07-13
> 当前事实：已安装 package 通过 `openeternal mcp serve` 提供 local STDIO；clean wheel 协议 smoke 已完成 initialize、11-tool list 和只读 call。

## 共同合同

- 成功输出：JSON object；当前 runtime output schema 宽松为 `additionalProperties: true`。
- 失败输出：`{"success": false, "error": "string", "error_code": "string"}`；尚未证明协议层 `isError=true`。
- 当前 tool annotations 为空；客户端无法从协议识别 read/write/destructive/idempotent。
- 工具通过 `ServiceContext` 访问业务数据。只读调用也可能由 `audited_mcp_tool` 写入 `operation_log`。
- `operation_log` 中的 MCP 条目只记录操作元数据（工具名、时间、耗时、状态和可选的受影响行数等）以及失败码。`params_json` 为空，失败时 `error_message` 只存 `error_code`，缺省为 `internal_error`。这些条目不保存参数值、工具错误消息或原始异常文本。
- STDIO 权限依赖 MCP host 的 workspace trust。当前不提供 remote auth。

## 矩阵

| Tool | 用途 / Service method | 分类 | 输入与 limit | 成功输出要点 | 幂等 / approval | 风险 | 当前测试 / 缺口 / 决策 |
|---|---|---|---|---|---|---|---|
| `eternal_ingest_file` | 导入文件 / `ingest_evidence` | write | `file_path`, `source_type=file`，只读取允许根目录内的 UTF-8 普通文件 | `success,evidence_id,source` | 按 source upsert，host 每次批准 | 导入内容和原始路径会保存在 Evidence 中 | direct + security tests + protocol inventory，当前公开 |
| `eternal_recall_person` | 人物 recall / `recall_person` | read；`track_access=true` 为 write | person/session/audit flags；多个数量参数未统一上限 | card、claims、evidence、answer contract、optional audit | 默认幂等；`track_access=true` 非幂等并可能 promotion | 私密数据、大结果、隐藏写 | direct tests；host 应默认拒绝 `track_access=true`，除非显式批准；server 不代做 host 审批 |
| `eternal_claim_list` | Claims 查询 / `list_claims` | read | filters；limit 1..1000；无 offset | counts、has_more、claims | 幂等；默认允许 | 首页面积可大；无法继续分页 | direct tests；补 pagination 合同或明确 first page；公开 |
| `eternal_evidence_search` | Evidence 搜索 / `search_evidence` | read | query/source；limit 当前无 MCP 上限；无 offset | total/count/has_more/evidence snippets | 幂等；默认允许 | 私密内容、超大请求 | direct tests；补 limit/offset 合同；公开 |
| `eternal_graph_neighbors` | 图邻居 / `graph_neighbors` | read | claim；depth 1..10；relation type 无 schema enum | relations/conflicts | 幂等；默认允许 | result 无总 cap | direct tests；补 enum/result cap；公开 |
| `eternal_graph_explain` | 图解释 / `graph_explain` | read | claim/depth/relation；max depth 未统一 | explanations | 幂等；默认允许 | result 无 cap | direct tests；补 bounds；公开 |
| `eternal_graph_explain_conflicts` | 冲突解释 / `graph_explain_conflicts` | read | claim/depth；max depth 未统一 | conflicts/groups | 幂等；默认允许 | result 无 cap | direct tests；补 bounds；公开 |
| `eternal_graph_paths` | 两 Claim 路径 / `graph_paths` | read | depth 1..10；max_paths 1..20 | paths | 幂等；默认允许 | 相对有界 | direct tests + protocol inventory；公开 |
| `eternal_tag_person` | Evidence-person tag / `tag_person` | reversible write | evidence/person/remove | changed/people | 语义幂等；每次批准 | 修改 metadata；无 preview | direct tests；标注 write+idempotent；可公开 |
| `eternal_claim_add` | 手动 Claim / `add_claim` | write | type/entity/content/evidence/confidence | flat claim fields | 非幂等；每次批准 | 重复 claim、隐私；Evidence-first safety gate | direct + security tests；缺 duplicate/approval contract；扩大暴露范围前应收紧边界，当前可用性见[工具清单](../mcp_tools.zh-CN.md) |
| `eternal_graph_add_relation` | Claim relation upsert / `add_relation` | write | source/target/type/confidence/evidence IDs string | id/created/updated/relation | 语义幂等；每次批准 | 覆盖 confidence、合并 evidence；输入格式脆弱 | direct tests；标注 write+idempotent；可公开 |

## 默认审批策略

MCP host 负责逐次审批 ingest、person tag、claim add、relation add，以及 `track_access=true` 的 recall 调用。STDIO server 不执行 host 审批。开启 `track_access` 时，server 使用可写的业务上下文，更新访问统计并可能触发记忆升级。完整策略见 [MCP 配置指南的 host 审批策略](../mcp_setup.md#tool-approval-policy)。

## 架构审计

主路径满足：

```text
MCP host -> FastMCP STDIO adapter -> ServiceContext -> domain/store -> SQLite
```

- Ingest adapter 在允许根目录内打开普通文件，仅以 UTF-8 读取一次。根目录通过 `OPENETERNAL_MCP_ALLOWED_ROOTS` 配置，默认为数据目录和当前工作目录。Adapter 构建一份 Evidence 交给 safety gate，允许后将同一对象交给 `ServiceContext.ingest_evidence` 保存，保留原有 `cli:<source_type>:<file_path>` source 格式。
- `ServiceContext.add_claim` 硬编码 MCP trust。后续应由调用边界显式传入。

## 测试现状

已有 direct function tests，覆盖 DB error envelope、部分 bounds、ingest 路径限制及文件校验、safety gate 检查与保存的 Evidence 一致性、MCP 日志字段以及 claim safety gate。Clean-wheel subprocess STDIO smoke 覆盖 initialize、`tools/list` 和 `eternal_claim_list` read call。

仍缺失：

- output/error schema snapshot 与 tool annotations。
- write approval 的协议级 contract 与自动化测试。
- 统一 bounds。

Approval policy 已写入 `docs/mcp_setup.md`；协议级 write-boundary 自动测试仍缺失。Codex/Claude live client smoke 为 opt-in/deferred；当前不把未执行的 remote CI 记为 PASS。
