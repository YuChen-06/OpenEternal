from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field, replace

import typer
from loguru import logger
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

from openeternal.cli.utils import DB_OPTION, open_session_scope
from openeternal.core.evidence.entity_regex import detect_entities, enrich_metadata
from openeternal.core.evidence.model import Evidence
from openeternal.core.evidence.scorer import EvidenceScorer
from openeternal.core.graph import (
    ClaimRelationCandidate,
    ClaimRelationCandidateGenerator,
    ClaimRelationInferencer,
    LLMClaimRelationInferencer,
    RelationInferenceBatch,
    RelationInferenceMode,
    RelationInferenceProposal,
    claim_candidate_scope_key,
)
from openeternal.core.memory import (
    Claim,
    ClaimState,
    ConflictResolver,
    MemoryExtractor,
)
from openeternal.core.memory.extractor import SUPPORTED_PROMPT_PROFILES
from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate, sanitize_claim
from openeternal.core.security.trust_context import TrustContext
from openeternal.infrastructure.config import LLMConfig, load_llm_config
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.graph_store import ClaimRelationWriteRejected, GraphStore
from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM, PersonORM
from openeternal.infrastructure.llm.cache import LLMResponseCache
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider
from openeternal.infrastructure.paths import get_sqlite_db_path
from openeternal.utils.audit import audited_command
from openeternal.utils.ids import generate_relation_id
from openeternal.utils.json import json_dumps
from openeternal.utils.time import parse_iso_utc, utc_now_iso

extract_app = typer.Typer(
    add_completion=False,
    help="Extract claims from evidence and optionally infer relations.",
)

REPO_CANONICAL_DB = get_sqlite_db_path(None, create_parent=False)


def _convert_to_domain_evidence(e: EvidenceORM) -> Evidence:
    """将 ORM Evidence 转换为 Domain Evidence"""
    return Evidence(
        id=e.id,
        content=e.content,
        source=e.source,
        captured_at=e.captured_at,
        ingested_at=e.ingested_at,
        type=e.type,
        metadata_json=e.metadata_dict(),
        is_deleted=bool(e.is_deleted),
        deleted_at=e.deleted_at,
    )


def _convert_to_domain_claim(claim: ClaimORM) -> Claim:
    return Claim(
        id=claim.id,
        claim_type=claim.claim_type,
        entity_key=claim.entity_key,
        content=claim.content,
        confidence=claim.confidence,
        evidence_ids=tuple(claim.evidence_ids_list()),
        state=claim.state,
        created_at=claim.created_at,
        superseded_by=claim.superseded_by,
        metadata_json=claim.metadata_dict(),
        memory_level=claim.memory_level,
        last_accessed_at=claim.last_accessed_at or "",
        access_count=claim.access_count,
        expires_at=claim.expires_at,
        promoted_from=claim.promoted_from,
    )


def _require_persisted_claim(claim_store: ClaimStore, claim_id: str) -> Claim:
    persisted = claim_store.get_by_id(claim_id)
    if persisted is None:
        raise RuntimeError(f"claim {claim_id} was expected in storage but not found")
    return _convert_to_domain_claim(persisted)


def _build_graph_candidate_audit(
    candidates: list[ClaimRelationCandidate],
) -> dict[str, object]:
    preview = [
        {
            "left_claim_id": candidate.left_claim_id,
            "right_claim_id": candidate.right_claim_id,
            "entity_key": candidate.entity_key,
            "left_entity_key": candidate.left_entity_key,
            "right_entity_key": candidate.right_entity_key,
            "shared_tokens": list(candidate.shared_tokens),
            "left_claim_type": candidate.left_claim_type,
            "right_claim_type": candidate.right_claim_type,
        }
        for candidate in candidates[:10]
    ]
    return {
        "graph_candidate_pairs": len(candidates),
        "graph_candidate_entities": len({candidate.entity_key for candidate in candidates}),
        "graph_candidate_preview_json": json_dumps(preview),
    }


def _active_claims_only(claims: list[Claim]) -> list[Claim]:
    return [claim for claim in claims if claim.state == ClaimState.ACTIVE.value]


def _later_timestamp(left: str, right: str) -> str:
    left_dt = parse_iso_utc(left)
    right_dt = parse_iso_utc(right)
    if left_dt is None:
        return right
    if right_dt is None:
        return left
    return right if right_dt >= left_dt else left


def _claim_with_bridge_created_at(claim: Claim, *, bridge_created_at: str) -> Claim:
    if not bridge_created_at:
        return claim
    effective_created_at = _later_timestamp(claim.created_at, bridge_created_at)
    if effective_created_at == claim.created_at:
        return claim
    return replace(claim, created_at=effective_created_at)


