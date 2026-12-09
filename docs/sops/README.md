<a name="sops-standard-operating-procedures"></a>

# Standard operating procedures (SOPs)

[简体中文](../i18n/sops/README.zh-CN.md)

These procedures combine YAML frontmatter with a Markdown runbook. The OpenEternal CLI reads the canonical English files from this directory in a source checkout or from the bundled copies in an installed wheel. `scripts/check_sop_schema.py` validates the source files. The separate translations are for readers and stay outside both discovery paths.

## Current SOPs

| SOP | Purpose |
|-----|---------|
| [Database safety](db-safety.md) | Back up the database, check its status, and apply migrations safely. |
| [WeChat daily sync](wechat-daily-sync.md) | Preview and apply an incremental WeChat import, then verify the database. |
| [Claim traceability](claim-traceability.md) | Trace a claim from its evidence and extraction through graph relations and recall. |

## Schema

Each SOP file must start with YAML frontmatter. For example:

```yaml
---
sop_id: kebab-case-id         # Must match the filename without .md
version: 1                   # Integer
title: "Human Readable Title"
description: "Brief purpose"
applicable_when:             # Required list
  - "condition 1"
  - "condition 2"
preconditions:               # Required list
  - "check 1"
steps:                       # Required list
  - name: step-name
    command: "uv run openeternal ..."
    description: "what this step does"
    rollback: "optional rollback command"
    fail_action: abort       # Optional: abort or warn
inputs:                      # Optional
  - name: param
    description: "parameter description"
    default: "default value"
outputs:                     # Optional
  - name: artifact
    description: "artifact description"
failure_modes:               # Optional
  - condition: "what can go wrong"
    action: "what to do"
documentation_ref: "docs/USAGE.md"  # Optional
contract_ref: "evals/contracts/x.md" # Optional
---
```

### Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `sop_id` | string | Unique kebab-case identifier; must match the filename without `.md`. |
| `version` | int | Schema version. |
| `title` | string | Human-readable title. |
| `description` | string | Brief purpose. |
| `applicable_when` | list[string] | Conditions when the SOP applies. |
| `preconditions` | list[string] | Checks before execution. |
| `steps` | list[Step] | Ordered execution steps. |

### Step Fields

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `name` | Yes | string | Step identifier. |
| `command` | Yes | string | CLI command to execute. |
| `description` | Yes | string | What this step does. |
| `rollback` | No | string | Command to undo this step. |
| `fail_action` | No | string | `abort` (default) or `warn`. |

### Optional Fields

| Field | Type | Description |
|-------|------|-------------|
| `inputs` | list[Input] | Parameterized inputs with defaults. |
| `outputs` | list[Output] | Expected artifacts. |
| `failure_modes` | list[FailureMode] | Known failure patterns. |
| `documentation_ref` | string | Path to detailed documentation. |
| `contract_ref` | string | Path to the evaluation contract. |
| `confidence` | float | SOP reliability score (0.0–1.0). |
| `evidence_refs` | list[string] | Evidence IDs supporting this SOP. |
| `last_verified_at` | string | ISO date of last successful execution. |
