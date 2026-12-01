"""Extraction API routes."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

from openeternal.core.extraction.pipeline import (
    ExtractionParams,
    ExtractionResult,
    build_context_map,
    build_extractor,
    prepare_evidence,
    process_claim_through_gate,
    safety_gate,
    to_domain_evidences,
)
from openeternal.core.memory.model import Claim
from openeternal.infrastructure.config import ExtractionConfig, get_config
from openeternal.infrastructure.db.models import PersonORM
from web.server.deps import ServiceCtx, get_gateway
from web.server.routers.db import require_admin
from web.server.rate_limit import limiter

router = APIRouter(prefix="/api/extract", tags=["extraction"])

logger = logging.getLogger(__name__)

# Load configurable defaults
_config = get_config()
_extraction_limit = _config.rate_limits.extraction if _config and _config.rate_limits else "5/minute"
_extraction_config = _config.extraction if _config else ExtractionConfig()


# -- Request/Response models --


class ExtractRequest(BaseModel):
    """Extraction request parameters."""
    limit: int = Field(
        default=_extraction_config.max_evidence_per_run,
        ge=1, le=10000, description="Max evidence to process",
    )
    source_type: str | None = Field(default=None, description="Filter by evidence type")
    self_only: bool = Field(default=False, description="Only process self-sent evidence")
    since: str | None = Field(default=None, description="Start date (ISO)")
    until: str | None = Field(default=None, description="End date (ISO)")
    skip_claimed_evidence: bool = Field(
        default=True,
        description="Skip evidence that already has claims",
    )
    min_content_length: int | None = Field(default=None, ge=1, description="Minimum content length")
    fuzzy_dedup: bool = Field(
        default=False,
        description="启用模糊去重",
    )
    prompt_profile: str = Field(
        default="current",
        pattern="^(current|person_targeted)$",
        description="Prompt profile (current / person_targeted)",
    )
    resolve_conflicts: bool = Field(
        default=False,
        description="启用冲突解决",
    )
    person_key: str | None = Field(default=None, description="Filter by person key")
    context_window: int = Field(default=0, ge=0, le=20, description="Sliding window context size")
    no_system_prompt: bool = Field(
        default=False,
        description="Disable system/user prompt separation",
    )
    auto_group_by_person: bool = Field(
        default=False,
        description="Auto-group extraction by person",
    )
    pre_extract_entities: bool = Field(
        default=False,
        description="Regex pre-extract entities",
    )
    min_score: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="Minimum evidence score",
    )
    min_confidence: float = Field(
        default=_extraction_config.default_min_confidence,
        ge=0.0, le=1.0,
        description="Minimum claim confidence",
    )
    conversation_id: str | None = Field(
        default=None,
        description="Filter evidence to messages from a specific conversation",
    )


class ExtractResponse(BaseModel):
    """Extraction result summary."""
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


# -- Conversion helper --


def _to_params(req: ExtractRequest) -> ExtractionParams:
    """Convert HTTP request model to domain params."""
    return ExtractionParams(
        limit=req.limit,
        source_type=req.source_type,
        self_only=req.self_only,
        since=req.since,
        until=req.until,
        person_key=req.person_key,
        conversation_id=req.conversation_id,
        min_score=req.min_score,
        min_confidence=req.min_confidence,
        skip_claimed_evidence=req.skip_claimed_evidence,
        fuzzy_dedup=req.fuzzy_dedup,
        prompt_profile=req.prompt_profile,
        no_system_prompt=req.no_system_prompt,
        context_window=req.context_window,
        auto_group_by_person=req.auto_group_by_person,
        pre_extract_entities=req.pre_extract_entities,
        resolve_conflicts=req.resolve_conflicts,
        min_content_length=req.min_content_length,
    )


def _to_response(result: ExtractionResult) -> ExtractResponse:
    """Convert domain result to HTTP response model."""
    return ExtractResponse(
        success=result.success,
        evidence_processed=result.evidence_processed,
        claims_extracted=result.claims_extracted,
        claims_merged=result.claims_merged,
        claims_blocked=result.claims_blocked,
        claims_flagged=result.claims_flagged,
        llm_failures=result.llm_failures,
        persons_processed=result.persons_processed,
        duration_seconds=result.duration_seconds,
        error=result.error,
    )


# -- Endpoints --


@router.post("", response_model=ExtractResponse, dependencies=[Depends(require_admin)])
@limiter.limit(lambda: _extraction_limit)
async def run_extraction(
    request: Request,
    ctx: ServiceCtx,
    req: ExtractRequest,
) -> ExtractResponse:
    """Run claim extraction from evidence.

    Supports all CLI extraction parameters including system/user prompt
    separation, sliding window context, and per-person auto-grouping.
    """
    t0 = time.time()

    try:
        gateway = get_gateway()
    except Exception as e:
        raise HTTPException(status_code=500, detail="Extraction failed") from e

    params = _to_params(req)

    if params.auto_group_by_person:
        from openeternal.core.extraction.pipeline import run_auto_group

        result = await run_auto_group(
            session=ctx.session,
            gateway=gateway,
            evidence_store=ctx.evidence_store,
            claim_store=ctx.claim_store,
            params=params,
            t0=t0,
        )
        return _to_response(result)

    from openeternal.core.extraction.pipeline import run_single_extraction

    result = await run_single_extraction(
        session=ctx.session,
        gateway=gateway,
        evidence_store=ctx.evidence_store,
        claim_store=ctx.claim_store,
        params=params,
        t0=t0,
    )
    return _to_response(result)


@router.get("/persons")
def list_persons_for_extraction(
    ctx: ServiceCtx,
) -> dict[str, Any]:
    """List all persons available for per-person extraction."""
    from sqlalchemy import select

    persons = list(ctx.session.execute(select(PersonORM)).scalars().all())

    return {
        "success": True,
        "persons": [
            {"id": p.id, "display_name": p.display_name}
            for p in persons
        ],
        "total": len(persons),
    }


@router.post("/preview", dependencies=[Depends(require_admin)])
async def preview_extraction(
    ctx: ServiceCtx,
    req: ExtractRequest,
) -> dict[str, Any]:
    """Preview evidence that would be processed without running extraction."""
    params = _to_params(req)
    _effective_person_key, raw_evidence = prepare_evidence(
        ctx.session, ctx.evidence_store, ctx.claim_store, params,
    )

    items = [
        {
            "id": e.id,
            "content_preview": (e.content or "")[:200],
            "source": e.source,
            "type": e.type,
            "captured_at": e.captured_at,
            "content_length": len(e.content or ""),
        }
        for e in raw_evidence
    ]

    return {"success": True, "evidence_count": len(items), "evidence": items}


@router.post("/stream", dependencies=[Depends(require_admin)])
@limiter.limit(lambda: _extraction_limit)
async def stream_extraction(
    request: Request,
    ctx: ServiceCtx,
    req: ExtractRequest,
) -> StreamingResponse:
    """SSE streaming extraction endpoint.

    Returns text/event-stream with progress events:
    - progress: {completed, total, claims_so_far}
    - claim: {entity_key, content, confidence}
    - complete: {summary}
    - error: {message}
    """
    t0 = time.time()

    _sse_headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }

    try:
        gateway = get_gateway()
    except Exception as exc:
        err_msg = str(exc)

        async def err_gen() -> AsyncGenerator[str, None]:
            yield f"data: {json.dumps({'type': 'error', 'content': err_msg})}\n\n"

        return StreamingResponse(err_gen(), media_type="text/event-stream", headers=_sse_headers)

    evidence_store = ctx.evidence_store
    claim_store = ctx.claim_store

    params = _to_params(req)
    _effective_person_key, raw_evidence = prepare_evidence(
        ctx.session, evidence_store, claim_store, params,
    )

    if not raw_evidence:

        async def empty_gen() -> AsyncGenerator[str, None]:
            evt = {"type": "complete", "evidence_processed": 0, "claims_extracted": 0}
            yield f"data: {json.dumps(evt)}\n\n"

        return StreamingResponse(empty_gen(), media_type="text/event-stream", headers=_sse_headers)

    evidences = to_domain_evidences(raw_evidence, pre_extract_entities=params.pre_extract_entities)
    context_map = build_context_map(evidence_store, raw_evidence, params.context_window)

    extractor = build_extractor(
        gateway,
        prompt_profile=params.prompt_profile,
        confidence_threshold=params.min_confidence,
        no_system_prompt=params.no_system_prompt,
        min_score=params.min_score,
    )

    # SSE generator: extract concurrently via extract_many, yield results
    async def event_generator() -> AsyncGenerator[str, None]:
        import asyncio

        n_extracted = n_merged = n_blocked = n_flagged = n_failures = 0
        claims_to_insert: list[Claim] = []
        progress_queue: asyncio.Queue[dict] = asyncio.Queue()

        def _sse(evt: dict) -> str:
            return f"data: {json.dumps(evt)}\n\n"

        # Progress callback: push events to queue for SSE yielding
        def on_progress(completed: int, total: int) -> None:
            progress_queue.put_nowait({
                "type": "progress",
                "completed": completed,
                "total": total,
            })

        try:
            # Start extraction in background task
            extract_task = asyncio.create_task(
                extractor.extract_many(
                    evidences,
                    min_score=params.min_score,
                    on_progress=on_progress,
                    context_map=context_map or None,
                )
            )

            # Yield progress events as they arrive
            while not extract_task.done():
                try:
                    evt = await asyncio.wait_for(progress_queue.get(), timeout=0.5)
                    yield _sse(evt)
                except asyncio.TimeoutError:
                    continue

            # Get final results
            results, _scores = await extract_task
            total = len(results)

            # Yield any remaining progress events
            while not progress_queue.empty():
                evt = progress_queue.get_nowait()
                yield _sse(evt)

            for i, result in enumerate(results):
                if result.parse_errors:
                    n_failures += 1
                    yield _sse({"type": "error", "content": result.parse_errors[0]})
                else:
                    for claim in result.claims:
                        _claim, disposition = process_claim_through_gate(
                            claim_store=claim_store,
                            safety_gate=safety_gate,
                            claim=claim,
                            evidences=evidences,
                        )
                        if disposition == "blocked":
                            n_blocked += 1
                        elif disposition == "merged":
                            n_merged += 1
                            yield _sse({
                                "type": "claim",
                                "entity_key": _claim.entity_key,
                                "content": _claim.content[:100],
                                "confidence": _claim.confidence,
                                "disposition": "merged",
                            })
                        else:
                            if _claim.state == "flagged":
                                n_flagged += 1
                            n_extracted += 1
                            claims_to_insert.append(_claim)
                            yield _sse({
                                "type": "claim",
                                "entity_key": _claim.entity_key,
                                "content": _claim.content[:100],
                                "confidence": _claim.confidence,
                                "disposition": _claim.state,
                            })

                yield _sse({
                    "type": "progress",
                    "completed": i + 1,
                    "total": total,
                    "claims_so_far": n_extracted + n_merged,
                })

            if claims_to_insert:
                claim_store.insert_many(claims_to_insert)

            duration = round(time.time() - t0, 1)
            yield _sse({
                "type": "complete",
                "evidence_processed": total,
                "claims_extracted": n_extracted,
                "claims_merged": n_merged,
                "claims_blocked": n_blocked,
                "claims_flagged": n_flagged,
                "llm_failures": n_failures,
                "duration_seconds": duration,
            })

        except Exception as e:
            logger.exception("Stream extraction failed")
            yield _sse({"type": "error", "content": str(e)})

    return StreamingResponse(
        event_generator(), media_type="text/event-stream", headers=_sse_headers,
    )
