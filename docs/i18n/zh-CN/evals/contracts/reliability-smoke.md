# 可靠性冒烟测试契约

简体中文 · [English canonical contract](../../../../../evals/contracts/reliability-smoke.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `openeternal db status` 解析至主数据库路径。
2. `openeternal db doctor` 清楚报告旧版数据库或身份相关表缺失的情况。
3. 对于 `read_only_real_db`，冒烟测试成功表示结构化审计载荷可读，并不表示真实数据库没有警告。
4. `identity import-aliases` 向 `person_alias` 写入记录。
5. `recall person` 能召回会话记忆，不依赖测试恰好在某个实际时间运行。
6. 在预置数据的临时库上，当前同进程 MCP 服务端的读工具与 CLI 指向同一数据库路径；不涉及 stdio 或 HTTP 传输层的断言。
7. `recall person` 返回语义稳定的 `answer_contract`，区分有依据、推测和拒答。
8. 当前同进程 MCP 的 `eternal_recall_person` 也返回规范的 `answer_contract` 区块，并以同样的方式提供按需启用、只读的 `memory_audit`，调用方无需从其他字段推断召回模式或转换状态。
9. `recall person --timeline` 返回确定且有证据支撑的时间线分组。
10. `recall person --suggest-categories` 返回稳定、只读的分类建议，只允许受支持的命名空间。
11. `recall person --show-memory-audit` 为基础召回提供按需启用、只读的 `memory_audit`，包含顶层的 `scope=visible_claims_only`，以及在声明层级以动作为键的审计数据；必须继续拒绝同时使用 `--graph --show-memory-audit`。
12. `recall person --graph` 在多邻居场景下返回确定的 `graph_overview` 和 `conflict_spotlight`，同时提供稳定的 `related_persons` 排序及这些字段：`related_claim_ids`、`graph_distance`、`is_direct`、`used_evidence_people_fallback`、`provenance_evidence_count`、`relation_count`、`summary`、`representative_path`。
13. 在预置数据的临时数据库上，`graph explain` 和 `graph paths` 返回确定的结构化解释载荷，并明确附带推测性契约元数据；`graph paths.steps[]` 项包含 `traversal_direction`。
