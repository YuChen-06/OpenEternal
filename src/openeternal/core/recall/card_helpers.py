"""Pure helper functions extracted from PersonCardService.

All functions in this module are stateless — they have no side effects and
depend only on their explicit arguments.  They were extracted from
``person_card.py`` to reduce the size of ``PersonCardService`` and make the
helper logic independently testable.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from openeternal.core.memory.multi_level import PromotionDecisionBasis
from openeternal.utils.time import parse_iso_utc as parse_iso_utc  # re-export

if TYPE_CHECKING:
    from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM

# ---------------------------------------------------------------------------
# ISO / time helpers
# ---------------------------------------------------------------------------


def safe_min_iso(a: str, b: str) -> str:
    da, db = parse_iso_utc(a), parse_iso_utc(b)
    if da is not None and db is not None:
        return a if da <= db else b
    return min(a, b)


def safe_max_iso(a: str, b: str) -> str:
    da, db = parse_iso_utc(a), parse_iso_utc(b)
    if da is not None and db is not None:
        return a if da >= db else b
    return max(a, b)


# ---------------------------------------------------------------------------
# Claim state / entity helpers
# ---------------------------------------------------------------------------


def is_active_claim_state(state: object) -> bool:
    return str(state or "").strip() == "active"


def is_flagged_claim_state(state: object) -> bool:
    return str(state or "").strip() == "flagged"


def is_person_entity_key(entity_key: object) -> bool:
    normalized = str(entity_key or "").strip()
    return normalized.startswith(("person:", "person."))


# ---------------------------------------------------------------------------
# Attribute / JSON helpers
# ---------------------------------------------------------------------------


def get_attr(obj: Any, key: str) -> str | None:
    val = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return str(val) if val is not None else None


def parse_json_list(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
        return [str(v) for v in parsed] if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


# ---------------------------------------------------------------------------
# Claim sorting / filtering
# ---------------------------------------------------------------------------


def claim_sort_key(claim: dict[str, Any]) -> tuple[float, int, int, str, str, str]:
    level_priority = {"long_term": 3, "working": 2, "session": 1}
    return (
        float(claim.get("_rerank_score") or 0.0),
        level_priority.get(str(claim.get("memory_level") or ""), 0),
        int(claim.get("access_count") or 0),
        str(claim.get("last_accessed_at") or ""),
        str(claim.get("created_at") or ""),
        str(claim.get("id") or ""),
    )


def strip_rerank_fields(claim: dict[str, Any]) -> dict[str, Any]:
    payload = dict(claim)
    payload.pop("_rerank_score", None)
    payload.pop("_rerank_debug", None)
    return payload


def budget_select_by_level(
    sorted_claims: list[dict[str, Any]],
    budget: int = 50,
    level_ratios: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Select top claims respecting per-level budget ratios.

    ``sorted_claims`` must already be sorted by ``claim_sort_key`` (score
    descending).  When *level_ratios* is ``None`` the function degenerates
    to plain truncation (backward compatible).
    """
    if level_ratios is None or budget <= 0:
        return sorted_claims[:budget]

    # Normalise ratios so they sum to 1.0.
    total_ratio = sum(level_ratios.values())
    if total_ratio <= 0:
        return sorted_claims[:budget]
    normed = {k: v / total_ratio for k, v in level_ratios.items()}

    # Partition claims by level, preserving sort order within each group.
    groups: dict[str, list[dict[str, Any]]] = {}
    for claim in sorted_claims:
        level = str(claim.get("memory_level") or "")
        groups.setdefault(level, []).append(claim)

    # Compute per-level quota (at least 1 for levels present in data).
    quotas: dict[str, int] = {}
    for level in groups:
        ratio = normed.get(level, 0.0)
        quotas[level] = max(1, round(budget * ratio)) if ratio > 0 else 0

    # First pass: take min(quota, available) from each group.
    selected: list[dict[str, Any]] = []
    remaining_budget = budget
    for level, group in groups.items():
        take = min(quotas.get(level, 0), len(group), remaining_budget)
        selected.extend(group[:take])
        remaining_budget -= take

    # Second pass: redistribute leftover budget to groups with surplus,
    # weighted by their original ratio.
    if remaining_budget > 0:
        leftover_groups = [
            (level, groups[level], normed.get(level, 0.0))
            for level in groups
            if len(groups[level]) > quotas.get(level, 0)
        ]
        leftover_groups.sort(key=lambda x: -x[2])
        for level, group, _ratio in leftover_groups:
            if remaining_budget <= 0:
                break
            already = quotas.get(level, 0)
            available = len(group) - already
            take = min(available, remaining_budget)
            if take > 0:
                selected.extend(group[already : already + take])
                remaining_budget -= take

    return selected


