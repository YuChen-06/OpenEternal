"""Claim graph relation inference protocol and implementations."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from openeternal.core.graph.candidate_generator import (
    ClaimCandidateLike,
    ClaimRelationCandidate,
    ClaimRelationCandidateGenerator,
)
from openeternal.core.memory.negation import (
    BOUNDARY_PREFERENCE_PAIR as _BOUNDARY_PREFERENCE_PAIR,
)
from openeternal.core.memory.negation import (
    is_contradictory_by_negation,
)
from openeternal.core.protocols import LLMGatewayLike as RelationInferenceGateway

_SUPPORTED_RELATION_TYPES = frozenset({"IMPLIES", "CONTRADICTS", "RELATED_TO"})
_PREVIEW_LIMIT = 10
_JSON_OBJECT_RE = re.compile(r"\{[\s\S]*\}")

# These confidence values are empirically derived from testing.
# They are not arbitrary but are hardcoded for consistency.
# To tune, adjust these constants and re-run the test suite.
CONTRADICTS_CONFIDENCE = 0.82
IMPLIES_BASE_CONFIDENCE = 0.76
RELATED_TO_BASE_CONFIDENCE = 0.55
RELATED_TO_INCREMENT = 0.05

_LLM_RELATION_PROMPT_TEMPLATE = """You are a claim graph relation inference assistant.

Analyze whether these two claims should be connected in a memory graph.

Claim A
- id: {left_claim_id}
- type: {left_claim_type}
- entity_key: {left_entity_key}
- content: {left_content}

Claim B
- id: {right_claim_id}
- type: {right_claim_type}
- entity_key: {right_entity_key}
- content: {right_content}

Candidate scope key: {entity_key}
Shared topic tokens: {shared_tokens}

Rules:
1. Only use relation types IMPLIES, CONTRADICTS, RELATED_TO.
2. If there is no reliable relation, set has_relation to false.
3. Use source_claim_id and target_claim_id to encode direction for IMPLIES.
4. For CONTRADICTS and RELATED_TO, you may keep the input order.
5. Keep confidence in [0.0, 1.0].

