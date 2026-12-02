# Evals

English · [简体中文](README.md) · [Documentation index](../docs/README.md)

This directory contains OpenEternal's minimal eval harness. It fixes the expected behavior of critical paths and documentation governance, and records verdicts in a structured format. It is not a general-purpose evaluation platform.

## Directory map

- [Task definition](tasks/reliability-smoke.yaml) (`tasks/`)
- [Behavior and acceptance contracts](#contracts) (`contracts/`)
- [Eval reports](reports/) (`reports/`)
- [Eval metrics glossary](../docs/eval-metrics.md)

## Run the reliability smoke test

Start with the temporary-database mode:

```bash
uv run --locked python scripts/run_reliability_smoke.py --mode temp_db_mutation --no-output
```

The [governance runner](../scripts/run_governance_checks.py) uses this mode locally and in GitHub Actions. It does not read the real database or write a report file.

A full run includes the `read_only_real_db` audit of the configured database. Run it only when you intend to perform that audit:

```bash
uv run --locked python scripts/run_reliability_smoke.py
```

The script defaults to `evals/tasks/reliability-smoke.yaml` and writes the full report to `evals/reports/reliability-smoke-latest.json`. A passed read-only audit means the structured result was readable, not that the database is warning-free. For the underlying health status, see `db_exists`, `warnings`, and `ok` in the step payloads.

## Contracts

The runner reads the English originals in `contracts/`. The Simplified Chinese translations are for readers, not runtime inputs. The English original controls if the two differ.

| Contract | English original | Simplified Chinese |
| --- | --- | --- |
| Umbrella reliability smoke contract | [EN](contracts/reliability-smoke.md) | [中文](../docs/i18n/zh-CN/evals/contracts/reliability-smoke.md) |
| Documentation governance and database path consistency | [EN](contracts/doc-governance.md) | [中文](../docs/i18n/zh-CN/evals/contracts/doc-governance.md) |
| Critical CLI behavior | [EN](contracts/critical-path-behavior.md) | [中文](../docs/i18n/zh-CN/evals/contracts/critical-path-behavior.md) |
| Evidence, speculation, and refusal | [EN](contracts/evidence-speculation-refusal.md) | [中文](../docs/i18n/zh-CN/evals/contracts/evidence-speculation-refusal.md) |
| Person timeline | [EN](contracts/person-timeline-organization.md) | [中文](../docs/i18n/zh-CN/evals/contracts/person-timeline-organization.md) |
| Classification suggestions | [EN](contracts/classification-suggestion.md) | [中文](../docs/i18n/zh-CN/evals/contracts/classification-suggestion.md) |
| Identity and WeChat | [EN](contracts/identity-wechat.md) | [中文](../docs/i18n/zh-CN/evals/contracts/identity-wechat.md) |
| MCP server tool errors | [EN](contracts/mcp-server-tool-error.md) | [中文](../docs/i18n/zh-CN/evals/contracts/mcp-server-tool-error.md) |

## MCP coverage boundary

- The harness checks that same-process [MCP server](../src/openeternal/interfaces/mcp/server.py) read tools and the CLI resolve the same seeded temporary database. It also checks same-process tool error structure.
- It does not cover real stdio or HTTP transport lifecycles, nor MCP client timeout or retry behavior.
