# Evals

这里存放 OpenEternal 的最小 harness 资产。

- `tasks/`: 任务定义
- `contracts/`: 期望行为与验收契约（可拆成多个 contract）
- `reports/`: 结构化评测结果

当前目标不是做大而全评测平台，而是先固定关键路径、文档治理契约与 verdict 输出。

最小可运行 smoke harness：

- 本地：`uv run python scripts/run_reliability_smoke.py`
- 默认读取 `evals/tasks/reliability-smoke.yaml`
- 默认输出到 `evals/reports/reliability-smoke-latest.json`
- governance local gate 当前只使用：`uv run python scripts/run_reliability_smoke.py --mode temp_db_mutation --no-output`
- CI 当前使用：`python scripts/run_reliability_smoke.py --output evals/reports/reliability-smoke-ci.json`
- full smoke 的 `read_only_real_db` 分支是 read-only audit visibility，不是 clean-health gate；报告里的底层健康度继续看 step payload 中的 `db_exists` / `warnings` / `ok`

当前 contract 体系：

- `reliability-smoke.md`: umbrella smoke contract
- `doc-governance.md`: 公开文档入口与数据库路径一致性；本地 plan 索引（存在时）
- `critical-path-behavior.md`: CLI 核心行为闭环
- `evidence-speculation-refusal.md`: recall 三态答案合同
- `person-timeline-organization.md`: person timeline organization 合同
- `classification-suggestion.md`: person-centric、只读分类建议合同
- `identity-wechat.md`: identity / wechat 主线约束
- `mcp-server-tool-error.md`: 当前 same-process MCP server 工具错误语义合同

当前 `mcp` 覆盖边界：

- 只验证 same-process 的 `src/openeternal/interfaces/mcp/server.py` 读工具与 CLI 在 seeded temp DB 上的路径一致性
- 不验证真实 stdio / HTTP transport 生命周期
- 不把 MCP client timeout / retry 语义当成当前已完成 contract