def _collapse_touched_claims_for_relation_bridge(claims: list[Claim]) -> list[Claim]:
    deduped_by_id: dict[str, Claim] = {}
    for claim in claims:
        existing = deduped_by_id.get(claim.id)
        if existing is None:
            deduped_by_id[claim.id] = claim
            continue

        keep_existing = (
            _later_timestamp(existing.created_at, claim.created_at) == existing.created_at
        )
        if existing.created_at == claim.created_at and (
            len(claim.evidence_ids) >= len(existing.evidence_ids)
        ):
            keep_existing = False
        chosen = existing if keep_existing else claim
        merged_created_at = _later_timestamp(existing.created_at, claim.created_at)
        deduped_by_id[claim.id] = _claim_with_bridge_created_at(
            chosen,
            bridge_created_at=merged_created_at,
        )

    return list(deduped_by_id.values())


def _build_scoped_relation_candidates(
    *,
    claim_store: ClaimStore,
    current_claims: list[Claim],
) -> tuple[dict[str, Claim], list[ClaimRelationCandidate]]:
    if not current_claims:
        return {}, []

    current_claim_ids = {claim.id for claim in current_claims}
    touched_entity_keys = sorted(
        {
            claim.entity_key.strip()
            for claim in current_claims
            if str(claim.entity_key).strip() and claim.claim_type != "relation"
        }
    )
    touched_relation_scope_keys = sorted(
        {
            claim_candidate_scope_key(claim.claim_type, claim.entity_key)
            for claim in current_claims
            if claim.claim_type == "relation"
        }
    )

    existing_claims: list[Claim] = []
    for entity_key in touched_entity_keys:
        for orm_claim in claim_store.get_active_by_entity_key(entity_key):
            if orm_claim.id in current_claim_ids:
                continue
            existing_claims.append(_convert_to_domain_claim(orm_claim))
    for scope_key in touched_relation_scope_keys:
        for orm_claim in claim_store.get_active_relation_by_scope_key(scope_key):
            if orm_claim.id in current_claim_ids:
                continue
            existing_claims.append(_convert_to_domain_claim(orm_claim))

    scoped_claims = [*current_claims, *existing_claims]
    claims_by_id = {claim.id: claim for claim in scoped_claims}
    candidates = [
        candidate
        for candidate in ClaimRelationCandidateGenerator().generate(scoped_claims)
        if (
            candidate.left_claim_id in current_claim_ids
            or candidate.right_claim_id in current_claim_ids
        )
    ]
    return claims_by_id, candidates


def _default_relation_inference_audit(
    *,
    infer_relations: bool,
    write_relations: bool,
    inference_mode: str,
) -> dict[str, object]:
    return {
        "relation_inference_enabled": json_dumps(infer_relations),
        "relation_writeback_enabled": json_dumps(write_relations),
        "relation_inference_mode": inference_mode,
        "relation_inference_candidates": 0,
        "relation_inference_proposals": 0,
        "relation_inference_skipped": 0,
        "relation_inference_failed": 0,
        "relation_inference_written": 0,
        "relation_inference_write_failures": 0,
        "relation_inference_preview_json": "[]",
        "relation_inference_failure_preview_json": "[]",
        "relation_write_failure_preview_json": "[]",
    }


def _write_relation_proposals(
    *,
    graph_store: GraphStore,
    proposals: list[RelationInferenceProposal],
) -> dict[str, object]:
    written_count = 0
    write_failures: list[dict[str, object]] = []

    for proposal in proposals:
        now = utc_now_iso()
        try:
            result = graph_store.add_relation(
                relation_id=generate_relation_id(),
                source_claim_id=proposal.source_claim_id,
                target_claim_id=proposal.target_claim_id,
                relation_type=proposal.relation_type,
                confidence=proposal.confidence,
                evidence_ids=list(proposal.evidence_ids),
                inferred_by=proposal.inferred_by,
                created_at=now,
                updated_at=now,
            )
        except Exception as exc:  # pragma: no cover - defensive path
            write_failures.append(
                {
                    "source_claim_id": proposal.source_claim_id,
                    "target_claim_id": proposal.target_claim_id,
                    "failure_reason": "write_error",
                    "message": str(exc),
                }
            )
            continue

        if isinstance(result, ClaimRelationWriteRejected):
            write_failures.append(
                {
                    "source_claim_id": proposal.source_claim_id,
                    "target_claim_id": proposal.target_claim_id,
                    "failure_reason": result.reason,
                    "message": result.message,
                }
            )
            continue

        written_count += 1

    return {
        "relation_inference_written": written_count,
        "relation_inference_write_failures": len(write_failures),
        "relation_write_failure_preview_json": json_dumps(write_failures[:10]),
    }


# ---------------------------------------------------------------------------
# Extracted pipeline stages (reusable by CLI and Web)
# ---------------------------------------------------------------------------


@dataclass
class ExtractionStats:
    """Aggregated statistics from claim post-processing."""

    total_claims: int = 0
    blocked_claims: int = 0
    flagged_claims: int = 0
    merged_exact_duplicates: int = 0
    llm_failures: int = 0
    parse_or_empty_response_count: int = 0
    extracted_claims: list[Claim] = field(default_factory=list)
    touched_relation_claims: list[Claim] = field(default_factory=list)


