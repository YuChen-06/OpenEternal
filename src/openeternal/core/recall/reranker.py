from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from openeternal.utils.time import parse_iso_utc as _parse_utc_iso


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RuleBasedReranker:
    def __init__(
        self,
        *,
        weight_exact_match: float = 0.35,
        weight_confidence: float = 0.45,
        weight_recency: float = 0.20,
        recency_half_life_days: float = 30.0,
    ) -> None:
        self._weight_exact_match = float(weight_exact_match)
        self._weight_confidence = float(weight_confidence)
        self._weight_recency = float(weight_recency)
        self._half_life_days = float(recency_half_life_days)

        total = self._weight_exact_match + self._weight_confidence + self._weight_recency
        if abs(total - 1.0) > 0.01:
            from loguru import logger

            logger.warning(
                "Reranker weights sum to {}, expected 1.0. Normalizing.", total
            )
            self._weight_exact_match /= total
            self._weight_confidence /= total
            self._weight_recency /= total

    @classmethod
    def from_env(cls) -> RuleBasedReranker:
        def _get_float(name: str, default: float) -> float:
            raw = os.getenv(name)
            if raw is None:
                return default
            s = raw.strip()
            if not s:
                return default
            try:
                return float(s)
            except ValueError:
                return default

        return cls(
            weight_exact_match=_get_float(
                "OPENETERNAL_RERANK_WEIGHT_EXACT_MATCH",
                0.35,
            ),
            weight_confidence=_get_float(
                "OPENETERNAL_RERANK_WEIGHT_CONFIDENCE",
                0.45,
            ),
            weight_recency=_get_float(
                "OPENETERNAL_RERANK_WEIGHT_RECENCY",
                0.20,
            ),
            recency_half_life_days=_get_float(
                "OPENETERNAL_RERANK_RECENCY_HALF_LIFE_DAYS",
                30.0,
            ),
        )

    def rerank(self, *, query: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        q = (query or "").strip()
        q_lower = q.lower()
        now = _utc_now()

        out: list[dict[str, Any]] = []
        for item in candidates:
            score = 0.0

            debug: dict[str, Any] = {
                "weights": {
                    "exact_match": self._weight_exact_match,
                    "confidence": self._weight_confidence,
                    "recency": self._weight_recency,
                },
                "recency_half_life_days": self._half_life_days,
                "components": {
                    "exact_match": 0.0,
                    "confidence": 0.0,
                    "recency": 0.0,
                },
                "signals": {},
            }

            content = str(item.get("content") or "")
            entity_key = str(item.get("entity_key") or "")

            if q_lower:
                exact_hits = 0
                if q_lower in content.lower():
                    exact_hits += 1
                if q_lower in entity_key.lower():
                    exact_hits += 1
                debug["signals"]["exact_hits"] = exact_hits
                exact_component = self._weight_exact_match * min(1.0, exact_hits / 2.0)
                debug["components"]["exact_match"] = exact_component
                score += exact_component

            try:
                conf = float(item.get("confidence") or 0.0)
            except (TypeError, ValueError):
                conf = 0.0
            conf = max(0.0, min(1.0, conf))
            debug["signals"]["confidence"] = conf
            conf_component = self._weight_confidence * conf
            debug["components"]["confidence"] = conf_component
            score += conf_component

            created_at_raw = str(item.get("created_at") or "")
            created_at = _parse_utc_iso(created_at_raw)
            debug["signals"]["created_at_raw"] = created_at_raw
            debug["signals"]["created_at_utc"] = (
                created_at.isoformat() if created_at is not None else None
            )
            if created_at is not None and self._half_life_days > 0:
                age_days = (now - created_at).total_seconds() / 86400.0
                age_days = max(0.0, age_days)
                recency = 0.5 ** (age_days / self._half_life_days)
                debug["signals"]["age_days"] = age_days
                debug["signals"]["recency"] = recency
                recency_component = self._weight_recency * recency
                debug["components"]["recency"] = recency_component
                score += recency_component

            enriched = dict(item)
            enriched["_rerank_score"] = float(score)
            enriched["_rerank_debug"] = debug
            out.append(enriched)

        return out