# ---------------------------------------------------------------------------
# Payload builders
# ---------------------------------------------------------------------------


def evidence_payload(row: EvidenceORM) -> dict[str, Any]:
    metadata = row.metadata_dict()
    people = metadata.get("people") if isinstance(metadata.get("people"), list) else []
    return {
        "id": row.id,
        "type": row.type,
        "captured_at": row.captured_at,
        "source": row.source,
        "people": people,
        "is_deleted": bool(getattr(row, "is_deleted", False)),
    }


def claim_payload(row: ClaimORM) -> dict[str, Any]:
    return {
        "id": row.id,
        "claim_type": row.claim_type,
        "entity_key": row.entity_key,
        "content": row.content,
        "confidence": row.confidence,
        "state": row.state,
        "created_at": row.created_at,
        "evidence_ids": row.evidence_ids_list(),
        "metadata": row.metadata_dict(),
        "memory_level": getattr(row, "memory_level", "working") or "working",
        "access_count": int(getattr(row, "access_count", 0) or 0),
        "last_accessed_at": getattr(row, "last_accessed_at", None),
        "expires_at": getattr(row, "expires_at", None),
        "promoted_from": getattr(row, "promoted_from", None),
    }


def promotion_decision_basis_payload(basis: PromotionDecisionBasis) -> dict[str, Any]:
    return asdict(basis)


def memory_claim_payload(row: object) -> dict[str, object]:
    """Serialize a claim row for memory CLI / web router output.

    Uses getattr with defaults so it works with both ClaimORM and plain objects.
    """
    return {
        "id": getattr(row, "id", ""),
        "claim_type": getattr(row, "claim_type", ""),
        "entity_key": getattr(row, "entity_key", ""),
        "content": getattr(row, "content", ""),
        "confidence": getattr(row, "confidence", 0.0),
        "state": getattr(row, "state", ""),
        "memory_level": getattr(row, "memory_level", ""),
        "access_count": int(getattr(row, "access_count", 0) or 0),
        "last_accessed_at": getattr(row, "last_accessed_at", None),
        "expires_at": getattr(row, "expires_at", None),
        "promoted_from": getattr(row, "promoted_from", None),
        "created_at": getattr(row, "created_at", None),
    }


def decision_basis_payload(inspection: object) -> dict[str, object] | None:
    """Extract decision_basis from an inspection object, if present."""
    payload: dict[str, object] = getattr(inspection, "to_dict", lambda: {})()
    decision_basis = payload.get("decision_basis")
    return decision_basis if isinstance(decision_basis, dict) else None


def inspection_actions_payload(inspection: object) -> dict[str, object]:
    """Extract per-action payloads from an inspection object."""
    actions = getattr(inspection, "actions", {})
    if not isinstance(actions, dict):
        return {}
    return {
        action: getattr(action_inspection, "to_dict", lambda: {})()
        for action, action_inspection in actions.items()
    }


# ---------------------------------------------------------------------------
# Row relevance / filtering
# ---------------------------------------------------------------------------


def row_mentions_person(row: EvidenceORM, person_key: str) -> bool:
    metadata = row.metadata_dict()
    people = metadata.get("people")
    return isinstance(people, list) and person_key in people


def claim_is_relevant(
    row: ClaimORM,
    *,
    person_key: str,
    matched_evidence_ids: set[str],
    evidence_metadata_by_id: dict[str, dict[str, Any]] | None = None,
) -> bool:
    entity_key = str(getattr(row, "entity_key", "") or "").strip()
    if entity_key == person_key:
        return True
    if is_person_entity_key(entity_key):
        return False
    # Non-person claims (user.*, topic:*, project:*) require evidence overlap
    # AND at least one overlapping evidence must explicitly bind the target person.
    claim_evidence_ids = row.evidence_ids_list()
    has_evidence_overlap = any(eid in matched_evidence_ids for eid in claim_evidence_ids)
    if not has_evidence_overlap:
        return False
    if evidence_metadata_by_id is None:
        return True
    return any(
        _evidence_binds_person(evidence_metadata_by_id.get(eid), person_key)
        for eid in claim_evidence_ids
        if eid in matched_evidence_ids
    )