Return only one JSON object:
{{
  "has_relation": true,
  "relation_type": "IMPLIES|CONTRADICTS|RELATED_TO|null",
  "confidence": 0.0,
  "reason": "short explanation",
  "source_claim_id": "{left_claim_id}",
  "target_claim_id": "{right_claim_id}"
}}
"""


class RelationInferenceMode(str, Enum):
    RULE = "rule"
    LLM = "llm"


class RelationInferenceStatus(str, Enum):
    PROPOSED = "proposed"
    SKIPPED = "skipped"
    FAILED = "failed"


class RelationInferenceFailureReason(str, Enum):
    UNSUPPORTED_PAIR = "unsupported_pair"
    INSUFFICIENT_OVERLAP = "insufficient_overlap"
    NO_RELATION = "no_relation"
    PROVIDER_ERROR = "provider_error"
    PARSE_ERROR = "parse_error"
    WRITE_ERROR = "write_error"


@dataclass(frozen=True)
class RelationInferenceProposal:
    source_claim_id: str
    target_claim_id: str
    relation_type: str
    confidence: float
    reason: str
    inferred_by: str = "rule"
    evidence_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_claim_id": self.source_claim_id,
            "target_claim_id": self.target_claim_id,
            "relation_type": self.relation_type,
            "confidence": self.confidence,
            "reason": self.reason,
            "inferred_by": self.inferred_by,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass(frozen=True)
class RelationInferenceOutcome:
    left_claim_id: str
    right_claim_id: str
    status: str
    proposal: RelationInferenceProposal | None = None
    failure_reason: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "left_claim_id": self.left_claim_id,
            "right_claim_id": self.right_claim_id,
            "status": self.status,
        }
        if self.proposal is not None:
            payload["proposal"] = self.proposal.to_dict()
        if self.failure_reason is not None:
            payload["failure_reason"] = self.failure_reason
        if self.message is not None:
            payload["message"] = self.message
        return payload


@dataclass(frozen=True)
class RelationInferenceAudit:
    candidate_count: int
    proposal_count: int
    skipped_count: int
    failed_count: int
    preview: tuple[dict[str, Any], ...]
    failure_preview: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_count": self.candidate_count,
            "proposal_count": self.proposal_count,
            "skipped_count": self.skipped_count,
            "failed_count": self.failed_count,
            "preview": list(self.preview),
            "failure_preview": list(self.failure_preview),
        }


@dataclass(frozen=True)
class RelationInferenceBatch:
    candidates: tuple[ClaimRelationCandidate, ...]
    outcomes: tuple[RelationInferenceOutcome, ...]

    @property
    def proposals(self) -> tuple[RelationInferenceProposal, ...]:
        return tuple(
            outcome.proposal
            for outcome in self.outcomes
            if outcome.proposal is not None
            and outcome.status == RelationInferenceStatus.PROPOSED.value
        )

    def audit(self, *, preview_limit: int = _PREVIEW_LIMIT) -> RelationInferenceAudit:
        proposal_preview = tuple(proposal.to_dict() for proposal in self.proposals[:preview_limit])
        failure_preview = tuple(
            outcome.to_dict()
            for outcome in self.outcomes
            if outcome.status != RelationInferenceStatus.PROPOSED.value
        )[:preview_limit]
        return RelationInferenceAudit(
            candidate_count=len(self.candidates),
            proposal_count=len(self.proposals),
            skipped_count=sum(
                1
                for outcome in self.outcomes
                if outcome.status == RelationInferenceStatus.SKIPPED.value
            ),
            failed_count=sum(
                1
                for outcome in self.outcomes
                if outcome.status == RelationInferenceStatus.FAILED.value
            ),
            preview=proposal_preview,
            failure_preview=failure_preview,
        )


def _make_outcome(
    candidate: ClaimRelationCandidate,
    *,
    status: str,
    failure_reason: str | None = None,
    message: str | None = None,
    proposal: RelationInferenceProposal | None = None,
) -> RelationInferenceOutcome:
    """Shorthand for constructing a RelationInferenceOutcome from a candidate."""
    return RelationInferenceOutcome(
        left_claim_id=candidate.left_claim_id,
        right_claim_id=candidate.right_claim_id,
        status=status,
        failure_reason=failure_reason,
        message=message,
        proposal=proposal,
    )


class ClaimRelationInferencer:
    """Infer MVP graph relations from deterministic candidate pairs."""

    def __init__(
        self,
        *,
        candidate_generator: ClaimRelationCandidateGenerator | None = None,
    ) -> None:
        self._candidate_generator = candidate_generator or ClaimRelationCandidateGenerator()

    def infer(self, claims: Sequence[ClaimCandidateLike]) -> RelationInferenceBatch:
        claims_by_id = {claim.id: claim for claim in claims}
        candidates = self._candidate_generator.generate(claims)
        return self.infer_candidates(claims_by_id, candidates)

    def infer_candidates(
        self,
        claims_by_id: Mapping[str, ClaimCandidateLike],
        candidates: Sequence[ClaimRelationCandidate],
    ) -> RelationInferenceBatch:
        outcomes = tuple(self.infer_candidate(claims_by_id, candidate) for candidate in candidates)
        return RelationInferenceBatch(candidates=tuple(candidates), outcomes=outcomes)

    def infer_candidate(
        self,
        claims_by_id: Mapping[str, ClaimCandidateLike],
        candidate: ClaimRelationCandidate,
    ) -> RelationInferenceOutcome:
        left_claim = claims_by_id.get(candidate.left_claim_id)
        right_claim = claims_by_id.get(candidate.right_claim_id)
        if left_claim is None or right_claim is None:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="candidate references missing claim content",
            )

        if not candidate.shared_tokens:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.INSUFFICIENT_OVERLAP.value,
                message="candidate did not retain shared topic tokens",
            )

        if not self._is_supported_pair(left_claim.claim_type, right_claim.claim_type):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.UNSUPPORTED_PAIR.value,
                message=(
                    "unsupported claim type pair: "
                    f"{left_claim.claim_type} <-> {right_claim.claim_type}"
                ),
            )

        proposal = self._infer_proposal(left_claim, right_claim, candidate)
        if proposal is None:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.NO_RELATION.value,
                message="candidate did not satisfy any MVP relation rule",
            )

        return _make_outcome(
            candidate,
            status=RelationInferenceStatus.PROPOSED.value,
            proposal=proposal,
        )

    @staticmethod
    def _is_supported_pair(left_claim_type: str, right_claim_type: str) -> bool:
        from openeternal.core.memory.negation import is_type_compatible

        return is_type_compatible(left_claim_type, right_claim_type)

    def _infer_proposal(
        self,
        left_claim: ClaimCandidateLike,
        right_claim: ClaimCandidateLike,
        candidate: ClaimRelationCandidate,
    ) -> RelationInferenceProposal | None:
        if self._is_contradictory(left_claim.content, right_claim.content):
            reason = (
                "claims share topic tokens "
                f"{', '.join(candidate.shared_tokens[:5])} but disagree on negation polarity"
            )
            return RelationInferenceProposal(
                source_claim_id=left_claim.id,
                target_claim_id=right_claim.id,
                relation_type="CONTRADICTS",
                confidence=CONTRADICTS_CONFIDENCE,
                reason=reason,
                evidence_ids=self._merge_evidence_ids(left_claim, right_claim),
            )

        if frozenset({left_claim.claim_type, right_claim.claim_type}) == _BOUNDARY_PREFERENCE_PAIR:
            source_claim = left_claim if left_claim.claim_type == "boundary" else right_claim
            target_claim = right_claim if source_claim is left_claim else left_claim
            reason = (
                "boundary and preference claims share topic tokens "
                f"{', '.join(candidate.shared_tokens[:5])}"
            )
            return RelationInferenceProposal(
                source_claim_id=source_claim.id,
                target_claim_id=target_claim.id,
                relation_type="IMPLIES",
                confidence=IMPLIES_BASE_CONFIDENCE,
                reason=reason,
                evidence_ids=self._merge_evidence_ids(left_claim, right_claim),
            )

        shared_token_count = len(candidate.shared_tokens)
        if shared_token_count >= 1:
            confidence = min(
                RELATED_TO_BASE_CONFIDENCE + shared_token_count * RELATED_TO_INCREMENT,
                0.9,
            )
            reason = (
                "claims share the same candidate scope and topic tokens "
                f"{', '.join(candidate.shared_tokens[:5])}"
            )
            return RelationInferenceProposal(
                source_claim_id=left_claim.id,
                target_claim_id=right_claim.id,
                relation_type="RELATED_TO",
                confidence=confidence,
                reason=reason,
                evidence_ids=self._merge_evidence_ids(left_claim, right_claim),
            )

        return None

    @staticmethod
    def _merge_evidence_ids(
        left_claim: ClaimCandidateLike,
        right_claim: ClaimCandidateLike,
    ) -> tuple[str, ...]:
        left_ids = tuple(getattr(left_claim, "evidence_ids", ()) or ())
        right_ids = tuple(getattr(right_claim, "evidence_ids", ()) or ())
        return tuple(dict.fromkeys([*left_ids, *right_ids]))

    @staticmethod
    def _is_contradictory(left_content: str, right_content: str) -> bool:
        return is_contradictory_by_negation(left_content, right_content)


class LLMClaimRelationInferencer:
    """Infer claim relations via provider-backed JSON responses."""

    def __init__(
        self,
        gateway: RelationInferenceGateway,
        *,
        candidate_generator: ClaimRelationCandidateGenerator | None = None,
        temperature: float | None = None,
        extra_body: dict[str, Any] | None = None,
        inferred_by: str = "llm",
    ) -> None:
        self._gateway = gateway
        self._candidate_generator = candidate_generator or ClaimRelationCandidateGenerator()
        self._temperature = temperature
        self._extra_body = extra_body
        self._inferred_by = inferred_by

    async def infer(self, claims: Sequence[ClaimCandidateLike]) -> RelationInferenceBatch:
        claims_by_id = {claim.id: claim for claim in claims}
        candidates = self._candidate_generator.generate(claims)
        return await self.infer_candidates(claims_by_id, candidates)

    async def infer_candidates(
        self,
        claims_by_id: Mapping[str, ClaimCandidateLike],
        candidates: Sequence[ClaimRelationCandidate],
    ) -> RelationInferenceBatch:
        import asyncio

        semaphore = asyncio.Semaphore(5)

        async def bounded_infer(candidate: ClaimRelationCandidate) -> RelationInferenceOutcome:
            async with semaphore:
                return await self.infer_candidate(claims_by_id, candidate)

        outcomes = await asyncio.gather(*[bounded_infer(c) for c in candidates])
        return RelationInferenceBatch(candidates=tuple(candidates), outcomes=tuple(outcomes))

    async def infer_candidate(
        self,
        claims_by_id: Mapping[str, ClaimCandidateLike],
        candidate: ClaimRelationCandidate,
    ) -> RelationInferenceOutcome:
        left_claim = claims_by_id.get(candidate.left_claim_id)
        right_claim = claims_by_id.get(candidate.right_claim_id)
        if left_claim is None or right_claim is None:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="candidate references missing claim content",
            )

        if not candidate.shared_tokens:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.INSUFFICIENT_OVERLAP.value,
                message="candidate did not retain shared topic tokens",
            )

        if not ClaimRelationInferencer._is_supported_pair(
            left_claim.claim_type,
            right_claim.claim_type,
        ):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.UNSUPPORTED_PAIR.value,
                message=(
                    "unsupported claim type pair: "
                    f"{left_claim.claim_type} <-> {right_claim.claim_type}"
                ),
            )

        prompt = _LLM_RELATION_PROMPT_TEMPLATE.format(
            left_claim_id=left_claim.id,
            left_claim_type=left_claim.claim_type,
            left_content=left_claim.content,
            left_entity_key=candidate.left_entity_key or left_claim.entity_key,
            right_claim_id=right_claim.id,
            right_claim_type=right_claim.claim_type,
            right_content=right_claim.content,
            right_entity_key=candidate.right_entity_key or right_claim.entity_key,
            entity_key=candidate.entity_key,
            shared_tokens=(
                ", ".join(candidate.shared_tokens) if candidate.shared_tokens else "(none)"
            ),
        )

        try:
            response = await self._gateway.generate(
                prompt,
                temperature=self._temperature,
                extra_body=self._extra_body,
            )
        except Exception as exc:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PROVIDER_ERROR.value,
                message=str(exc).strip() or repr(exc),
            )

        return self._parse_response(
            candidate,
            left_claim=left_claim,
            right_claim=right_claim,
            content=response.content,
        )

    def _parse_response(
        self,
        candidate: ClaimRelationCandidate,
        *,
        left_claim: ClaimCandidateLike,
        right_claim: ClaimCandidateLike,
        content: str,
    ) -> RelationInferenceOutcome:
        payload = _extract_json_object(content)
        if payload is None:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="no JSON object found in provider response",
            )

        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message=f"JSON parse error: {exc}",
            )

        if not isinstance(data, dict):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="provider response is not a JSON object",
            )

        if not data.get("has_relation", False):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.SKIPPED.value,
                failure_reason=RelationInferenceFailureReason.NO_RELATION.value,
                message=str(data.get("reason") or "provider rejected relation"),
            )

        relation_type = data.get("relation_type")
        if relation_type not in _SUPPORTED_RELATION_TYPES:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message=f"unsupported relation_type from provider: {relation_type}",
            )

        source_claim_id = str(data.get("source_claim_id") or candidate.left_claim_id)
        target_claim_id = str(data.get("target_claim_id") or candidate.right_claim_id)
        allowed_ids = {candidate.left_claim_id, candidate.right_claim_id}
        if source_claim_id not in allowed_ids or target_claim_id not in allowed_ids:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="provider returned claim ids outside the candidate pair",
            )
        if (
            source_claim_id == target_claim_id
            and candidate.left_claim_id != candidate.right_claim_id
        ):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message="provider returned identical source/target claim ids",
            )

        confidence_raw = data.get("confidence", 0.0)
        try:
            confidence = float(confidence_raw)
        except (TypeError, ValueError):
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message=f"invalid confidence from provider: {confidence_raw}",
            )
        if not 0.0 <= confidence <= 1.0:
            return _make_outcome(
                candidate,
                status=RelationInferenceStatus.FAILED.value,
                failure_reason=RelationInferenceFailureReason.PARSE_ERROR.value,
                message=f"confidence out of range: {confidence}",
            )

        reason = str(data.get("reason") or "provider proposed relation")
        proposal = RelationInferenceProposal(
            source_claim_id=source_claim_id,
            target_claim_id=target_claim_id,
            relation_type=str(relation_type),
            confidence=confidence,
            reason=reason,
            inferred_by=self._inferred_by,
            evidence_ids=ClaimRelationInferencer._merge_evidence_ids(left_claim, right_claim),
        )
        return _make_outcome(
            candidate,
            status=RelationInferenceStatus.PROPOSED.value,
            proposal=proposal,
        )


def build_stored_relation_explanation(
    *,
    source_content: str,
    target_content: str,
    relation_type: str,
    inferred_by: str,
) -> str:
    source = _trim_content(source_content)
    target = _trim_content(target_content)
    if relation_type == "IMPLIES":
        return f'"{source}" implies "{target}" via the stored {inferred_by} relation.'
    if relation_type == "CONTRADICTS":
        suffix = ""
        if ClaimRelationInferencer._is_contradictory(source_content, target_content):
            suffix = " The pair also shows a negation mismatch."
        return (
            f'"{source}" conflicts with "{target}" via the stored {inferred_by} relation.{suffix}'
        )
    return f'"{source}" is related to "{target}" via the stored {inferred_by} relation.'


def _trim_content(content: str, *, limit: int = 120) -> str:
    if len(content) <= limit:
        return content
    return content[: limit - 3].rstrip() + "..."


def _extract_json_object(content: str) -> str | None:
    match = _JSON_OBJECT_RE.search(content)
    if match is None:
        return None
    return match.group(0)
