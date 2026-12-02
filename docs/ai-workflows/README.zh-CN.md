# AI 工作流

[English](README.md) · 简体中文

> 这里汇总 OpenEternal 的常用操作。每份工作流列出适用场景、操作入口、验证方法和常见问题；根据任务选择 CLI、Web API 或 MCP，不需要把不同入口重复执行一遍。

## 工作流索引

| 工作流 | 内容 |
|---|---|
| [证据导入](evidence-ingestion.zh-CN.md) | 将本地文件、微信导出或文本导入证据库 |
| [声明抽取](claim-extraction.zh-CN.md) | 使用 LLM 和上下文窗口抽取结构化声明，并自动去重 |
| [记忆生命周期](memory-lifecycle.zh-CN.md) | 调整记忆层级，预览或执行 dream 整理 |
| [图谱操作](graph-operations.zh-CN.md) | 添加关系、查询邻居、解释冲突 |
| [数据库维护](database-maintenance.zh-CN.md) | 检查状态、运行诊断、备份和迁移 |

## 测试

在仓库根目录运行完整测试、治理检查或指定的工作流测试：

```bash
# Full test suite
uv run pytest -q

# Governance checks
uv run python scripts/run_governance_checks.py

# Specific workflow tests
uv run pytest tests/unit/test_claim_store.py -q
uv run pytest tests/unit/test_extraction_pipeline.py -q
```
