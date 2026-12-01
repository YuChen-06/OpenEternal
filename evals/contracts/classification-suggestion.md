# Classification Suggestion Contract

The evaluator must verify:

1. `recall person --suggest-categories` returns a structured `category_suggestions` block.
2. Each suggestion is read-only, claim/evidence-backed, and includes:
   - `entity_key`
   - `category_type`
   - `label`
   - `support_claim_ids`
   - `support_evidence_ids`
   - `support_claim_count`
   - `support_evidence_count`
   - `reason`
   - `action_hint`
3. Only supported entity-key namespaces may appear:
   - `topic:*`
   - `user.project.*`
   - `user.preference.*`
4. The suggestion surface must not auto-apply categories, write back to storage, or use freeform classifier output as a fact layer.
