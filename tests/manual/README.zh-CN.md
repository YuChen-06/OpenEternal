# 手动测试脚本

[English](README.md)

`tests/manual/` 存放由操作者主动运行的探针和真实集成测试脚本。它们不属于默认校验；仅将需要外部服务、真实凭据或人工解读的脚本放在这里。

仓库的自动化校验入口：

```bash
uv run pytest -q
uv run python scripts/run_governance_checks.py
```

## 现有脚本

- [`run_openrouter_embedder.py`](run_openrouter_embedder.py) 是一个底层 OpenRouter 嵌入探针，附带最小 mem0 写入冒烟测试。设置 `OPENETERNAL_RUN_MANUAL_TESTS=1` 后才允许真实调用。独立运行时以 JSON 报告 `ok`、`skipped` 和 `reason`；未启用、缺少密钥或缺少依赖时返回 `skipped=true`，不依赖 `pytest.skip()` 跳过。
- [`run_miniset.py`](run_miniset.py) 是通用 `MemoryExtractor` 的独立评测器，并非 mem0 专用探针，也不受 `OPENETERNAL_RUN_MANUAL_TESTS` 控制。为兼容 Windows，控制台状态标记不使用非 ASCII 符号。控制台摘要显示 `coverage`、`precision` 和 `avg_match`，JSON 报告中的汇总字段为 `avg_coverage_ratio`、`avg_precision_ratio` 和 `avg_expected_match_score`。这些是操作参考用的启发式指标，不是基于人工金标准的得分。默认将 `report_*.json` 与精简的 `receipt_*.json` 写入 `.openeternal/reports/miniset/`，不写回 `tests/fixtures/miniset/`。
