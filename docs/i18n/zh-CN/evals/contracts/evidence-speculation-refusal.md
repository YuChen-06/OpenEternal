# 证据／推测／拒答契约

简体中文 · [English canonical contract](../../../../../evals/contracts/evidence-speculation-refusal.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `recall person` 返回顶层 `answer_contract` 区块。
2. `answer_contract.mode` 仅可为 `grounded`（有依据）、`speculative`（推测）或 `refused`（拒答）。
3. `answer_contract.reason_codes` 应可由程序断言，不依赖自由文本。
4. `grounded` 响应包含可追溯的 `grounded_claim_ids` 与 `grounded_evidence_ids`。
5. `speculative` 响应显式包含 `speculative_claim_ids` 或 `speculative_notes`。
6. 当支撑缺失、只有已删除的支撑、只有非活动的支撑，或支撑受冲突约束时，响应应为 `refused`。
7. 当前同进程 MCP 的 `eternal_recall_person` 同样返回顶层 `answer_contract`，并采用相同的有依据、推测或拒答契约。
8. `recall person --graph` 将关系输出标记为推测性上下文，而不是有证据支撑的事实。
