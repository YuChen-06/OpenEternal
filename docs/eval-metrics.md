# Eval Metrics Glossary

English · [简体中文](eval-metrics.zh-CN.md) · [Documentation index](README.md)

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
- **Note**: Reported by the offline retrieval benchmark; not a CI gate.

### Mean Reciprocal Rank (MRR)

Average of 1/rank for the first relevant result in each query.

```
MRR = (1/|Q|) * Σ 1/rank_i
```

- **Range**: 0.0 to 1.0. Higher = relevant results appear earlier.
- **Use case**: Measures ranking quality, not just presence/absence.
- **Note**: An analysis metric, not a CI gate.

## Contradiction Metrics

### Contradiction Rate

Fraction of sampled similar claim pairs judged contradictory by LLM.

```
rate = contradictory_pairs / total_judged_pairs
```

- **Use case**: Monitors claim consistency health over time.
- **Review heuristic**: 0.0–0.15 is a rough reference range, not a validated threshold or a CI gate.

### Wilson 95% Confidence Interval

Score interval for the contradiction rate, accounting for sample size.

```
Wilson CI = (lower, upper) at z=1.96
```

- **Use case**: Provides uncertainty bounds. Wide intervals indicate small sample sizes.
- **Interpretation**: An upper bound above 0.2 is a cue to review claim quality, not an automatic failure.

## Test Harness

### `tests/eval/test_retrieval_regression.py`

Parametrized across 20 retrieval benchmark cases. Each case seeds a fresh
SQLite DB, runs PersonCardService recall, and verifies P@K = 1.0 and
Jaccard@k = 1.0.

Benchmark fixture: [benchmark.jsonl](../tests/fixtures/retrieval/benchmark.jsonl)
Seed data: [cases.py](../tests/fixtures/retrieval/cases.py)

### `scripts/contradiction_probe.py`

Scans active claims, finds similar pairs by token overlap, invokes LLM
judge, and outputs a JSON report with the contradiction rate and Wilson interval.
Use a synthetic test database or data approved for the configured judge. A
hosted provider can receive claim text.

```bash
uv run --locked python scripts/contradiction_probe.py --db /path/to/test.db
```
