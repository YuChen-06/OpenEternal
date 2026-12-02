# 评测指标词汇表

简体中文 · [English](eval-metrics.md) · [文档索引](README.md)

本页介绍检索回归评测与矛盾探测使用的指标。

## 检索指标

### Precision@K（P@K，前 K 项精确率）

前 K 项结果中属于预期集合的声明所占比例。

```
P@K = |{top-K results} ∩ {expected}| / K
```

- **满分**：1.0，返回的每条声明都符合预期。
- **用途**：发现误返回的声明（假阳性）。
- **CI 门槛**：低于 1.0 即测试失败。

### Set-Jaccard@k（集合杰卡德相似度）

预测结果的前 K 项集合与预期集合之间的杰卡德相似度。

```
Jaccard@k = |predicted ∩ expected| / |predicted ∪ expected|
```

- **满分**：1.0，预测集合与预期集合完全相同。
- **用途**：同时发现误返回和漏返回。
- **CI 门槛**：低于 1.0 即测试失败。

### Recall@K（前 K 项召回率）

预期声明中出现在前 K 项结果中的比例。

```
Recall@K = |{top-K results} ∩ {expected}| / |expected|
```

- **满分**：1.0，所有预期声明均被返回。
- **用途**：发现遗漏的预期声明（假阴性）。
- **说明**：离线检索基准报告此指标，但不作为 CI 门槛。

### Mean Reciprocal Rank（MRR，平均倒数排名）

对每个查询取其首条相关结果的排名倒数，再求均值。

```
MRR = (1/|Q|) * Σ 1/rank_i
```

- **范围**：0.0–1.0。数值越大，相关结果总体排名越靠前。
- **用途**：评估排序质量，而不只是判断有无相关结果。
- **说明**：用于分析，不作为 CI 门槛。

## 矛盾指标

### 矛盾率

抽样的相似声明对中，被 LLM 判定互相矛盾的比例。

```
rate = contradictory_pairs / total_judged_pairs
```

- **用途**：持续观察声明的一致性。
- **审查参考**：0.0–0.15 只是粗略参考，不是经过验证的阈值或 CI 门槛。

### Wilson 95% 置信区间

考虑样本量，对矛盾率使用 Wilson 得分区间估计。

```
Wilson CI = (lower, upper) at z=1.96
```

- **用途**：给出不确定性范围。区间较宽可能是样本量较小所致。
- **解读**：上界超过 0.2 时可以复核声明质量，并不自动判定失败。

## 测试工具

### `tests/eval/test_retrieval_regression.py`

包括 20 个参数化检索用例。每个用例在新建的 SQLite 数据库中写入预置数据，通过 PersonCardService 执行召回，并验证 P@K 和 Jaccard@k 均为 1.0。

基准夹具：[benchmark.jsonl](../tests/fixtures/retrieval/benchmark.jsonl)
预置数据：[cases.py](../tests/fixtures/retrieval/cases.py)

### `scripts/contradiction_probe.py`

扫描有效声明，按词元重叠查找相似声明对，调用 LLM 判别，并输出含矛盾率和 Wilson 区间的 JSON 报告。请使用合成测试库，或确认其中的数据可交给已配置的判别服务。外部托管服务可能会收到声明文本。

```bash
uv run --locked python scripts/contradiction_probe.py --db /path/to/test.db
```