def _select_evidences(
    *,
    evidence_store: EvidenceStore,
    claim_store: ClaimStore,
    evidence_ids: str | None,
    limit: int,
    source_type: str | None,
    self_only: bool,
    self_signal_mode: str,
    since: str | None,
    until: str | None,
    skip_claimed_evidence: bool,
    min_content_length: int | None,
    person_key: str | None,
    pre_extract_entities: bool,
    json_output: bool,
) -> tuple[list[Evidence], str | None]:
    """Select evidence records and optionally run entity regex pre-extraction.

    Returns (evidences, warning_or_none).
    """
    if evidence_ids:
        ids = [eid.strip() for eid in evidence_ids.split(",") if eid.strip()]
        fetched = [evidence_store.get_by_id(eid) for eid in ids]
        orm_evidences: list[EvidenceORM] = [e for e in fetched if e is not None]
        missing = [eid for eid, e in zip(ids, fetched, strict=True) if e is None]
        warning = None
        if missing:
            warning = f"Warning: evidence id not found: {missing}"
        evidences = [_convert_to_domain_evidence(e) for e in orm_evidences]
    else:
        claimed_evidence_ids: set[str] = set()
        if skip_claimed_evidence:
            claimed_evidence_ids = claim_store.list_claimed_evidence_ids()

        if person_key:
            recent_evidences = evidence_store.list_recent_for_extraction_target(
                limit=limit,
                person_key=person_key,
                source_type=source_type,
                min_content_length=min_content_length,
                self_only=self_only,
                self_signal_mode=self_signal_mode,  # type: ignore[arg-type]
                exclude_evidence_ids=claimed_evidence_ids,
                since=since,
                until=until,
            )
        else:
            recent_evidences = evidence_store.list_recent_for_extraction(
                limit=limit,
                source_type=source_type,
                min_content_length=min_content_length,
                self_only=self_only,
                exclude_evidence_ids=claimed_evidence_ids,
                since=since,
                until=until,
            )
        evidences = [_convert_to_domain_evidence(e) for e in recent_evidences]
        warning = None

    if pre_extract_entities and evidences:
        enriched_count = 0
        for i, ev in enumerate(evidences):
            detected = detect_entities(ev.content or "", ev.metadata_json)
            if detected.people or detected.topics:
                new_meta = enrich_metadata(ev.metadata_json, detected)
                evidences[i] = Evidence(
                    id=ev.id,
                    content=ev.content,
                    source=ev.source,
                    captured_at=ev.captured_at,
                    ingested_at=ev.ingested_at,
                    type=ev.type,
                    metadata_json=new_meta,
                    is_deleted=ev.is_deleted,
                    deleted_at=ev.deleted_at,
                )
                enriched_count += 1
        if enriched_count and not json_output:
            typer.echo(
                f"Entity regex: enriched {enriched_count}/{len(evidences)} evidence records."
            )

    return evidences, warning


def _process_extraction_results(
    *,
    results: list,
    evidences: list[Evidence],
    claim_store: ClaimStore,
    safety_gate: MemorySafetyGate | None,
    conflict_resolver: ConflictResolver | None,
    fuzzy_dedup: bool,
    json_output: bool,
) -> ExtractionStats:
    """Post-process extraction results: safety gate, dedup, conflict resolution, insert."""
    stats = ExtractionStats()

    for result in results:
        llm_failure_for_result = False
        if result.parse_errors:
            if any(e.startswith("LLM call failed:") for e in result.parse_errors):
                stats.llm_failures += 1
                llm_failure_for_result = True
            for err in result.parse_errors:
                if not json_output:
                    typer.echo(f"Parse error: {err}", err=True)
        if (
            not result.claims
            and not llm_failure_for_result
            and (bool(result.parse_errors) or str(result.raw_response or "").strip() in {"", "[]"})
        ):
            stats.parse_or_empty_response_count += 1

        for claim in result.claims:
            if safety_gate:
                gate_result = safety_gate.check_claim(claim, evidences)
                if gate_result.decision == GateDecision.BLOCK:
                    stats.blocked_claims += 1
                    continue
                claim = sanitize_claim(claim, gate_result)
                if gate_result.decision == GateDecision.FLAG:
                    stats.flagged_claims += 1

            _is_pref = claim.entity_key.startswith("user.preference.")

            if not _is_pref:
                duplicate_claim = claim_store.find_exact_active_duplicate(claim)
                if duplicate_claim is not None:
                    stats.touched_relation_claims.append(
                        _claim_with_bridge_created_at(
                            _convert_to_domain_claim(
                                claim_store.merge_evidence_ids(
                                    duplicate_claim.id,
                                    claim.evidence_ids,
                                )
                            ),
                            bridge_created_at=claim.created_at,
                        )
                    )
                    stats.merged_exact_duplicates += 1
                    continue

                if fuzzy_dedup:
                    fuzzy_match = claim_store.find_fuzzy_duplicate(claim)
                    if fuzzy_match is not None:
                        stats.touched_relation_claims.append(
                            _claim_with_bridge_created_at(
                                _convert_to_domain_claim(
                                    claim_store.merge_evidence_ids(
                                        fuzzy_match.id,
                                        claim.evidence_ids,
                                    )
                                ),
                                bridge_created_at=claim.created_at,
                            )
                        )
                        stats.merged_exact_duplicates += 1
                        continue

            if conflict_resolver:
                conflict = conflict_resolver.detect_conflict(claim)
                if conflict:
                    resolution = conflict_resolver.resolve(conflict)
                    if not resolution.success:
                        continue
                    persisted_claim = _require_persisted_claim(
                        claim_store,
                        resolution.new_claim_id,
                    )
                    stats.extracted_claims.append(persisted_claim)
                    stats.touched_relation_claims.append(
                        _claim_with_bridge_created_at(
                            persisted_claim,
                            bridge_created_at=claim.created_at,
                        )
                    )
                    stats.total_claims += 1
                    continue

            try:
                claim_store.insert(claim)
            except ValueError as exc:
                logger.warning("Skipping invalid claim: {}", exc)
                continue
            persisted_claim = _require_persisted_claim(claim_store, claim.id)
            stats.extracted_claims.append(persisted_claim)
            stats.touched_relation_claims.append(
                _claim_with_bridge_created_at(
                    persisted_claim,
                    bridge_created_at=claim.created_at,
                )
            )
            stats.total_claims += 1

    return stats


