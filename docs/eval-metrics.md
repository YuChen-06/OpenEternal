# Eval Metrics Glossary

Metrics used by the retrieval regression harness and contradiction probe.

## Retrieval Metrics

### Precision@K (P@K)

Fraction of the top-K returned claims that appear in the expected set.

```
P@K = |{top-K results} ∩ {expected}| / K
```

- **Perfect score**: 1.0 — every returned claim is expected.
- **Use case**: Catches false positives (claims that shouldn't be returned).
- **CI gate**: Any regression below 1.0 fails the test.

### Set-Jaccard@k

Jaccard similarity between the top-K predicted set and the expected set.

```
Jaccard@k = |predicted ∩ expected| / |predicted ∪ expected|
```

- **Perfect score**: 1.0 — predicted and expected sets are identical.
- **Use case**: Catches both false positives and false negatives simultaneously.
- **CI gate**: Any regression below 1.0 fails the test.

### Recall@K

Fraction of expected claims that appear in the top-K results.

```
Recall@K = |{top-K results} ∩ {expected}| / |expected|
```

- **Perfect score**: 1.0 — all expected claims are returned.
- **Use case**: Catches false negatives (expected claims that are missing).
- **Note**: Currently not gated in CI but tracked for completeness.

### Mean Reciprocal Rank (MRR)

Average of 1/rank for the first relevant result in each query.

```
MRR = (1/|Q|) * Σ 1/rank_i
```

- **Range**: 0.0 to 1.0. Higher = relevant results appear earlier.
- **Use case**: Measures ranking quality, not just presence/absence.
- **Note**: Used for analysis, not CI gating.

## Contradiction Metrics

### Contradiction Rate

Fraction of sampled similar claim pairs judged contradictory by LLM.

```
rate = contradictory_pairs / total_judged_pairs
```

- **Use case**: Monitors claim consistency health over time.
- **Expected range**: 0.0–0.15 for a well-maintained knowledge base.

### Wilson 95% Confidence Interval

Score interval for the contradiction rate, accounting for sample size.

```
Wilson CI = (lower, upper) at z=1.96
```

- **Use case**: Provides uncertainty bounds. Wide intervals indicate small sample sizes.
- **Interpretation**: If upper bound > 0.2, investigate claim quality.

## Test Harness

### `tests/eval/test_retrieval_regression.py`

Parametrized across 20 retrieval benchmark cases. Each case seeds a fresh
SQLite DB, runs PersonCardService recall, and verifies P@K = 1.0 and
Jaccard@k = 1.0.

Benchmark fixture: `tests/fixtures/retrieval/benchmark.jsonl`
Seed data: `tests/fixtures/retrieval/cases.py`

### `scripts/contradiction_probe.py`

Scans active claims, finds similar pairs by token overlap, invokes LLM
judge, outputs JSON report with contradiction rate and Wilson CI.

```bash
uv run python scripts/contradiction_probe.py --db .openeternal/db/openeternal.db
```