def _evidence_binds_person(metadata: dict[str, Any] | None, person_key: str) -> bool:
    if not isinstance(metadata, dict):
        return False
    people = metadata.get("people")
    return isinstance(people, list) and person_key in people


def has_deleted_support_only(
    *,
    claim_rows: list[ClaimORM],
    matched_evidence_rows: list[EvidenceORM],
) -> bool:
    evidence_state_by_id = {
        str(row.id): bool(getattr(row, "is_deleted", False)) for row in matched_evidence_rows
    }
    if not evidence_state_by_id:
        return False
    any_known = False
    for row in claim_rows:
        for evidence_id in row.evidence_ids_list():
            if evidence_id not in evidence_state_by_id:
                continue
            any_known = True
            if evidence_state_by_id[evidence_id] is False:
                return False
    return any_known


# ---------------------------------------------------------------------------
# Category helpers
# ---------------------------------------------------------------------------


def category_type_for_entity_key(entity_key: str) -> str | None:
    if entity_key.startswith("topic:"):
        return "topic"
    if entity_key.startswith("user.project."):
        return "project"
    if entity_key.startswith("user.preference."):
        return "preference"
    return None


def category_label_for_entity_key(entity_key: str, category_type: str) -> str:
    if category_type == "topic":
        raw_label = entity_key.removeprefix("topic:")
    elif category_type == "project":
        raw_label = entity_key.removeprefix("user.project.")
    else:
        raw_label = entity_key.removeprefix("user.preference.")
    normalized = raw_label.replace(".", " ").replace("_", " ").replace("-", " ").strip()
    return normalized or entity_key


def category_reason(category_type: str) -> str:
    return f"Supported by active {category_type} claims included in this person recall support."


# ---------------------------------------------------------------------------
# Timeline builder
# ---------------------------------------------------------------------------


