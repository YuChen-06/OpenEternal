# 标准操作流程（SOP）

[English](../../sops/README.md)

每篇 SOP 由 YAML frontmatter（文件顶部的元数据）和 Markdown 操作说明组成。OpenEternal CLI 在源码检出目录中读取 [`docs/sops/`](../../sops/README.md) 中的英文原件，通过 wheel 安装后则读取随包副本。`scripts/check_sop_schema.py` 校验源码中的原件。中文页供人工阅读，放在独立目录，CLI 和校验脚本均不会扫描译文。

## 现有 SOP

| SOP | 用途 |
|-----|------|
| [数据库安全](db-safety.zh-CN.md) | 备份、检查数据库状态并安全应用迁移。 |
| [微信日常同步](wechat-daily-sync.zh-CN.md) | 预演并执行微信增量导入，然后检查数据库。 |
| [Claim 全链路追踪](claim-traceability.zh-CN.md) | 从原始证据和抽取记录追踪到图谱关系与召回。 |

## 元数据结构

每个 SOP 文件必须以 YAML frontmatter 开头。例如：

```yaml
---
sop_id: kebab-case-id         # 必须与文件名一致，不含 .md
version: 1                   # 整数
title: "Human Readable Title"
description: "Brief purpose"
applicable_when:             # 必填列表
  - "condition 1"
  - "condition 2"
preconditions:               # 必填列表
  - "check 1"
steps:                       # 必填列表
  - name: step-name
    command: "uv run openeternal ..."
    description: "what this step does"
    rollback: "optional rollback command"
    fail_action: abort       # 可选：abort 或 warn
inputs:                      # 可选
  - name: param
    description: "parameter description"
    default: "default value"
outputs:                     # 可选
  - name: artifact
    description: "artifact description"
failure_modes:               # 可选
  - condition: "what can go wrong"
    action: "what to do"
documentation_ref: "docs/USAGE.md"  # 可选
contract_ref: "evals/contracts/x.md" # 可选
---
```

### 必填字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `sop_id` | string | 唯一的短横线分隔标识，必须与文件名一致，不含 `.md`。 |
| `version` | int | 结构版本。 |
| `title` | string | 便于阅读的名称。 |
| `description` | string | 简述用途。 |
| `applicable_when` | list[string] | 适用条件。 |
| `preconditions` | list[string] | 执行前需满足的条件。 |
| `steps` | list[Step] | 按顺序执行的步骤。 |

### 步骤字段

| 字段 | 必填 | 类型 | 说明 |
|------|------|------|------|
| `name` | 是 | string | 步骤标识。 |
| `command` | 是 | string | 要执行的 CLI 命令。 |
| `description` | 是 | string | 此步骤的作用。 |
| `rollback` | 否 | string | 撤销该步骤的命令。 |
| `fail_action` | 否 | string | `abort`（默认，中止）或 `warn`（警告）。 |

### 可选字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `inputs` | list[Input] | 参数化输入，可带默认值。 |
| `outputs` | list[Output] | 预期产物。 |
| `failure_modes` | list[FailureMode] | 已知故障及应对方式。 |
| `documentation_ref` | string | 详细文档路径。 |
| `contract_ref` | string | 评测约定路径。 |
| `confidence` | float | SOP 可靠性评分（0.0–1.0）。 |
| `evidence_refs` | list[string] | 支持该 SOP 的证据 ID。 |
| `last_verified_at` | string | 上次成功执行的 ISO 日期。 |