def _run_relation_inference(
    *,
    claim_store: ClaimStore,
    graph_store: GraphStore,
    touched_relation_claims: list[Claim],
    infer_relations: bool,
    write_relations: bool,
    inference_mode: RelationInferenceMode,
    gateway: LLMGateway,
    cfg: LLMConfig,
) -> dict[str, object]:
    """Build relation candidates, run inference, optionally write results."""
    relation_claims = _active_claims_only(
        _collapse_touched_claims_for_relation_bridge(touched_relation_claims)
    )
    relation_claims_by_id, relation_candidates = _build_scoped_relation_candidates(
        claim_store=claim_store,
        current_claims=relation_claims,
    )
    graph_candidate_audit = _build_graph_candidate_audit(relation_candidates)
    relation_inference_audit = _default_relation_inference_audit(
        infer_relations=infer_relations,
        write_relations=write_relations,
        inference_mode=inference_mode.value,
    )
    if infer_relations:
        if inference_mode == RelationInferenceMode.LLM:

            async def _infer() -> RelationInferenceBatch:
                return await LLMClaimRelationInferencer(
                    gateway,
                    temperature=cfg.temperature,
                    extra_body=cfg.extra_body,
                ).infer_candidates(relation_claims_by_id, relation_candidates)

            inference_batch = asyncio.run(_infer())
        else:
            inference_batch = ClaimRelationInferencer().infer_candidates(
                relation_claims_by_id,
                relation_candidates,
            )
        audit = inference_batch.audit().to_dict()
        relation_inference_audit.update(
            {
                "relation_inference_candidates": audit["candidate_count"],
                "relation_inference_proposals": audit["proposal_count"],
                "relation_inference_skipped": audit["skipped_count"],
                "relation_inference_failed": audit["failed_count"],
                "relation_inference_preview_json": json_dumps(audit["preview"]),
                "relation_inference_failure_preview_json": json_dumps(audit["failure_preview"]),
            }
        )
        if write_relations:
            relation_inference_audit.update(
                _write_relation_proposals(
                    graph_store=graph_store,
                    proposals=list(inference_batch.proposals),
                )
            )

    return {**graph_candidate_audit, **relation_inference_audit}


def _run_vector_index(extracted_claims: list[Claim]) -> int:
    """Index extracted claims into vector store (best-effort). Returns count indexed."""
    if not extracted_claims:
        return 0
    try:
        from openeternal.adapters.mem0_adapter import Mem0Adapter, load_mem0_config

        mem0_cfg = load_mem0_config()

        # Pre-check: if neither LLM nor embedder has an API key configured, skip.
        if not mem0_cfg.llm_api_key and not mem0_cfg.embedder_api_key:
            logger.debug(
                "Vector index skipped: no mem0 API keys configured. "
                "Set OPENETERNAL_MEM0_LLM_API_KEY or OPENETERNAL_MEM0_EMBEDDER_API_KEY."
            )
            return 0

        adapter = Mem0Adapter(mem0_cfg)
        count = 0
        for claim in extracted_claims:
            try:
                adapter.extract_claims(
                    evidence=Evidence(
                        id=claim.id,
                        content=claim.content,
                        source=f"claim:{claim.entity_key}",
                        captured_at=claim.created_at,
                        ingested_at=claim.created_at,
                        type="claim",
                        metadata_json={},
                    ),
                    infer=False,
                )
                count += 1
            except Exception:
                logger.warning(
                    "Vector index failed for claim {}",
                    claim.id,
                    exc_info=True,
                )
        return count
    except Exception:
        logger.warning("Vector index init failed, skipping", exc_info=True)
        return 0


