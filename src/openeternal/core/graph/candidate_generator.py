"""Rule-based candidate pair generation for claim relations."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import combinations
from typing import Protocol

from loguru import logger

from openeternal.core.memory.negation import is_type_compatible as _is_type_compatible
from openeternal.utils.time import parse_iso_utc as _parse_iso_utc

MAX_GROUP_SIZE = 100  # Max claims per entity group for candidate generation

_WORD_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{1,}")
_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "have",
    "about",
    "into",
    "your",
    "我",
    "你",
    "他",
    "她",
    "它",
}
_MIN_UTC = datetime.min.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class ClaimRelationCandidate:
    """A stable, unordered claim pair that is worth relation inference."""

    left_claim_id: str
    right_claim_id: str
    entity_key: str
    shared_tokens: tuple[str, ...]
    left_claim_type: str
    right_claim_type: str
    left_entity_key: str = ""
    right_entity_key: str = ""


class ClaimCandidateLike(Protocol):
    """Minimal claim shape required for deterministic graph candidate generation."""

    @property
    def id(self) -> str: ...

    @property
    def claim_type(self) -> str: ...

    @property
    def entity_key(self) -> str: ...

    @property
    def content(self) -> str: ...

    @property
    def created_at(self) -> str: ...


class ClaimRelationCandidateGenerator:
    """Generate relation candidates using deterministic MVP heuristics."""

    def __init__(self, *, lookback_days: int = 30, min_shared_tokens: int = 3) -> None:
        if lookback_days < 0:
            raise ValueError("lookback_days must be >= 0")
        if min_shared_tokens < 1:
            raise ValueError("min_shared_tokens must be >= 1")
        self._lookback_days = lookback_days
        self._min_shared_tokens = min_shared_tokens

    def generate(self, claims: Sequence[ClaimCandidateLike]) -> list[ClaimRelationCandidate]:
        grouped: dict[str, list[ClaimCandidateLike]] = {}
        for claim in claims:
            scope_key = claim_candidate_scope_key(claim.claim_type, claim.entity_key)
            if not scope_key:
                continue
            grouped.setdefault(scope_key, []).append(claim)

        candidates: list[ClaimRelationCandidate] = []
        seen_pairs: set[tuple[str, str]] = set()

        for entity_key in sorted(grouped):
            group = grouped[entity_key]
            if len(group) > MAX_GROUP_SIZE:
                logger.warning(
                    "Skipping group {} with {} claims (exceeds limit)",
                    entity_key,
                    len(group),
                )
                continue

            ordered_claims = sorted(
                group,
                key=lambda claim: (_parse_iso_utc(claim.created_at) or _MIN_UTC, claim.id),
            )
            for left, right in combinations(ordered_claims, 2):
                if not _is_type_compatible(left.claim_type, right.claim_type):
                    continue
                if not self._is_within_time_window(left.created_at, right.created_at):
                    continue

                shared_tokens = self._shared_tokens(left.content, right.content)
                if len(shared_tokens) < self._min_shared_tokens:
                    continue

                pair_key = (left.id, right.id)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                candidates.append(
                    ClaimRelationCandidate(
                        left_claim_id=left.id,
                        right_claim_id=right.id,
                        entity_key=entity_key,
                        shared_tokens=shared_tokens,
                        left_claim_type=left.claim_type,
                        right_claim_type=right.claim_type,
                        left_entity_key=left.entity_key,
                        right_entity_key=right.entity_key,
                    )
                )

        return candidates

    def _is_within_time_window(self, left_created_at: str, right_created_at: str) -> bool:
        if self._lookback_days == 0:
            return True

        left_dt = _parse_iso_utc(left_created_at)
        right_dt = _parse_iso_utc(right_created_at)
        if left_dt is None or right_dt is None:
            return False

        return abs(left_dt - right_dt) <= timedelta(days=self._lookback_days)

    def _shared_tokens(self, left_content: str, right_content: str) -> tuple[str, ...]:
        left_tokens = _tokenize(left_content)
        right_tokens = _tokenize(right_content)
        return tuple(sorted(left_tokens & right_tokens))


def _tokenize(content: str) -> set[str]:
    tokens = {match.group(0).lower() for match in _WORD_RE.finditer(content)}
    return {token for token in tokens if token not in _STOPWORDS}


def claim_candidate_scope_key(claim_type: str, entity_key: str) -> str:
    normalized_claim_type = str(claim_type or "").strip()
    normalized_entity_key = str(entity_key or "").strip()
    if not normalized_entity_key:
        return ""
    if normalized_claim_type != "relation":
        return normalized_entity_key

    prefix = "user.relation."
    if not normalized_entity_key.startswith(prefix):
        return normalized_entity_key

    suffix = normalized_entity_key.removeprefix(prefix)
    if "." not in suffix:
        return normalized_entity_key

    base_scope, _, _ = suffix.rpartition(".")
    return f"{prefix}{base_scope}" if base_scope else normalized_entity_key
