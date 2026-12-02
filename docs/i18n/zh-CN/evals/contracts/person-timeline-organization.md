# 人物时间线组织契约

简体中文 · [English canonical contract](../../../../../evals/contracts/person-timeline-organization.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `recall person --timeline` 返回结构化时间线区块，而不是自行生成自由文本摘要。
2. 时间线的分组是确定的。有证据支撑的组包含可追溯的 `evidence_ids`；仅含会话记忆的组可包含 `session_memory_ids`。
3. 时间线可引用声明与会话记忆，但必须服从主要的 `answer_contract`。
4. `recall person --graph --timeline --format markdown` 提供可读的时间线区块，不将图中推断的关系表述为有依据的事实。
