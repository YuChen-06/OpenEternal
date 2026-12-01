# Manual Test Runners

`tests/manual/` is for current operator-invoked probes and live integration runners.

Rules:

- These files are not part of the default gate.
- Repo-wide automated validation remains:
  - `uv run pytest -q`
  - `uv run python scripts/run_governance_checks.py`
- Live/manual runners stay here only when they require external services, real credentials, or human interpretation.

Current runners:

- `run_openrouter_embedder.py`
  - Opt-in low-level exploratory probe for the OpenRouter embedding path plus a minimal mem0 write smoke.
  - Standalone JSON probe: disabled/manual-off, missing keys, or missing deps all report `skipped=true` instead of relying on `pytest.skip()` side effects.
- `run_miniset.py`
  - Standalone MiniSet evaluator for manual/operator use.
  - 这是 generic `MemoryExtractor` evaluator，不是 mem0-specific probe。
  - Console output is kept Windows-safe; no non-ASCII status markers are required to run it.
  - Current output/report now includes a built-in heuristic correctness summary (`coverage/precision/avg_match`); treat it as an operator-facing heuristic, not a gold-grade scorer.
  - Default runtime outputs now go to `.openeternal/reports/miniset/` as `report_*.json` plus compact `receipt_*.json`, instead of writing back into `tests/fixtures/miniset/`.

Environment:

- `OPENETERNAL_RUN_MANUAL_TESTS=1`
  - Required for `run_openrouter_embedder.py` to execute live calls.
  - Today this applies to `run_openrouter_embedder.py`.
  - `run_openrouter_embedder.py` now returns JSON with `ok/skipped/reason`.
  - `run_miniset.py` is a standalone CLI evaluator, not an env-gated module.
