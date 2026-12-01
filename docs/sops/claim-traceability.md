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