def _format_extract_output(
    *,
    json_output: bool,
    evidences: list[Evidence],
    source_type: str | None,
    self_only: bool,
    skip_claimed_evidence: bool,
    min_content_length: int | None,
    stats: ExtractionStats,
    relation_audit: dict[str, object],
    vector_index_count: int,
    cache: LLMResponseCache | None,
    duration_s: float,
) -> None:
    """Format and print extraction audit output (JSON or human-readable)."""
    ri = relation_audit
    audit_payload = {
        "evidence_processed": len(evidences),
        "candidate_source_type": source_type or "all",
        "candidate_self_only": self_only,
        "candidate_skip_claimed_evidence": skip_claimed_evidence,
        "candidate_min_content_length": min_content_length,
        "claims_extracted": stats.total_claims,
        "claims_merged_exact_duplicates": stats.merged_exact_duplicates,
        "claims_blocked": stats.blocked_claims,
        "claims_flagged": stats.flagged_claims,
        "llm_failures": stats.llm_failures,
        "parse_or_empty_response_count": stats.parse_or_empty_response_count,
        "graph_candidate_pairs": ri["graph_candidate_pairs"],
        "graph_candidate_entities": ri["graph_candidate_entities"],
        "graph_candidate_preview_json": ri["graph_candidate_preview_json"],
        "relation_inference_enabled": ri["relation_inference_enabled"],
        "relation_writeback_enabled": ri["relation_writeback_enabled"],
        "relation_inference_mode": ri["relation_inference_mode"],
        "relation_inference_candidates": ri["relation_inference_candidates"],
        "relation_inference_proposals": ri["relation_inference_proposals"],
        "relation_inference_skipped": ri["relation_inference_skipped"],
        "relation_inference_failed": ri["relation_inference_failed"],
        "relation_inference_written": ri["relation_inference_written"],
        "relation_inference_write_failures": ri["relation_inference_write_failures"],
        "relation_inference_preview_json": ri["relation_inference_preview_json"],
        "relation_inference_failure_preview_json": ri["relation_inference_failure_preview_json"],
        "relation_write_failure_preview_json": ri["relation_write_failure_preview_json"],
        "vector_indexed": vector_index_count,
        "llm_cache": cache.stats_str() if cache else "disabled",
        "duration_s": round(duration_s, 2),
    }

    if json_output:
        typer.echo(json_dumps(audit_payload, indent=2))
    else:
        dedup_info = (
            f", {stats.merged_exact_duplicates} deduped" if stats.merged_exact_duplicates else ""
        )
        blocked_info = f", {stats.blocked_claims} blocked" if stats.blocked_claims else ""
        flagged_info = f", {stats.flagged_claims} flagged" if stats.flagged_claims else ""
        typer.echo(f"\nExtraction complete ({duration_s:.1f}s)")
        typer.echo(f"  Evidence processed: {len(evidences)}")
        typer.echo(
            f"  Claims: {stats.total_claims} extracted{dedup_info}{blocked_info}{flagged_info}"
        )
        if stats.llm_failures or stats.parse_or_empty_response_count:
            issues_parts = []
            if stats.llm_failures:
                issues_parts.append(f"{stats.llm_failures} LLM failures")
            if stats.parse_or_empty_response_count:
                issues_parts.append(f"{stats.parse_or_empty_response_count} parse errors")
            typer.echo(f"  Issues: {', '.join(issues_parts)}")
        if ri["relation_inference_enabled"]:
            rel_parts = [
                f"{ri['relation_inference_proposals']} proposed",
                f"{ri['relation_inference_written']} written",
            ]
            if ri["relation_inference_failed"]:
                rel_parts.append(f"{ri['relation_inference_failed']} failed")
            typer.echo(f"  Relations: {', '.join(rel_parts)}")
        if vector_index_count:
            typer.echo(f"  Vector indexed: {vector_index_count}")
        cache_str = cache.stats_str() if cache else "disabled"
        typer.echo(f"  Cache: {cache_str}")


