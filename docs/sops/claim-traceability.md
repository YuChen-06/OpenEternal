---
sop_id: claim-traceability
version: 1
title: "Claim Traceability"
description: "Trace a claim from creation through extraction, linking, memory levels, and recall. Use when debugging claim quality issues or verifying the full pipeline."
confidence: 0.9
evidence_refs: []
last_verified_at: "2026-06-06"
applicable_when:
  - "debugging claim quality issues"
  - "verifying the full pipeline from extraction to recall"
  - "investigating missing or duplicate claims"
preconditions:
  - "database is accessible"
  - "CLI is installed (uv run openeternal)"
steps:
  - name: claim-identity
    command: "uv run openeternal claim show {claim_id}"
    description: "Fetch claim detail. Check: id, entity_key, claim_type, content, confidence, state, memory_level."
    fail_action: abort
  - name: evidence-provenance
    command: "uv run openeternal evidence show {evidence_id}"
    description: "Get evidence_ids from claim detail, then verify each evidence source, content, and captured_at."
    fail_action: abort
  - name: extraction-context
    command: "uv run openeternal db audit-log --limit 50"
    description: "Cross-reference recent operations (extract, ingest) to understand how the claim was created."
    fail_action: warn
  - name: graph-relations
    command: "uv run openeternal graph neighbors --claim-id {claim_id} --depth 2 && uv run openeternal graph explain --claim-id {claim_id}"
    description: "Check relation types, confidence scores, contradictions in the knowledge graph."
    fail_action: warn
  - name: memory-level
    command: "uv run openeternal memory inspect --claim-id {claim_id}"
    description: "Verify current level, eligibility for promote/demote, decision basis."
    fail_action: warn
  - name: recall-quality
    command: "curl -s 'http://localhost:8000/api/persons/{person_name}/card?min_confidence=0.5' | python -m json.tool"
    description: "Check: does the claim appear in the person card? At what position?"
    fail_action: warn
  - name: transition-history
    command: "curl -s 'http://localhost:8000/api/memory/transitions?claim_id={claim_id}' | python -m json.tool"
    description: "Verify promotion/demotion reasons, timestamps, triggered_by."
    fail_action: warn
inputs:
  - name: claim_id
    description: "The claim ID to trace (e.g. claim-001)"
  - name: evidence_id
    description: "Evidence ID extracted from claim's evidence_ids field"
  - name: person_name
    description: "Person name for recall quality check (e.g. 'John')"
outputs:
  - name: trace-report
    description: "Complete trace from extraction to recall with all intermediate states."
failure_modes:
  - condition: "Claim missing from recall"
    action: "Check min_confidence filter, memory_level, state. May need to promote."
  - condition: "Duplicate claims"
    action: "Check entity_key + content exact match. Run openeternal memory dream --dry-run."
  - condition: "Broken evidence ref"
    action: "GET /api/db/doctor then consistency.broken_refs. Re-ingest evidence or remove broken claim."
  - condition: "Low recall score"
    action: "Check access_count, last_accessed_at. Manually promote or track access."
documentation_ref: "docs/USAGE.md"
contract_ref: ""

---

# Claim traceability

[简体中文](../i18n/sops/claim-traceability.zh-CN.md) · [SOP index](README.md)

Use this procedure to debug claim quality, investigate missing or duplicate claims, or verify the path from extraction to recall. Confirm that the target database is accessible and the CLI runs. Start the local API service before using the HTTP checks.

## Trace a claim

Choose a claim ID, identify the evidence IDs from the claim, and use the person name for the recall check. Replace uppercase placeholders with those values. In the API examples, use URL-encoded values where necessary.

| Step | What to check | On failure |
|------|---------------|------------|
| Claim identity | `uv run openeternal claim show CLAIM_ID`: inspect ID, entity key, type, content, confidence, state, and memory level. | Stop |
| Evidence provenance | `uv run openeternal evidence show EVIDENCE_ID`: inspect each linked record's source, content, and `captured_at`. | Stop |
| Extraction context | `uv run openeternal db audit-log --limit 50`: find relevant extraction and ingestion events. | Warn |
| Graph relations | `uv run openeternal graph neighbors --claim-id CLAIM_ID --depth 2` and `uv run openeternal graph explain --claim-id CLAIM_ID`: check relation types, confidence, and contradictions. | Warn |
| Memory level | `uv run openeternal memory inspect --claim-id CLAIM_ID`: check the level, promotion or demotion eligibility, and the basis of the decision. | Warn |
| Recall | `GET /api/persons/PERSON_NAME/card?min_confidence=0.5`: check whether and where the claim appears. | Warn |
| Transition history | `GET /api/memory/transitions?claim_id=CLAIM_ID`: check reasons, timestamps, and `triggered_by`. | Warn |

Record the findings from extraction to recall in a trace report. Preserve the evidence linkage and note any unavailable check.

## Common failures

| Symptom | What to check |
|---------|---------------|
| Missing from recall | Inspect `min_confidence`, `memory_level`, and `state`. Consider promotion if justified. |
| Duplicate claims | Check for an exact match on `entity_key` and content. Preview with `uv run openeternal memory dream --dry-run`. |
| Broken evidence reference | In the admin-only `GET /api/db/doctor` response, inspect `consistency.broken_refs_count` and `consistency.broken_refs_sample`. Decide whether to re-ingest the source evidence or remove the invalid claim. |
| Low recall score | Inspect `access_count` and `last_accessed_at`. Consider promotion or recording an access only if appropriate. |

See the [usage guide](../USAGE.en.md) for other recall, graph, and audit entry points.
