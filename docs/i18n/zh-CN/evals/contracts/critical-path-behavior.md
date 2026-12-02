# 关键路径行为契约

简体中文 · [English canonical contract](../../../../../evals/contracts/critical-path-behavior.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `openeternal db status` 解析至主数据库路径。
2. `identity import-aliases` 向 `person_alias` 写入记录。
3. `recall person` 能召回会话记忆，不依赖测试恰好在某个实际时间运行。
4. `graph neighbors` 可读取预置的声明关系。
5. 在预置数据的临时数据库上，`graph explain` 和 `graph paths` 返回稳定的解释或路径载荷，且明确附带推测性契约元数据；`graph paths.steps[]` 项包含 `traversal_direction`。
6. `recall person --graph` 返回多邻居场景中排序稳定的 `related_persons`，以及由当前排序推导、结果确定的 `graph_overview` 和 `conflict_spotlight` 供调用方使用。其中通过 `related_claim_ids` 提供声明级的导航锚点，并给出最小的 `representative_path` 路径依据。
7. 在预置数据的临时库上，当前同进程 MCP 服务端的读工具和 CLI 指向同一数据库路径；不涉及 stdio 或 HTTP 传输层的断言。
8. `recall person` 的回答载荷始终以证据为先，并有可追溯的来源支撑。