def _run_extract_core(
    *,
    db: str | None,
    limit: int,
    evidence_ids: str | None,
    source_type: str | None,
    self_only: bool,
    since: str | None,
    until: str | None,
    skip_claimed_evidence: bool,
    min_content_length: int | None,
    fuzzy_dedup: bool,
    prompt_profile: str,
    allow_experimental_prompt_write: bool,
    resolve_conflicts: bool,
    skip_safety_gate: bool,
    infer_relations: bool,
    write_relations: bool,
    relation_inference_mode: RelationInferenceMode,
    vector_index: bool,
    cache_dir: str | None,
    min_score: float,
    min_confidence: float,
    max_concurrency: int,
    context_window: int,
    no_system_prompt: bool,
    json_output: bool,
    person_key: str | None,
    self_signal_mode: str,
    pre_extract_entities: bool,
) -> None:
    """Core extraction logic shared by CLI command and auto-group."""
    t0 = time.time()

    with open_session_scope(db) as session:
        evidence_store = EvidenceStore(session)
        claim_store = ClaimStore(session)
        graph_store = GraphStore(session)
        cfg = load_llm_config()
        provider = LLMProvider(cfg.provider)
        gateway = LLMGateway(
            provider,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
        )
        prompt_profile = prompt_profile.strip().lower() or "current"
        resolved_db_path = get_sqlite_db_path(db, create_parent=False)
        if prompt_profile not in SUPPORTED_PROMPT_PROFILES:
            supported = ", ".join(SUPPORTED_PROMPT_PROFILES)
            raise typer.BadParameter(
                f"Unsupported prompt profile: {prompt_profile}. Expected one of: {supported}",
                param_hint="--prompt-profile",
            )
        if prompt_profile != "current":
            if not allow_experimental_prompt_write:
                raise typer.BadParameter(
                    "Experimental prompt profiles require --allow-experimental-prompt-write.",
                    param_hint="--allow-experimental-prompt-write",
                )
            if resolved_db_path == REPO_CANONICAL_DB:
                raise typer.BadParameter(
                    "Experimental prompt profiles cannot target the repo canonical DB. "
                    "Use a shadow DB or the shadow audit harness.",
                    param_hint="--db",
                )
        cache = LLMResponseCache(cache_dir, model=cfg.model) if cache_dir else None
        scorer = EvidenceScorer() if min_score > 0 else None
        extractor_kwargs: dict = {
            "cache": cache,
            "min_confidence": min_confidence,
            "scorer": scorer,
            "max_concurrency": max_concurrency,
            "use_system_prompt": not no_system_prompt,
        }
        if prompt_profile != "current":
            extractor_kwargs["prompt_profile"] = prompt_profile  # type: ignore[arg-type]
        extractor = MemoryExtractor(gateway, **extractor_kwargs)  # type: ignore[arg-type]
        safety_gate = (
            MemorySafetyGate(trust_context=TrustContext.cli()) if not skip_safety_gate else None
        )
        conflict_resolver = ConflictResolver(claim_store) if resolve_conflicts else None

        # Stage 1: Select evidence
        evidences, select_warning = _select_evidences(
            evidence_store=evidence_store,
            claim_store=claim_store,
            evidence_ids=evidence_ids,
            limit=limit,
            source_type=source_type,
            self_only=self_only,
            self_signal_mode=self_signal_mode,
            since=since,
            until=until,
            skip_claimed_evidence=skip_claimed_evidence,
            min_content_length=min_content_length,
            person_key=person_key,
            pre_extract_entities=pre_extract_entities,
            json_output=json_output,
        )
        if select_warning:
            typer.echo(select_warning, err=True)

        if not evidences:
            typer.echo("No evidence found to extract from.")
            raise typer.Exit(code=0)

        if not json_output:
            typer.echo(f"Extracting from {len(evidences)} evidence records...")

        # Build context map for sliding window
        context_map: dict[str, list[dict[str, str]]] = {}
        if context_window > 0:
            if not json_output:
                typer.echo(f"  Building context windows (size={context_window})...")
            for ev_orm in evidences:
                ctx = evidence_store.get_context_window(ev_orm.id, window_size=context_window)
                if ctx:
                    context_map[ev_orm.id] = ctx
            if not json_output:
                typer.echo(f"  Context built for {len(context_map)}/{len(evidences)} evidence")

        _extract_console = Console(stderr=True) if not json_output else None
        _extract_progress: Progress | None = None
        _extract_task_id = None

        if not json_output and len(evidences) > 3:
            _extract_progress = Progress(
                SpinnerColumn(),
                TextColumn("[bold blue]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                TextColumn("({task.completed}/{task.total})"),
                console=_extract_console,
            )
            _extract_progress.start()
            _extract_task_id = _extract_progress.add_task("Extracting claims", total=len(evidences))

        def _on_progress(completed: int, total: int) -> None:
            if _extract_progress and _extract_task_id is not None:
                _extract_progress.update(_extract_task_id, advance=completed)
            elif not json_output:
                typer.echo(f"  [{completed}/{total}] evidence processed")

        async def _run_extraction() -> tuple:
            return await extractor.extract_many(
                evidences,
                min_score=min_score,
                on_progress=_on_progress,
                context_map=context_map if context_map else None,
                type_filter=source_type,
                since=since,
            )

        extraction_output = asyncio.run(_run_extraction())

        if _extract_progress:
            _extract_progress.stop()

        if isinstance(extraction_output, tuple):
            results, scores = extraction_output
        else:
            results = extraction_output
            scores = []

        if scores and not json_output:
            skipped = sum(1 for s in scores if not s.should_extract)
            below_threshold = sum(1 for s in scores if s.should_extract and s.score < min_score)
            if skipped or below_threshold:
                typer.echo(
                    f"Evidence scoring: {len(scores)} total, "
                    f"{skipped} skipped (low quality), "
                    f"{below_threshold} below threshold ({min_score}), "
                    f"{len(results)} sent to LLM"
                )

        # Stage 2: Process extraction results (safety gate, dedup, insert)
        stats = _process_extraction_results(
            results=results,
            evidences=evidences,
            claim_store=claim_store,
            safety_gate=safety_gate,
            conflict_resolver=conflict_resolver,
            fuzzy_dedup=fuzzy_dedup,
            json_output=json_output,
        )

        duration_s = time.time() - t0

        # Stage 3: Relation inference
        relation_audit = _run_relation_inference(
            claim_store=claim_store,
            graph_store=graph_store,
            touched_relation_claims=stats.touched_relation_claims,
            infer_relations=infer_relations,
            write_relations=write_relations,
            inference_mode=relation_inference_mode,
            gateway=gateway,
            cfg=cfg,
        )

        # Stage 4: Vector indexing (best-effort)
        vector_index_count = _run_vector_index(stats.extracted_claims) if vector_index else 0

        # Stage 5: Format output
        _format_extract_output(
            json_output=json_output,
            evidences=evidences,
            source_type=source_type,
            self_only=self_only,
            skip_claimed_evidence=skip_claimed_evidence,
            min_content_length=min_content_length,
            stats=stats,
            relation_audit=relation_audit,
            vector_index_count=vector_index_count,
            cache=cache,
            duration_s=duration_s,
        )


def _run_auto_group_by_person(
    *,
    db: str | None,
    limit: int,
    source_type: str | None,
    self_only: bool,
    since: str | None,
    until: str | None,
    skip_claimed_evidence: bool,
    min_content_length: int | None,
    fuzzy_dedup: bool,
    allow_experimental_prompt_write: bool,
    resolve_conflicts: bool,
    skip_safety_gate: bool,
    infer_relations: bool,
    write_relations: bool,
    relation_inference_mode: RelationInferenceMode,
    vector_index: bool,
    cache_dir: str | None,
    min_score: float,
    min_confidence: float,
    max_concurrency: int,
    context_window: int,
    no_system_prompt: bool,
    json_output: bool,
) -> None:
    """Auto-iterate over all persons and run person-targeted extraction."""
    from sqlalchemy import select

    with open_session_scope(db) as session:
        persons = list(session.execute(select(PersonORM)).scalars().all())

    if not persons:
        typer.echo("No persons found in database.")
        return

    if not json_output:
        typer.echo(f"Auto-group extraction: {len(persons)} persons found")

    for i, person in enumerate(persons):
        person_key = f"person:{person.id}"
        if not json_output:
            typer.echo(f"\n--- [{i + 1}/{len(persons)}] {person.display_name} ({person_key}) ---")

        # Invoke the core extraction logic for each person
        try:
            _run_extract_core(
                db=db,
                limit=limit,
                source_type=source_type,
                self_only=self_only,
                since=since,
                until=until,
                skip_claimed_evidence=skip_claimed_evidence,
                min_content_length=min_content_length,
                fuzzy_dedup=fuzzy_dedup,
                prompt_profile="person_targeted",
                allow_experimental_prompt_write=True,  # auto-group implies consent
                resolve_conflicts=resolve_conflicts,
                skip_safety_gate=skip_safety_gate,
                infer_relations=infer_relations,
                write_relations=write_relations,
                relation_inference_mode=relation_inference_mode,
                vector_index=vector_index,
                cache_dir=cache_dir,
                min_score=min_score,
                min_confidence=min_confidence,
                max_concurrency=max_concurrency,
                json_output=json_output,
                person_key=person_key,
                self_signal_mode="none",
                pre_extract_entities=True,
                context_window=context_window,
                no_system_prompt=no_system_prompt,
                evidence_ids=None,
            )
        except typer.Exit:
            pass  # Exit(0) from sub-run is normal
        except Exception as e:
            if not json_output:
                typer.echo(f"  ERROR: {e}", err=True)

    if not json_output:
        typer.echo(f"\nAuto-group extraction complete: {len(persons)} persons processed")


@extract_app.command("run")
@audited_command("extract", "run")
def run(
    db: str | None = DB_OPTION,
    evidence_ids: str | None = typer.Option(None, "--evidence-ids"),
    limit: int = typer.Option(10, "--limit"),
    source_type: str | None = typer.Option(None, "--source-type"),
    self_only: bool = typer.Option(False, "--self-only"),
    since: str | None = typer.Option(None, "--since", help="Evidence captured_at start (ISO date)"),
    until: str | None = typer.Option(None, "--until", help="Evidence captured_at end (ISO date)"),
    skip_claimed_evidence: bool = typer.Option(
        True,
        "--skip-claimed-evidence/--include-claimed-evidence",
    ),
    min_content_length: int | None = typer.Option(None, "--min-content-length", min=1),
    fuzzy_dedup: bool = typer.Option(
        False,
        "--fuzzy-dedup",
        help="Check for near-duplicate claims (Jaccard >= 0.8) before inserting.",
    ),
    prompt_profile: str = typer.Option(
        "current",
        "--prompt-profile",
        help="current | person_targeted",
    ),
    allow_experimental_prompt_write: bool = typer.Option(
        False,
        "--allow-experimental-prompt-write",
        help=(
            "Required to use experimental non-current prompt profiles. "
            "Use only on shadow/operator-targeted DBs."
        ),
    ),
    resolve_conflicts: bool = typer.Option(False, "--resolve-conflicts"),
    skip_safety_gate: bool = typer.Option(False, "--skip-safety-gate"),
    infer_relations: bool = typer.Option(
        True,
        "--infer-relations/--no-infer-relations",
    ),
    write_relations: bool = typer.Option(
        True,
        "--write-relations/--no-write-relations",
    ),
    relation_inference_mode: RelationInferenceMode = typer.Option(
        RelationInferenceMode.RULE,
        "--relation-inference-mode",
        help="rule | llm",
    ),
    vector_index: bool = typer.Option(
        True,
        "--vector-index/--no-vector-index",
        help="Index extracted claims into vector store (mem0/Qdrant) after extraction.",
    ),
    cache_dir: str | None = typer.Option(
        None,
        "--cache-dir",
        help="Directory for LLM response cache. Enables prompt-hash caching to reduce API costs.",
    ),
    min_score: float = typer.Option(
        0.0,
        "--min-score",
        min=0.0,
        max=1.0,
        help="Minimum evidence quality score (0.0-1.0). Evidence below this score is skipped.",
    ),
    min_confidence: float = typer.Option(
        0.6,
        "--min-confidence",
        min=0.0,
        max=1.0,
        help="Minimum claim confidence threshold (0.0-1.0). Claims below this are rejected.",
    ),
    max_concurrency: int = typer.Option(
        5,
        "--max-concurrency",
        min=1,
        max=50,
        help="Maximum concurrent LLM calls.",
    ),
    json_output: bool = typer.Option(
        False, "--json/--no-json", help="Output as JSON (default: human-readable)."
    ),
    person_key: str | None = typer.Option(
        None,
        "--person-key",
        help="Filter evidence by person key (e.g., 'person:self'). Uses person-aware extraction.",
    ),
    self_signal_mode: str = typer.Option(
        "top_level_or_sender",
        "--self-signal-mode",
        help="Self signal mode: none | top_level_only | top_level_or_sender",
    ),
    pre_extract_entities: bool = typer.Option(
        False,
        "--pre-extract-entities",
        help="Regex pre-extract entity mentions from content/metadata before LLM extraction.",
    ),
    context_window: int = typer.Option(
        0,
        "--context-window",
        min=0,
        max=20,
        help="Number of surrounding messages to include as context (0=disabled, recommend 4).",
    ),
    no_system_prompt: bool = typer.Option(
        False,
        "--no-system-prompt",
        help="Disable system/user prompt split (use legacy single-prompt mode).",
    ),
    auto_group_by_person: bool = typer.Option(
        False,
        "--auto-group-by-person",
        help="Auto-iterate over all persons and run person-targeted extraction for each.",
    ),
) -> None:
    """Extract claims from evidence.

    Uses LLM to extract structured claims from evidence records.
    """
    if not infer_relations:
        write_relations = False
    if evidence_ids and (source_type is not None or self_only or min_content_length is not None):
        raise typer.BadParameter(
            "--evidence-ids cannot be combined with candidate selection flags",
            param_hint="--evidence-ids",
        )
    if auto_group_by_person and person_key:
        raise typer.BadParameter(
            "--auto-group-by-person cannot be combined with --person-key",
            param_hint="--auto-group-by-person",
        )

    # Auto-group by person: enumerate all persons and run extraction per-person
    if auto_group_by_person:
        _run_auto_group_by_person(
            db=db,
            limit=limit,
            source_type=source_type,
            self_only=self_only,
            since=since,
            until=until,
            skip_claimed_evidence=skip_claimed_evidence,
            min_content_length=min_content_length,
            fuzzy_dedup=fuzzy_dedup,
            allow_experimental_prompt_write=allow_experimental_prompt_write,
            resolve_conflicts=resolve_conflicts,
            skip_safety_gate=skip_safety_gate,
            infer_relations=infer_relations,
            write_relations=write_relations,
            relation_inference_mode=relation_inference_mode,
            vector_index=vector_index,
            cache_dir=cache_dir,
            min_score=min_score,
            min_confidence=min_confidence,
            max_concurrency=max_concurrency,
            context_window=context_window,
            no_system_prompt=no_system_prompt,
            json_output=json_output,
        )
        return

    _run_extract_core(
        db=db,
        limit=limit,
        evidence_ids=evidence_ids,
        source_type=source_type,
        self_only=self_only,
        since=since,
        until=until,
        skip_claimed_evidence=skip_claimed_evidence,
        min_content_length=min_content_length,
        fuzzy_dedup=fuzzy_dedup,
        prompt_profile=prompt_profile,
        allow_experimental_prompt_write=allow_experimental_prompt_write,
        resolve_conflicts=resolve_conflicts,
        skip_safety_gate=skip_safety_gate,
        infer_relations=infer_relations,
        write_relations=write_relations,
        relation_inference_mode=relation_inference_mode,
        vector_index=vector_index,
        cache_dir=cache_dir,
        min_score=min_score,
        min_confidence=min_confidence,
        max_concurrency=max_concurrency,
        context_window=context_window,
        no_system_prompt=no_system_prompt,
        json_output=json_output,
        person_key=person_key,
        self_signal_mode=self_signal_mode,
        pre_extract_entities=pre_extract_entities,
    )
