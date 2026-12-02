# Manual test runners

[简体中文](README.zh-CN.md)

`tests/manual/` contains opt-in probes and live integration runners invoked by an operator. These scripts are not part of the default validation gate. Use this directory for runners that require external services, real credentials, or human interpretation.

To run the repository-wide automated checks instead:

```bash
uv run pytest -q
uv run python scripts/run_governance_checks.py
```

## Current runners

- [`run_openrouter_embedder.py`](run_openrouter_embedder.py) is a low-level OpenRouter embedding probe with a minimal mem0 write smoke test. Set `OPENETERNAL_RUN_MANUAL_TESTS=1` to enable live calls. The standalone JSON result reports `ok`, `skipped`, and `reason`; when the probe is disabled or required keys or dependencies are missing, it returns `skipped=true` instead of relying on `pytest.skip()`.
- [`run_miniset.py`](run_miniset.py) is a standalone evaluator for the generic `MemoryExtractor`, not a mem0-specific probe. It is not gated by `OPENETERNAL_RUN_MANUAL_TESTS`. Its console status output avoids non-ASCII symbols for Windows compatibility. Console summaries show `coverage`, `precision`, and `avg_match`; the JSON report includes corresponding aggregate fields `avg_coverage_ratio`, `avg_precision_ratio`, and `avg_expected_match_score`. Treat these as heuristics, not gold-standard scores. By default it writes `report_*.json` and compact `receipt_*.json` to `.openeternal/reports/miniset/`, not to `tests/fixtures/miniset/`.
