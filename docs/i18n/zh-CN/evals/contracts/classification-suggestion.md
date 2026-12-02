# 分类建议契约

简体中文 · [English canonical contract](../../../../../evals/contracts/classification-suggestion.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `recall person --suggest-categories` 返回结构化的 `category_suggestions` 区块。
2. 每条建议均为只读，有声明和证据支撑，并包含：
   - `entity_key`
   - `category_type`
   - `label`
   - `support_claim_ids`
   - `support_evidence_ids`
   - `support_claim_count`
   - `support_evidence_count`
   - `reason`
   - `action_hint`
3. 只允许出现受支持的实体键命名空间：
   - `topic:*`
   - `user.project.*`
   - `user.preference.*`
4. 建议接口不得自动应用分类、回写存储，或将分类器的自由文本输出作为事实层。
