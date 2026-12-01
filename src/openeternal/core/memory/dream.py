"""Dream mode — batch dedup + confidence decay.

Inspired by how the human brain consolidates memories during sleep:
- Deduplication: merge fuzzy-duplicate claims, accumulating evidence
- Decay: reduce confidence of stale claims over time (exponential decay)

Uses existing ClaimStore helpers for similarity and merging.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from openeternal.core.memory.model import ClaimState
from openeternal.infrastructure.db.claim_store import (
    ClaimStore,
    _content_tokens,
    _jaccard_similarity,
    _normalize_claim_content,
)
from openeternal.infrastructure.db.models import ClaimORM

MAX_CLUSTER_SIZE = 50  # Prevent O(n^2) blowup


@dataclass(frozen=True)
class DreamResult:
    """Summary of a dream run."""

    dedup_merged: int  # number of clusters merged
    dedup_superseded: int  # claims marked superseded
    decay_applied: int  # claims whose confidence was reduced
    decay_outdated: int  # claims marked outdated
    dry_run: bool
    evidence_accumulated: int  # total evidence_ids accumulated via merging


def run_dream(
    session: Session,
    *,
    halflife_days: float = 180.0,
    outdated_threshold: float = 0.3,
    dry_run: bool = True,
    now_iso: str | None = None,
) -> DreamResult:
    """Run dream mode: batch dedup + confidence decay.

    Args:
        session: SQLAlchemy session
        halflife_days: half-life for exponential decay (days)
        outdated_threshold: confidence below this → mark outdated
        dry_run: if True, don't commit changes
        now_iso: current time override (for testing)

    Returns:
        DreamResult with counts of changes
    """
    from openeternal.utils.time import parse_iso_utc

    now = parse_iso_utc(now_iso) if now_iso else datetime.now(timezone.utc)
    assert now is not None, "now_iso could not be parsed"

    dedup_merged, dedup_superseded, evidence_accumulated = _batch_dedup(session, dry_run=dry_run)
    decay_applied, decay_outdated = _apply_decay(
        session,
        halflife_days=halflife_days,
        outdated_threshold=outdated_threshold,
        dry_run=dry_run,
        now=now,
    )

    return DreamResult(
        dedup_merged=dedup_merged,
        dedup_superseded=dedup_superseded,
        decay_applied=decay_applied,
        decay_outdated=decay_outdated,
        dry_run=dry_run,
        evidence_accumulated=evidence_accumulated,
    )


def _batch_dedup(
    session: Session,
    *,
    dry_run: bool,
) -> tuple[int, int, int]:
    """Batch deduplicate claims by (entity_key, claim_type).

    Reuses ClaimStore.merge_duplicate_claims() for each cluster.

    Returns:
        (clusters_merged, claims_superseded, evidence_accumulated)
    """
    store = ClaimStore(session)

    # Use SQL GROUP BY to find clusters with 2+ members first,
    # then only load claims for those clusters.
    clusters_query = session.execute(
        select(ClaimORM.entity_key, ClaimORM.claim_type, func.count().label("cnt"))
        .where(ClaimORM.state == ClaimState.ACTIVE.value)
        .group_by(ClaimORM.entity_key, ClaimORM.claim_type)
        .having(func.count() > 1)
    ).all()

    # Group by (entity_key, claim_type) - only for clusters with 2+ members
    groups: dict[tuple[str, str], list[ClaimORM]] = defaultdict(list)
    for entity_key, claim_type, _count in clusters_query:
        claims = list(
            session.execute(
                select(ClaimORM).where(
                    ClaimORM.state == ClaimState.ACTIVE.value,
                    ClaimORM.entity_key == entity_key,
                    ClaimORM.claim_type == claim_type,
                )
            )
            .scalars()
            .all()
        )
        groups[(str(entity_key), str(claim_type))] = claims

    clusters_merged = 0
    claims_superseded = 0
    evidence_accumulated = 0

    for claims in groups.values():
        if len(claims) < 2:
            continue

        # Find fuzzy-duplicate clusters using Jaccard similarity
        # with enhanced content similarity refinement
        clusters = _find_clusters(claims, threshold=0.8)

        for cluster in clusters:
            if len(cluster) < 2:
                continue
            # Count evidence before merge to track accumulation
            before_count = sum(len(c.evidence_ids_list()) for c in cluster)
            result = store.merge_duplicate_claims(cluster, dry_run=dry_run)
            if result["primary_id"] is not None:
                clusters_merged += 1
                claims_superseded += len(result["merged_ids"])
                # evidence_accumulated = evidence gained by the primary
                evidence_accumulated += max(0, result["evidence_count"] - before_count)

    return clusters_merged, claims_superseded, evidence_accumulated


def _find_clusters(
    claims: list[ClaimORM],
    threshold: float = 0.8,
) -> list[list[ClaimORM]]:
    """Find clusters of similar claims using greedy Jaccard clustering
    with a semantic refinement pass.

    Stage 1 (fast): Jaccard similarity on word tokens (threshold=0.8).
    Stage 2 (refinement): For claims that passed Jaccard, also verify
    semantic similarity via entity_key overlap and content word overlap.
    Stage 3 (enhanced): If same entity_key AND normalized content words
    overlap > 70%, merge even when Jaccard is below threshold.

    Returns groups of 2+ semantically similar claims.
    """
    if len(claims) > MAX_CLUSTER_SIZE:
        logger.warning(
            "Group has %d claims, skipping (exceeds MAX_CLUSTER_SIZE)",
            len(claims),
        )
        return []

    clusters: list[list[ClaimORM]] = []
    assigned: set[str] = set()

    for i, claim_a in enumerate(claims):
        if str(claim_a.id) in assigned:
            continue
        cluster: list[ClaimORM] = [claim_a]
        tokens_a = _content_tokens(str(claim_a.content or ""))
        entity_key_a = str(claim_a.entity_key or "")
        entity_words_a = set(entity_key_a.split("."))
        # Pre-compute claim_a values used in inner loop (avoids O(n^2) recomputation)
        content_words_a = _normalize_claim_content(str(claim_a.content or "")).split()
        set_a = set(content_words_a)

        for claim_b in claims[i + 1 :]:
            if str(claim_b.id) in assigned:
                continue
            tokens_b = _content_tokens(str(claim_b.content or ""))
            entity_key_b = str(claim_b.entity_key or "")

            # Stage 3: Enhanced content similarity
            # Same entity_key + normalized content overlap > 70% -> merge
            if entity_key_a and entity_key_a == entity_key_b:
                content_words_b = _normalize_claim_content(str(claim_b.content or "")).split()
                if content_words_a and content_words_b:
                    set_b = set(content_words_b)
                    content_overlap = len(set_a & set_b) / max(len(set_a | set_b), 1)
                    if content_overlap > 0.7:
                        cluster.append(claim_b)
                        assigned.add(str(claim_b.id))
                        continue

            if not tokens_a or not tokens_b:
                continue

            # Stage 1: Jaccard similarity (fast filter)
            if _jaccard_similarity(tokens_a, tokens_b) < threshold:
                continue

            # Stage 2: Semantic refinement
            entity_words_b = set(entity_key_b.split("."))

            # Entity key word overlap
            if entity_words_a and entity_words_b:
                entity_overlap = len(entity_words_a & entity_words_b) / max(
                    len(entity_words_a | entity_words_b), 1
                )
            else:
                entity_overlap = 1.0  # no entity words to compare

            # Content word overlap
            content_words_b = _normalize_claim_content(str(claim_b.content or "")).split()
            if content_words_a and content_words_b:
                set_b = set(content_words_b)
                content_overlap = len(set_a & set_b) / max(len(set_a | set_b), 1)
            else:
                content_overlap = 0.0

            # Require both entity and content overlap above thresholds
            if entity_overlap >= 0.7 and content_overlap >= 0.8:
                cluster.append(claim_b)
                assigned.add(str(claim_b.id))

        if len(cluster) >= 2:
            assigned.add(str(claim_a.id))
            clusters.append(cluster)

    return clusters


def _apply_decay(
    session: Session,
    *,
    halflife_days: float,
    outdated_threshold: float,
    dry_run: bool,
    now: datetime,
) -> tuple[int, int]:
    """Apply exponential confidence decay to active claims.

    Formula: c(t) = c0 * exp(-lambda * t)
    where lambda = ln(2) / effective_halflife
    effective_halflife = halflife_days * (1 + 0.1 * min(evidence_count, 5))

    Claims with more evidence decay slower (longer effective half-life).

    Skips:
    - session-level claims (ephemeral)
    - claims created less than 1 day ago

    Returns:
        (claims_decayed, claims_outdated)
    """
    # Get all active, non-session claims
    stmt = select(ClaimORM).where(
        ClaimORM.state == ClaimState.ACTIVE.value,
        ClaimORM.memory_level != "session",
    )
    claims = list(session.execute(stmt).scalars().all())

    decayed = 0
    outdated = 0

    batch_size = 100
    for i, claim in enumerate(claims):
        # Determine reference time: last_dream_at or created_at
        ref_str = str(claim.last_dream_at or claim.created_at or "")
        if not ref_str:
            continue

        from openeternal.utils.time import parse_iso_utc

        ref_dt = parse_iso_utc(ref_str)
        if ref_dt is None:
            continue

        t_days = (now - ref_dt).total_seconds() / 86400.0

        # Skip claims less than 1 day old
        if t_days < 1.0:
            continue

        # Evidence-weighted half-life: more evidence -> slower decay
        evidence_count = len(claim.evidence_ids_list())
        effective_halflife = halflife_days * (1 + 0.1 * min(evidence_count, 5))
        lam = math.log(2) / effective_halflife

        old_confidence = float(claim.confidence or 0)
        new_confidence = old_confidence * math.exp(-lam * t_days)

        # Clamp to avoid floating-point drift
        new_confidence = max(0.0, min(1.0, new_confidence))

        if abs(new_confidence - old_confidence) < 1e-9:
            continue

        decayed += 1

        if not dry_run:
            claim.confidence = round(new_confidence, 6)
            from openeternal.utils.time import _to_utc_iso

            claim.last_dream_at = _to_utc_iso(now)

            if new_confidence < outdated_threshold:
                claim.state = ClaimState.OUTDATED.value
                outdated += 1

            if (i + 1) % batch_size == 0:
                session.flush()

    if not dry_run:
        session.flush()  # Final flush for remaining claims

    return decayed, outdated
