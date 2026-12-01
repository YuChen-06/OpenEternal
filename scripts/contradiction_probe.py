"""Contradiction probe: sample similar claim pairs and LLM-judge contradictions.

Scans active claims grouped by entity_key, finds pairs with high token
overlap, then invokes an LLM judge to determine if they truly contradict.
Outputs a JSON report with counts and Wilson 95% confidence interval.

Usage:
    uv run python scripts/contradiction_probe.py [--db PATH] [--sample-size N] [--output PATH]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

from openeternal.infrastructure.config import load_llm_config
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import ClaimORM
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Token similarity (mirrors conflict.py logic)
# ---------------------------------------------------------------------------


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    buf = ""
    for ch in text:
        if ch.isascii() and ch.isalpha():
            buf += ch
        else:
            if buf:
                tokens.append(buf)
                buf = ""
            if not ch.isspace():
                tokens.append(ch)
    if buf:
        tokens.append(buf)
    # CJK bigrams
    cjk = [ch for ch in text if "一" <= ch <= "鿿"]
    for i in range(len(cjk) - 1):
        tokens.append(cjk[i] + cjk[i + 1])
    return tokens


def is_similar(content1: str, content2: str, threshold: float = 0.5) -> bool:
    words1 = set(_tokenize(content1.lower()))
    words2 = set(_tokenize(content2.lower()))
    if not words1 or not words2:
        return False
    overlap = len(words1 & words2)
    min_len = min(len(words1), len(words2))
    return overlap / min_len > threshold


# ---------------------------------------------------------------------------
# Wilson confidence interval
# ---------------------------------------------------------------------------


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denom
    spread = z * math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total) / denom
    return (max(0.0, center - spread), min(1.0, center + spread))


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class ClaimPair:
    claim_a_id: str
    claim_a_content: str
    claim_b_id: str
    claim_b_content: str
    entity_key: str
    similarity: float


@dataclass
class Judgement:
    pair: ClaimPair
    is_contradiction: bool
    reasoning: str
    error: str | None = None


@dataclass
class ProbeReport:
    total_active_claims: int
    entity_count: int
    similar_pairs_found: int
    sampled_pairs: int
    judgements: list[Judgement] = field(default_factory=list)
    contradiction_count: int = 0
    contradiction_rate: float = 0.0
    wilson_lower: float = 0.0
    wilson_upper: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["judgements"] = [asdict(j) for j in self.judgements]
        return d


# ---------------------------------------------------------------------------
# Pair sampling
# ---------------------------------------------------------------------------


def _find_similar_pairs(
    claims: list[ClaimORM], max_pairs: int = 200
) -> list[ClaimPair]:
    """Find similar claim pairs grouped by entity_key."""
    from collections import defaultdict

    by_entity: dict[str, list[ClaimORM]] = defaultdict(list)
    for c in claims:
        by_entity[c.entity_key].append(c)

    pairs: list[ClaimPair] = []
    for entity_key, entity_claims in by_entity.items():
        if len(entity_claims) < 2:
            continue
        for i in range(len(entity_claims)):
            for j in range(i + 1, len(entity_claims)):
                a, b = entity_claims[i], entity_claims[j]
                if is_similar(a.content, b.content):
                    words1 = set(_tokenize(a.content.lower()))
                    words2 = set(_tokenize(b.content.lower()))
                    overlap = len(words1 & words2)
                    min_len = min(len(words1), len(words2))
                    sim = overlap / min_len if min_len > 0 else 0.0
                    pairs.append(
                        ClaimPair(
                            claim_a_id=a.id,
                            claim_a_content=a.content,
                            claim_b_id=b.id,
                            claim_b_content=b.content,
                            entity_key=entity_key,
                            similarity=round(sim, 3),
                        )
                    )

    # Sort by similarity descending, take top max_pairs
    pairs.sort(key=lambda p: p.similarity, reverse=True)
    return pairs[:max_pairs]


# ---------------------------------------------------------------------------
# LLM judge
# ---------------------------------------------------------------------------

_JUDGE_PROMPT = (
    "You are a contradiction detection judge. "
    "Given two claims about the same entity, determine if they contradict.\n\n"
    "Claim A: {claim_a}\n"
    "Claim B: {claim_b}\n\n"
    "Answer in JSON format:\n"
    '{{"is_contradiction": true/false, "reasoning": "brief explanation"}}\n\n'
    "Only answer true if the claims cannot both be true simultaneously. "
    "Similar claims that reinforce each other are NOT contradictions."
)


async def _judge_pair(
    gateway: LLMGateway, pair: ClaimPair
) -> Judgement:
    prompt = _JUDGE_PROMPT.format(
        claim_a=pair.claim_a_content, claim_b=pair.claim_b_content
    )
    try:
        response = await gateway.generate(prompt)
        raw = response.content.strip()
        # Try to parse JSON from response
        # Handle markdown code blocks
        if "```" in raw:
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        result = json.loads(raw)
        return Judgement(
            pair=pair,
            is_contradiction=bool(result.get("is_contradiction", False)),
            reasoning=str(result.get("reasoning", "")),
        )
    except Exception as exc:
        return Judgement(
            pair=pair,
            is_contradiction=False,
            reasoning="",
            error=str(exc),
        )


async def _run_judgements(
    gateway: LLMGateway, pairs: list[ClaimPair]
) -> list[Judgement]:
    # Sequential to avoid rate limits
    results: list[Judgement] = []
    for pair in pairs:
        result = await _judge_pair(gateway, pair)
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Contradiction probe")
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="Database path (default: canonical)",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=50,
        help="Max pairs to LLM-judge (default: 50)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output JSON path (default: stdout)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    db_path = args.db or str(ROOT / ".openeternal" / "db" / "openeternal.db")

    session = open_session(db_path)
    try:
        claim_store = ClaimStore(session)
        active_claims = claim_store.search(state="active", limit=10000)
    finally:
        session.close()

    # Group by entity
    entity_keys = {c.entity_key for c in active_claims}

    similar_pairs = _find_similar_pairs(active_claims, max_pairs=args.sample_size * 3)

    sampled = similar_pairs[: args.sample_size]

    report = ProbeReport(
        total_active_claims=len(active_claims),
        entity_count=len(entity_keys),
        similar_pairs_found=len(similar_pairs),
        sampled_pairs=len(sampled),
    )

    if not sampled:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 0

    # LLM judge
    cfg = load_llm_config()
    provider = LLMProvider(cfg.provider)
    gateway = LLMGateway(
        provider,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        model=cfg.model,
    )

    judgements = asyncio.run(_run_judgements(gateway, sampled))
    report.judgements = judgements
    report.contradiction_count = sum(1 for j in judgements if j.is_contradiction)
    report.contradiction_rate = (
        report.contradiction_count / len(judgements) if judgements else 0.0
    )
    lo, hi = wilson_ci(report.contradiction_count, len(judgements))
    report.wilson_lower = round(lo, 4)
    report.wilson_upper = round(hi, 4)

    output = json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"Report written to {args.output}")
    else:
        print(output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
