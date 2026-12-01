"""Extraction pipeline — domain logic for claim extraction.

Moved from web/server/routers/extraction.py to decouple from HTTP layer.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy.orm import Session

from openeternal.core.evidence.model import Evidence
from openeternal.core.evidence.scorer import EvidenceScorer
from openeternal.core.memory.extractor import MemoryExtractor
from openeternal.core.memory.model import Claim
from openeternal.core.security.memory_gate import MemorySafetyGate
from openeternal.core.security.trust_context import TrustContext
from openeternal.infrastructure.config import ExtractionConfig, get_config
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.models import PersonORM
from openeternal.infrastructure.llm.gateway import LLMGateway

# Configurable defaults
_config = get_config()
_extraction_config = _config.extraction if _config else ExtractionConfig()

# Module-level shared safety gate instance (avoids repeated construction)
safety_gate = MemorySafetyGate(trust_context=TrustContext.mcp())


# -- Data classes --


@dataclass(frozen=True)
class ExtractionParams:
    """Extraction parameters — the domain-layer equivalent of ExtractRequest."""

    limit: int = _extraction_config.max_evidence_per_run
    source_type: str | None = None
    self_only: bool = False
    since: str | None = None
    until: str | None = None
    person_key: str | None = None
    conversation_id: str | None = None
    min_score: float = 0.0
    min_confidence: float = _extraction_config.default_min_confidence
    skip_claimed_evidence: bool = True
    fuzzy_dedup: bool = False
    prompt_profile: str = "current"
    no_system_prompt: bool = False
    context_window: int = 0
    auto_group_by_person: bool = False
    pre_extract_entities: bool = False
    resolve_conflicts: bool = False
    min_content_length: int | None = None


@dataclass
class ExtractionResult:
    """Result of an extraction run."""

    success: bool
    evidence_processed: int = 0
    claims_extracted: int = 0
    claims_merged: int = 0
    claims_blocked: int = 0
    claims_flagged: int = 0
    llm_failures: int = 0
    persons_processed: int = 0
    duration_seconds: float = 0.0
    error: str | None = None


# -- Pipeline functions --


def resolve_person_key(
    session: Session,
    person_key: str | None,
    conversation_id: str | None,
) -> str | None:
    """Resolve effective person_key, falling back to conversation_id lookup."""
    if person_key:
        return person_key
    if conversation_id:
        from sqlalchemy import select as sa_select

        from openeternal.infrastructure.db.models import ConversationORM

        conv = (
            session.execute(sa_select(ConversationORM).where(ConversationORM.id == conversation_id))
            .scalars()
            .first()
        )
        if conv and conv.person_key:
            return conv.person_key
    return None


def load_raw_evidence(
    evidence_store: EvidenceStore,
    claim_store: ClaimStore,
    *,
    limit: int,
    source_type: str | None,
    self_only: bool,
    since: str | None,
    until: str | None,
    person_key: str | None,
    skip_claimed_evidence: bool,
    min_content_length: int | None,
) -> list[Any]:
    """Load evidence rows, optionally filtered by person_key and claimed IDs."""
    claimed_ids = set(claim_store.list_claimed_evidence_ids()) if skip_claimed_evidence else set()
    if person_key:
        return evidence_store.list_recent_for_extraction_target(
            person_key=person_key,
            self_signal_mode="none",
            limit=limit,
            source_type=source_type,
            min_content_length=min_content_length,
            self_only=self_only,
            exclude_evidence_ids=claimed_ids,
            since=since,
            until=until,
        )
    return evidence_store.list_recent_for_extraction(
        limit=limit,
        source_type=source_type,
        min_content_length=min_content_length,
        self_only=self_only,
        exclude_evidence_ids=claimed_ids,
        since=since,
        until=until,
    )


def prepare_evidence(
    session: Session,
    evidence_store: EvidenceStore,
    claim_store: ClaimStore,
    params: ExtractionParams,
) -> tuple[str | None, list]:
    """Resolve person key and load raw evidence."""
    person_key = resolve_person_key(session, params.person_key, params.conversation_id)
    raw = load_raw_evidence(
        evidence_store,
        claim_store,
        limit=params.limit,
        source_type=params.source_type,
        self_only=params.self_only,
        since=params.since,
        until=params.until,
        person_key=person_key,
        skip_claimed_evidence=params.skip_claimed_evidence,
        min_content_length=params.min_content_length,
    )
    return person_key, raw


def to_domain_evidences(
    raw_evidence: list[Any],
    *,
    pre_extract_entities: bool,
) -> list[Evidence]:
    """Convert ORM rows to domain Evidence objects, optionally enriching metadata."""
    from openeternal.core.evidence.entity_regex import detect_entities, enrich_metadata

    evidences: list[Evidence] = []
    for e in raw_evidence:
        meta = e.metadata_dict()
        if pre_extract_entities:
            detected = detect_entities(e.content or "", meta)
            if detected.people or detected.topics:
                meta = enrich_metadata(meta, detected)
        evidences.append(
            Evidence(
                id=e.id,
                content=e.content,
                source=e.source,
                captured_at=e.captured_at,
                ingested_at=e.ingested_at,
                type=e.type,
                metadata_json=meta,
                is_deleted=bool(e.is_deleted),
                deleted_at=e.deleted_at,
            )
        )
    return evidences


def build_context_map(
    evidence_store: EvidenceStore,
    raw_evidence: list[Any],
    window_size: int,
) -> dict[str, list[dict[str, str]]]:
    """Build a context window map for evidence items."""
    if window_size <= 0:
        return {}
    return {
        e.id: ctx
        for e in raw_evidence
        if (ctx := evidence_store.get_context_window(e.id, window_size=window_size))
    }


def build_extractor(
    gateway: LLMGateway,
    *,
    prompt_profile: str = "current",
    confidence_threshold: float = 0.6,
    no_system_prompt: bool = False,
    min_score: float = 0.0,
) -> MemoryExtractor:
    """Build MemoryExtractor from explicit parameters."""
    scorer = EvidenceScorer() if min_score > 0 else None
    return MemoryExtractor(
        gateway,  # type: ignore[arg-type]  # LiteLLMGateway satisfies LLMGatewayLike structurally
        min_confidence=confidence_threshold,
        prompt_profile=prompt_profile,  # type: ignore[arg-type]
        scorer=scorer,
        use_system_prompt=not no_system_prompt,
    )


def process_claim_through_gate(
    *,
    claim_store: ClaimStore,
    safety_gate: MemorySafetyGate,
    claim: Claim,
    evidences: list[Evidence],
) -> tuple[Claim, str]:
    """Process a single claim through safety gate + merge.

    Returns (claim, disposition) where disposition is 'blocked', 'flagged',
    'merged', or 'inserted'. Does NOT insert -- callers should collect
    'inserted' claims and batch-insert via claim_store.insert_many().
    """
    gate = safety_gate.check_claim(claim, evidences)
    if gate.decision == "BLOCK":
        return claim, "blocked"
    if gate.decision == "FLAG":
        claim = replace(claim, state="flagged")
    existing = claim_store.find_exact_active_duplicate(claim)
    if existing:
        claim_store.merge_reinforce(existing, claim)
        return claim, "merged"
    return claim, "inserted"


async def process_extraction_results(
    *,
    claim_store: ClaimStore,
    extractor: MemoryExtractor,
    evidences: list[Evidence],
    min_score: float,
    context_map: dict[str, list[dict[str, str]]] | None,
) -> tuple[int, int, int, int, int]:
    """Run extraction, process results through safety gate, insert/merge claims.

    Returns (claims_extracted, claims_merged, claims_blocked, claims_flagged, llm_failures).
    """
    results_list, _scores = await extractor.extract_many(
        evidences,
        min_score=min_score,
        context_map=context_map,
    )
    extracted = merged = blocked = flagged = failures = 0
    claims_to_insert: list[Claim] = []

    for result in results_list:
        if result.parse_errors:
            failures += 1
            continue
        for claim in result.claims:
            _claim, disposition = process_claim_through_gate(
                claim_store=claim_store,
                safety_gate=safety_gate,
                claim=claim,
                evidences=evidences,
            )
            if disposition == "blocked":
                blocked += 1
            elif disposition == "merged":
                merged += 1
            else:  # inserted (possibly flagged)
                if _claim.state == "flagged":
                    flagged += 1
                extracted += 1
                claims_to_insert.append(_claim)

    if claims_to_insert:
        claim_store.insert_many(claims_to_insert)

    return extracted, merged, blocked, flagged, failures


async def run_single_extraction(
    *,
    session: Session,
    gateway: LLMGateway,
    evidence_store: EvidenceStore,
    claim_store: ClaimStore,
    params: ExtractionParams,
    t0: float,
) -> ExtractionResult:
    """Run a single extraction pass."""
    _effective_person_key, raw_evidence = prepare_evidence(
        session,
        evidence_store,
        claim_store,
        params,
    )

    if not raw_evidence:
        return ExtractionResult(success=True, evidence_processed=0, duration_seconds=0.0)

    evidences = to_domain_evidences(raw_evidence, pre_extract_entities=params.pre_extract_entities)
    context_map = build_context_map(evidence_store, raw_evidence, params.context_window)

    extractor = build_extractor(
        gateway,
        prompt_profile=params.prompt_profile,
        confidence_threshold=params.min_confidence,
        no_system_prompt=params.no_system_prompt,
        min_score=params.min_score,
    )

    extracted, merged, blocked, flagged, failures = await process_extraction_results(
        claim_store=claim_store,
        min_score=params.min_score,
        context_map=context_map or None,
        extractor=extractor,
        evidences=evidences,
    )

    return ExtractionResult(
        success=True,
        evidence_processed=len(evidences),
        claims_extracted=extracted,
        claims_merged=merged,
        claims_blocked=blocked,
        claims_flagged=flagged,
        llm_failures=failures,
        duration_seconds=round(time.time() - t0, 1),
    )


async def run_auto_group(
    *,
    session: Session,
    gateway: LLMGateway,
    evidence_store: EvidenceStore,
    claim_store: ClaimStore,
    params: ExtractionParams,
    t0: float,
) -> ExtractionResult:
    """Run per-person auto-grouped extraction."""
    from sqlalchemy import select

    persons = list(session.execute(select(PersonORM)).scalars().all())

    if not persons:
        return ExtractionResult(success=True, duration_seconds=0.0)

    totals: dict[str, int] = {
        "claims_extracted": 0,
        "claims_merged": 0,
        "claims_blocked": 0,
        "claims_flagged": 0,
        "llm_failures": 0,
        "evidence_processed": 0,
    }

    for person in persons:
        person_key = f"person:{person.id}"
        sub_params = replace(
            params,
            person_key=person_key,
            prompt_profile="person_targeted",
            pre_extract_entities=True,
            auto_group_by_person=False,
        )

        result = await run_single_extraction(
            session=session,
            gateway=gateway,
            evidence_store=evidence_store,
            claim_store=claim_store,
            params=sub_params,
            t0=t0,
        )

        for k in totals:
            totals[k] += getattr(result, k)

    return ExtractionResult(
        success=totals["llm_failures"] == 0,
        persons_processed=len(persons),
        duration_seconds=round(time.time() - t0, 1),
        evidence_processed=totals["evidence_processed"],
        claims_extracted=totals["claims_extracted"],
        claims_merged=totals["claims_merged"],
        claims_blocked=totals["claims_blocked"],
        claims_flagged=totals["claims_flagged"],
        llm_failures=totals["llm_failures"],
    )