def timeline_bucket_label(value: object, granularity: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if granularity == "month":
        return text[:7] if len(text) >= 7 else text
    return text[:10] if len(text) >= 10 else text


def build_category_suggestions(
    *,
    claims: list[dict[str, Any]],
    visible_evidence_ids: set[str],
    include_category_suggestions: bool,
) -> list[dict[str, Any]]:
    if not include_category_suggestions:
        return []

    suggestions_by_entity_key: dict[str, dict[str, Any]] = {}
    for claim in claims:
        entity_key = str(claim.get("entity_key") or "").strip()
        category_type = category_type_for_entity_key(entity_key)
        if category_type is None:
            continue

        support_evidence_ids = sorted(
            {
                str(evidence_id)
                for evidence_id in claim.get("evidence_ids", [])
                if str(evidence_id) in visible_evidence_ids
            }
        )
        if not support_evidence_ids:
            continue

        suggestion = suggestions_by_entity_key.setdefault(
            entity_key,
            {
                "entity_key": entity_key,
                "category_type": category_type,
                "label": category_label_for_entity_key(entity_key, category_type),
                "support_claim_ids": [],
                "support_evidence_ids": [],
                "reason": category_reason(category_type),
                "action_hint": (
                    "Review with claim show / claim list / evidence show before any "
                    "manual category decision; tag evidence remains for people correction only."
                ),
            },
        )
        support_claim_ids = suggestion["support_claim_ids"]
        claim_id = str(claim.get("id") or "").strip()
        if claim_id and claim_id not in support_claim_ids:
            support_claim_ids.append(claim_id)

        seen_evidence_ids = set(suggestion["support_evidence_ids"])
        for evidence_id in support_evidence_ids:
            if evidence_id in seen_evidence_ids:
                continue
            suggestion["support_evidence_ids"].append(evidence_id)
            seen_evidence_ids.add(evidence_id)

    suggestions: list[dict[str, Any]] = []
    for suggestion in suggestions_by_entity_key.values():
        suggestions.append(
            {
                **suggestion,
                "support_claim_count": len(suggestion["support_claim_ids"]),
                "support_evidence_count": len(suggestion["support_evidence_ids"]),
            }
        )

    suggestions.sort(
        key=lambda item: (
            -int(item["support_claim_count"]),
            -int(item["support_evidence_count"]),
            str(item["category_type"]),
            str(item["label"]),
            str(item["entity_key"]),
        )
    )
    return suggestions


def build_timeline(
    *,
    evidence_rows: list[EvidenceORM],
    claims: list[dict[str, Any]],
    session_memories: list[dict[str, Any]],
    include_timeline: bool,
    granularity: str,
    bucket_limit: int,
) -> list[dict[str, Any]]:
    if not include_timeline:
        return []
    if granularity not in {"day", "month"}:
        raise ValueError(f"unsupported timeline granularity: {granularity}")

    buckets: dict[str, dict[str, Any]] = {}
    evidence_bucket_by_id: dict[str, str] = {}

    for row in evidence_rows:
        bucket = timeline_bucket_label(getattr(row, "captured_at", None), granularity)
        if bucket is None:
            continue

        entry = buckets.setdefault(
            bucket,
            {
                "bucket": bucket,
                "granularity": granularity,
                "first_captured_at": getattr(row, "captured_at", None),
                "last_captured_at": getattr(row, "captured_at", None),
                "evidence_ids": [],
                "claim_ids": [],
                "claim_highlights": [],
                "session_memory_ids": [],
            },
        )
        captured_at = getattr(row, "captured_at", None)
        if captured_at:
            first_seen = str(entry["first_captured_at"] or "")
            last_seen = str(entry["last_captured_at"] or "")
            entry["first_captured_at"] = safe_min_iso(first_seen or captured_at, captured_at)
            entry["last_captured_at"] = safe_max_iso(last_seen or captured_at, captured_at)
        entry["evidence_ids"].append(str(getattr(row, "id", "")))
        evidence_bucket_by_id[str(getattr(row, "id", ""))] = bucket

    claim_ids_by_bucket: dict[str, set[str]] = {bucket: set() for bucket in buckets}
    claim_highlights_by_bucket: dict[str, list[str]] = {bucket: [] for bucket in buckets}
    for claim in claims:
        claim_id = str(claim.get("id") or "")
        claim_text = str(claim.get("content") or "").strip()
        claim_buckets = {
            evidence_bucket_by_id[evidence_id]
            for evidence_id in claim.get("evidence_ids", [])
            if evidence_id in evidence_bucket_by_id
        }
        for bucket in claim_buckets:
            claim_ids_by_bucket.setdefault(bucket, set()).add(claim_id)
            highlights = claim_highlights_by_bucket.setdefault(bucket, [])
            if claim_text and claim_text not in highlights:
                highlights.append(claim_text)

    for memory in session_memories:
        bucket = timeline_bucket_label(memory.get("created_at"), granularity)
        if bucket is None:
            continue
        entry = buckets.setdefault(
            bucket,
            {
                "bucket": bucket,
                "granularity": granularity,
                "first_captured_at": None,
                "last_captured_at": None,
                "evidence_ids": [],
                "claim_ids": [],
                "claim_highlights": [],
                "session_memory_ids": [],
            },
        )
        memory_id = str(memory.get("id") or "")
        if memory_id and memory_id not in entry["session_memory_ids"]:
            entry["session_memory_ids"].append(memory_id)

    timeline: list[dict[str, Any]] = []
    for bucket in sorted(buckets.keys(), reverse=True)[:bucket_limit]:
        entry = buckets[bucket]
        evidence_ids = sorted({evidence_id for evidence_id in entry["evidence_ids"] if evidence_id})
        session_memory_ids = sorted(
            {memory_id for memory_id in entry["session_memory_ids"] if memory_id}
        )
        claim_ids = sorted(claim_ids_by_bucket.get(bucket, set()))
        claim_highlights = claim_highlights_by_bucket.get(bucket, [])[:3]
        timeline.append(
            {
                "bucket": bucket,
                "granularity": granularity,
                "first_captured_at": entry["first_captured_at"],
                "last_captured_at": entry["last_captured_at"],
                "evidence_count": len(evidence_ids),
                "evidence_ids": evidence_ids,
                "claim_ids": claim_ids,
                "claim_highlights": claim_highlights,
                "session_memory_count": len(session_memory_ids),
                "session_memory_ids": session_memory_ids,
            }
        )
    return timeline
