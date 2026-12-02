# Claim 全链路追踪

[English](../../sops/claim-traceability.md) · [SOP 索引](README.zh-CN.md)

排查 Claim（结构化断言）的质量、缺失或重复，或核验从抽取到召回的完整链路时，使用本流程。先确认目标库可访问、CLI 可运行；执行 HTTP 检查前还需启动本地 API 服务。

## 追踪步骤

选定要追踪的 Claim ID，从 Claim 详情里找出证据 ID，用目标人物姓名检查召回。将大写占位符换成实际值；API 示例中的值必要时先做 URL 编码。

| 步骤 | 核查内容 | 失败处理 |
|------|----------|----------|
| Claim 标识 | `uv run openeternal claim show CLAIM_ID`：核对 ID、实体键、类型、内容、置信度、状态和记忆层级。 | 中止 |
| 证据溯源 | `uv run openeternal evidence show EVIDENCE_ID`：逐条核对关联证据的来源、内容和 `captured_at`。 | 中止 |
| 抽取上下文 | `uv run openeternal db audit-log --limit 50`：查找对应的抽取和导入记录。 | 警告 |
| 图谱关系 | `uv run openeternal graph neighbors --claim-id CLAIM_ID --depth 2` 和 `uv run openeternal graph explain --claim-id CLAIM_ID`：检查关系类型、置信度和矛盾。 | 警告 |
| 记忆层级 | `uv run openeternal memory inspect --claim-id CLAIM_ID`：核对当前层级、是否满足升级或降级条件及判断依据。 | 警告 |
| 召回 | `GET /api/persons/PERSON_NAME/card?min_confidence=0.5`：检查人物卡片是否返回该 Claim，以及它的位置。 | 警告 |
| 层级变更记录 | `GET /api/memory/transitions?claim_id=CLAIM_ID`：检查变更原因、时间戳和 `triggered_by`。 | 警告 |

在追踪报告中记录从抽取到召回的结果，保留证据对应关系，并标明哪些步骤未能核验。

## 常见故障

| 现象 | 排查方法 |
|------|----------|
| 未召回 | 核对 `min_confidence`、`memory_level` 和 `state`；确有依据时再考虑升级层级。 |
| Claim 重复 | 检查 `entity_key` 和内容是否完全一致；可先用 `uv run openeternal memory dream --dry-run` 预览。 |
| 证据引用失效 | 在需要管理员权限的 `GET /api/db/doctor` 响应中，检查 `consistency.broken_refs_count` 和 `consistency.broken_refs_sample`，再判断应重新导入来源证据，还是移除无效 Claim。 |
| 召回得分低 | 核对 `access_count` 和 `last_accessed_at`；条件合适时，再考虑人工升级层级或记录一次访问。 |

其他召回、图谱与审计入口见[使用指南](../../USAGE.md)。
