<a name="evals"></a>

# 评测

简体中文 · [English](README.en.md) · [文档索引](../docs/README.md)

这里存放 OpenEternal 的最小评测框架，固定关键路径、文档治理契约和评测结论的输出格式。它不是通用评测平台。

## 目录

- [任务定义](tasks/reliability-smoke.yaml)（`tasks/`）
- [行为与验收契约](#契约)（`contracts/`）
- [评测报告](reports/)（`reports/`）
- [评测指标词汇表](../docs/eval-metrics.zh-CN.md)

## 运行可靠性冒烟测试

先运行只使用临时数据库的模式：

```bash
uv run --locked python scripts/run_reliability_smoke.py --mode temp_db_mutation --no-output
```

本地和 GitHub Actions 均通过[治理检查](../scripts/run_governance_checks.py)运行上述模式；此模式不读取真实数据库，也不写出报告文件。

完整运行会包含 `read_only_real_db` 对配置数据库的只读审计。只在明确需要该审计时运行：

```bash
uv run --locked python scripts/run_reliability_smoke.py
```

脚本默认使用 `evals/tasks/reliability-smoke.yaml`，并将完整报告写入 `evals/reports/reliability-smoke-latest.json`。只读审计通过表示可读取结构化结果，不代表数据库健康无告警；实际健康状态应查看各步骤载荷中的 `db_exists`、`warnings`、`ok`。

## 契约

执行器读取 `contracts/` 中的英文原件。中文译文仅供阅读，不是执行输入；出现歧义时以英文原件为准。

| 契约 | 英文原件 | 简体中文 |
| --- | --- | --- |
| 可靠性冒烟总契约 | [EN](contracts/reliability-smoke.md) | [中文](../docs/i18n/zh-CN/evals/contracts/reliability-smoke.md) |
| 文档治理和数据库路径一致性 | [EN](contracts/doc-governance.md) | [中文](../docs/i18n/zh-CN/evals/contracts/doc-governance.md) |
| CLI 关键路径 | [EN](contracts/critical-path-behavior.md) | [中文](../docs/i18n/zh-CN/evals/contracts/critical-path-behavior.md) |
| 证据、推测与拒答 | [EN](contracts/evidence-speculation-refusal.md) | [中文](../docs/i18n/zh-CN/evals/contracts/evidence-speculation-refusal.md) |
| 人物时间线 | [EN](contracts/person-timeline-organization.md) | [中文](../docs/i18n/zh-CN/evals/contracts/person-timeline-organization.md) |
| 分类建议 | [EN](contracts/classification-suggestion.md) | [中文](../docs/i18n/zh-CN/evals/contracts/classification-suggestion.md) |
| 身份与微信 | [EN](contracts/identity-wechat.md) | [中文](../docs/i18n/zh-CN/evals/contracts/identity-wechat.md) |
| MCP 服务端工具错误 | [EN](contracts/mcp-server-tool-error.md) | [中文](../docs/i18n/zh-CN/evals/contracts/mcp-server-tool-error.md) |

## MCP 覆盖边界

- 仅在预置数据的临时数据库上验证同进程 [MCP 服务端](../src/openeternal/interfaces/mcp/server.py)读工具与 CLI 的数据库路径一致，并验证同进程的工具错误结构。
- 不验证真实 stdio 或 HTTP 传输生命周期，也不把 MCP 客户端的超时、重试行为视为已经覆盖的契约。
