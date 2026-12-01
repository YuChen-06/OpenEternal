# SOPs (Standard Operating Procedures)

结构化操作流程文档。每个 SOP 使用 YAML frontmatter + Markdown body 格式，可被 `scripts/check_sop_schema.py` 自动校验。

## Schema

SOP 文件必须包含 YAML frontmatter，格式如下：

```yaml
---
sop_id: kebab-case-id        # 必须与文件名一致（不含 .md）
version: 1                    # 整数
title: "Human Readable Title" # 字符串
description: "Brief purpose"  # 字符串
applicable_when:              # 必须，列表
  - "condition 1"
  - "condition 2"
preconditions:                # 必须，列表
  - "check 1"
steps:                        # 必须，列表
  - name: step-name
    command: "uv run openeternal ..."
    description: "what this step does"
    rollback: "optional rollback command"
    fail_action: abort        # abort 或 warn，可选
inputs:                       # 可选
  - name: param
    description: "parameter description"
    default: "default value"
outputs:                      # 可选
  - name: artifact
    description: "artifact description"
failure_modes:                # 可选
  - condition: "what can go wrong"
    action: "what to do"
documentation_ref: "docs/USAGE.md"  # 可选
contract_ref: "evals/contracts/x.md" # 可选
---
```

### Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `sop_id` | string | Unique kebab-case identifier, must match filename |
| `version` | int | Schema version |
| `title` | string | Human-readable title |
| `description` | string | Brief description of purpose |
| `applicable_when` | list[string] | Conditions when this SOP applies |
| `preconditions` | list[string] | Checks before execution |
| `steps` | list[Step] | Ordered execution steps |

### Step Fields

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `name` | Yes | string | Step identifier |
| `command` | Yes | string | CLI command to execute |
| `description` | Yes | string | What this step does |
| `rollback` | No | string | Command to undo this step |
| `fail_action` | No | string | `abort` (default) or `warn` |

### Optional Fields

| Field | Type | Description |
|-------|------|-------------|
| `inputs` | list[Input] | Parameterized inputs with defaults |
| `outputs` | list[Output] | Expected artifacts |
| `failure_modes` | list[FailureMode] | Known failure patterns |
| `documentation_ref` | string | Link to detailed docs |
| `contract_ref` | string | Link to eval contract |
| `confidence` | float | SOP reliability score (0.0-1.0) |
| `evidence_refs` | list[string] | Evidence IDs supporting this SOP |
| `last_verified_at` | string | ISO date of last successful execution |

## Current SOPs

| SOP | 用途 |
|-----|------|
| `db-safety.md` | 数据库操作安全 |
| `wechat-daily-sync.md` | WeChat 日增量同步 |
| `claim-traceability.md` | Claim 全链路追踪 |
