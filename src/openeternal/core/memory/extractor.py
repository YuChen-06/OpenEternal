"""Memory Extractor - 从 Evidence 抽取结构化 Claim

参考文档：
- plan-mvp-memory-extraction.md
- plan-loop-optimizations.md:180-220
- plan-hallucination-prevention.md
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from loguru import logger

from openeternal.core.evidence.bitmap_filter import filter_evidence
from openeternal.core.evidence.model import Evidence
from openeternal.core.evidence.scorer import EvidenceScore, EvidenceScorer
from openeternal.core.memory.model import Claim, ClaimState, ClaimType, get_confidence_tier
from openeternal.core.protocols import LLMGatewayLike, LLMResponseCacheLike
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso

# 抽取 prompt 模板
EXTRACTION_PROMPT_TEMPLATE = """\
You are a memory extraction assistant.
Your task is to extract structured claims
from the given evidence.

## Evidence
Type: {evidence_type}
Source: {evidence_source}
Content: {evidence_content}
Metadata: {evidence_metadata}

## Instructions
1. Extract one or more claims about the user from this evidence.
2. Each claim must have:
   - claim_type: one of [event, preference, boundary, opinion, identity, relation]
   - entity_key:
     - use dot-notation for general user claims (e.g., "user.location.home", "user.food.preference")
     - use "person:<slug>" for person-scoped claims (e.g., "person:alice", "person:mother")
     - do NOT use "person.<slug>"
   - content: the claim content in natural language
   - confidence: your confidence level (0.0-1.0)
   - evidence_span: optional span reference if applicable

## Output Format
Return a JSON array of claims. Example:
```json
[
  {{
    "claim_type": "preference",
    "entity_key": "user.food.preference",
    "content": "User prefers Italian cuisine",
    "confidence": 0.85
  }},
  {{
    "claim_type": "relation",
    "entity_key": "person:alice",
    "content": "Alice is a colleague the user works with regularly",
    "confidence": 0.8
  }}
]
```

If no claims can be extracted, return an empty array: []

Output ONLY the JSON array, no other text."""

PERSON_TARGETED_EXTRACTION_PROMPT_TEMPLATE = """\
You are a memory extraction assistant.
Your task is to extract structured claims
from the given evidence.

## Evidence
Type: {evidence_type}
Source: {evidence_source}
Content: {evidence_content}
Metadata: {evidence_metadata}

## Instructions
1. Extract one or more grounded claims from this evidence.
2. Read the evidence metadata carefully.
   - If metadata contains a `people` list with canonical
     `person:*` ids, those are the primary person
     bindings for this evidence.
   - Prefer claims scoped to those bound `person:*` ids when the evidence is clearly about them.
   - Do NOT rewrite a clearly person-bound fact into a generic `user.*` claim.
   - Only emit `user.*` claims when the evidence is
     explicitly about the user in first person or
     clearly describes the user's own stable fact,
     preference, boundary, opinion, identity,
     or relation.
3. Each claim must have:
   - claim_type: one of [event, preference, boundary, opinion, identity, relation]
   - entity_key:
     - use dot-notation for general user claims (e.g., "user.location.home", "user.food.preference")
     - use "person:<slug>" for person-scoped claims (e.g., "person:alice", "person:mother")
     - when metadata already gives a canonical
       `person:*` id, reuse that canonical id
       instead of inventing a new slug
     - do NOT use "person.<slug>"
   - content: the claim content in natural language
   - confidence: your confidence level (0.0-1.0)
   - evidence_span: optional span reference if applicable
4. If the evidence is ambiguous about which bound
   person a claim belongs to, prefer returning fewer
   claims instead of guessing.

## Output Format
Return a JSON array of claims. Example:
```json
[
  {{
    "claim_type": "identity",
    "entity_key": "person:alice",
    "content": "Alice is preparing graduate school applications",
    "confidence": 0.86
  }},
  {{
    "claim_type": "preference",
    "entity_key": "user.food.preference",
    "content": "User prefers Italian cuisine",
    "confidence": 0.85
  }}
]
```

If no claims can be extracted, return an empty array: []

Output ONLY the JSON array, no other text."""

PromptProfile = Literal["current", "person_targeted"]
SUPPORTED_PROMPT_PROFILES: tuple[PromptProfile, ...] = ("current", "person_targeted")
PROMPT_CONTENT_CHAR_LIMIT = 2000
PROMPT_METADATA_CHAR_LIMIT = 1000
PROMPT_CONTEXT_CHAR_LIMIT = 1500  # max chars for sliding window context

# ---------------------------------------------------------------------------
# System/User separated prompts (for provider-level prompt caching)
# ---------------------------------------------------------------------------

_EXTRACTION_SYSTEM_PROMPT = """\
You are a memory extraction assistant.
Your task is to extract structured claims
from the given evidence.

## Claim Schema
Each claim must have:
- claim_type: one of
  [event, preference, boundary, opinion, identity, relation]
- entity_key:
  - use dot-notation for general user claims
    (e.g., "user.location.home", "user.food.preference")
  - use "person:<slug>" for person-scoped claims
    (e.g., "person:alice", "person:mother")
  - do NOT use "person.<slug>"
- content: the claim content in natural language
- confidence: your confidence level (0.0-1.0)
- evidence_span: optional span reference if applicable

## Output Format
Return a JSON array of claims.
If no claims can be extracted, return an empty array: []
Output ONLY the JSON array, no other text."""

_PERSON_TARGETED_SYSTEM_PROMPT = """\
You are a memory extraction assistant.
Your task is to extract structured claims
from the given evidence.

## Claim Schema
Each claim must have:
- claim_type: one of
  [event, preference, boundary, opinion, identity, relation]
- entity_key:
  - use dot-notation for general user claims
    (e.g., "user.location.home", "user.food.preference")
  - use "person:<slug>" for person-scoped claims
    (e.g., "person:alice", "person:mother")
  - when metadata already gives a canonical `person:*` id,
    reuse that canonical id instead of inventing a new slug
  - do NOT use "person.<slug>"
- content: the claim content in natural language
- confidence: your confidence level (0.0-1.0)
- evidence_span: optional span reference if applicable

## Person-Binding Rules
1. Read the evidence metadata carefully.
   - If metadata contains a `people` list with canonical
     `person:*` ids, those are the primary person bindings.
   - Prefer claims scoped to those bound `person:*` ids
     when the evidence is clearly about them.
   - Do NOT rewrite a clearly person-bound fact into
     a generic `user.*` claim.
   - Only emit `user.*` claims when the evidence is
     explicitly about the user in first person.
2. If the evidence is ambiguous about which bound person
   a claim belongs to, prefer returning fewer claims
   instead of guessing.

## Output Format
Return a JSON array of claims.
If no claims can be extracted, return an empty array: []
Output ONLY the JSON array, no other text."""

_EXTRACTION_USER_TEMPLATE = """\
## Evidence
Type: {evidence_type}
Source: {evidence_source}
{context_section}Content: {evidence_content}
Metadata: {evidence_metadata}"""


@dataclass
class ExtractionResult:
    """抽取结果"""

    claims: list[Claim]
    raw_response: str
    parse_errors: list[str]


class MemoryExtractor:
    """记忆抽取器

    从 Evidence 抽取结构化 Claim，遵循 Evidence-First 原则。
    支持 system/user prompt 分离 (provider-level cache) 和 sliding window 上下文。
    """

    def __init__(
        self,
        gateway: LLMGatewayLike,
        *,
        default_confidence: float = 0.7,
        min_confidence: float = 0.6,
        prompt_profile: PromptProfile = "current",
        cache: LLMResponseCacheLike | None = None,
        scorer: EvidenceScorer | None = None,
        max_concurrency: int = 5,
        use_system_prompt: bool = True,
    ) -> None:
        if prompt_profile not in SUPPORTED_PROMPT_PROFILES:
            supported = ", ".join(SUPPORTED_PROMPT_PROFILES)
            raise ValueError(
                f"Unsupported prompt_profile: {prompt_profile}. Expected one of: {supported}"
            )
        self._gateway = gateway
        self._default_confidence = default_confidence
        self._min_confidence = min_confidence
        self._prompt_profile = prompt_profile
        self._cache = cache
        self._scorer = scorer
        self._max_concurrency = max_concurrency
        self._use_system_prompt = use_system_prompt

    async def extract(
        self,
        evidence: Evidence,
        *,
        context_messages: list[dict[str, str]] | None = None,
    ) -> ExtractionResult:
        """从单个 Evidence 抽取 Claim

        Args:
            evidence: Evidence 对象
            context_messages: 可选的 sliding window 上下文消息列表
                每个 dict 含 "sender" 和 "content" 键

        Returns:
            ExtractionResult 包含抽取的 Claim 列表
        """
        system_prompt, user_prompt = self._build_prompt(
            evidence,
            context_messages=context_messages,
        )

        # Cache key includes both system and user parts
        cache_key = f"{system_prompt}\n---\n{user_prompt}" if system_prompt else user_prompt

        # Check cache first
        if self._cache is not None:
            cached = self._cache.get(cache_key)
            if cached is not None:
                claims, parse_errors = self._parse_response(cached, evidence)
                return ExtractionResult(
                    claims=claims,
                    raw_response=cached,
                    parse_errors=parse_errors,
                )

        try:
            response = await self._gateway.generate(
                user_prompt,
                system=system_prompt if system_prompt else None,
            )
            # Store in cache on success
            if self._cache is not None:
                self._cache.put(cache_key, response.content)
            claims, parse_errors = self._parse_response(response.content, evidence)
            return ExtractionResult(
                claims=claims,
                raw_response=response.content,
                parse_errors=parse_errors,
            )
        except Exception as e:
            err = str(e).strip() or repr(e)
            logger.warning("Extraction parse failed for evidence %s: %s", evidence.id, err)
            return ExtractionResult(
                claims=[],
                raw_response="",
                parse_errors=[f"LLM call failed: {type(e).__name__}: {err}"],
            )

    async def extract_many(
        self,
        evidences: list[Evidence],
        *,
        min_score: float = 0.0,
        on_progress: Callable[[int, int], None] | None = None,
        context_map: dict[str, list[dict[str, str]]] | None = None,
        type_filter: str | None = None,
        source_filter: str | None = None,
        since: str | None = None,
    ) -> tuple[list[ExtractionResult], list[EvidenceScore]]:
        """批量抽取 Claim

        Args:
            evidences: 待抽取的 Evidence 列表
            min_score: 最低分数阈值（需同时设置 scorer）
            on_progress: 可选进度回调 (completed, total)
            context_map: 可选的 evidence_id -> context_messages 映射
            type_filter: Bitmap pre-filter: only process this evidence type.
            source_filter: Bitmap pre-filter: only process this source.
            since: Bitmap pre-filter: only process evidence captured_at >= since.

        Returns:
            (抽取结果列表, 评分结果列表)
        """
        scores: list[EvidenceScore] = []

        # Bitmap pre-filter: cheap set-based reduction before scoring / LLM
        if type_filter is not None or source_filter is not None or since is not None:
            evidences = filter_evidence(
                evidences,
                type_filter=type_filter,
                source_filter=source_filter,
                since=since,
            )

        # 预筛选：使用 scorer 过滤低质量 evidence
        if self._scorer is not None:
            scores, extractable = self._scorer.score_many(evidences, min_score=min_score)
        else:
            extractable = evidences

        # 并发控制
        semaphore = asyncio.Semaphore(self._max_concurrency)
        total = len(extractable)
        completed = 0

        async def _extract_with_progress(ev: Evidence) -> ExtractionResult:
            nonlocal completed
            ctx = context_map.get(ev.id) if context_map else None
            async with semaphore:
                result = await self.extract(ev, context_messages=ctx)
                completed += 1
                if on_progress:
                    on_progress(completed, total)
                return result

        tasks = [_extract_with_progress(ev) for ev in extractable]
        results = await asyncio.gather(*tasks)
        return list(results), scores

    def _build_prompt(
        self,
        evidence: Evidence,
        *,
        context_messages: list[dict[str, str]] | None = None,
    ) -> tuple[str, str]:
        """构建抽取 prompt，返回 (system_prompt, user_prompt) 元组。

        当 use_system_prompt=True 时，system_prompt 包含静态指令（cacheable prefix），
        user_prompt 仅包含 evidence 数据。否则 system_prompt 为空，
        user_prompt 包含完整的旧格式 prompt。
        """
        metadata_str = _serialize_metadata_for_prompt(
            evidence.metadata_json,
            prompt_profile=self._prompt_profile,
        )
        content = evidence.content or "(no text content - media file)"

        # Build context section if context_messages provided
        context_section = ""
        if context_messages:
            ctx_lines: list[str] = []
            for msg in context_messages:
                sender = msg.get("sender", "?")
                msg_content = msg.get("content", "")
                ctx_lines.append(f"  [{sender}]: {msg_content}")
            if ctx_lines:
                ctx_text = "\n".join(ctx_lines)[:PROMPT_CONTEXT_CHAR_LIMIT]
                context_section = f"## Context (surrounding messages)\n{ctx_text}\n\n"

        if self._use_system_prompt:
            # System/user split: system has instructions, user has data
            if self._prompt_profile == "person_targeted":
                system_prompt = _PERSON_TARGETED_SYSTEM_PROMPT
            else:
                system_prompt = _EXTRACTION_SYSTEM_PROMPT

            user_prompt = _EXTRACTION_USER_TEMPLATE.format(
                evidence_type=evidence.type,
                evidence_source=evidence.source,
                context_section=context_section,
                evidence_content=content[:PROMPT_CONTENT_CHAR_LIMIT],
                evidence_metadata=metadata_str,
            )
            return system_prompt, user_prompt
        else:
            # Legacy mode: everything in one user prompt
            if context_section:
                logger.warning(
                    "context_messages provided but use_system_prompt=False; "
                    "context will be ignored in legacy prompt mode"
                )
            prompt_template = (
                EXTRACTION_PROMPT_TEMPLATE
                if self._prompt_profile == "current"
                else PERSON_TARGETED_EXTRACTION_PROMPT_TEMPLATE
            )
            full_prompt = prompt_template.format(
                evidence_type=evidence.type,
                evidence_source=evidence.source,
                evidence_content=content[:PROMPT_CONTENT_CHAR_LIMIT],
                evidence_metadata=metadata_str,
            )
            return "", full_prompt

    def _parse_response(self, response: str, evidence: Evidence) -> tuple[list[Claim], list[str]]:
        """解析 LLM 响应，生成 Claim 列表"""
        claims: list[Claim] = []
        errors: list[str] = []

        # Note: This regex is greedy and may match across multiple JSON objects
        # if the LLM response contains explanatory text with brackets.
        # The current implementation handles this by attempting JSON parse
        # and falling back to a more restrictive regex if parsing fails.
        json_match = re.search(r"\[[\s\S]*\]", response)
        if not json_match:
            errors.append("No JSON array found in response")
            return claims, errors

        try:
            data = json.loads(json_match.group())
        except json.JSONDecodeError as e:
            # Try a more restrictive non-greedy regex as fallback
            alt_match = re.search(r"\[[\s\S]*?\]", response)
            if alt_match:
                try:
                    data = json.loads(alt_match.group())
                except json.JSONDecodeError:
                    logger.warning("JSON parse failed for both greedy and non-greedy patterns")
                    return claims, [f"JSON parse error: {e}"]
            else:
                logger.warning("No JSON array found in response")
                return claims, [f"JSON parse error: {e}"]

        if not isinstance(data, list):
            errors.append("Response is not a JSON array")
            return claims, errors

        for i, item in enumerate(data):
            if not isinstance(item, dict):
                errors.append(f"Item {i} is not an object")
                continue

            try:
                claim = self._create_claim(item, evidence)
                claims.append(claim)
            except ValueError as e:
                errors.append(f"Item {i} validation error: {e}")

        return claims, errors

    def _create_claim(self, data: dict[str, Any], evidence: Evidence) -> Claim:
        """从解析的数据创建 Claim"""
        claim_type = data.get("claim_type", "event")
        raw_entity_key = data.get("entity_key", "")
        content = data.get("content", "")
        confidence = float(data.get("confidence", self._default_confidence))

        # 置信度过滤：低于阈值的 claim 不返回
        if confidence < self._min_confidence:
            raise ValueError(
                f"confidence {confidence:.2f} below min_confidence {self._min_confidence:.2f}"
            )

        entity_key, entity_key_normalized_from = _normalize_entity_key(raw_entity_key)

        # Canonicalize person entity_key against evidence metadata
        entity_key, canonicalized_from = _canonicalize_person_entity_key(
            entity_key,
            evidence,
        )
        if canonicalized_from is not None and entity_key_normalized_from is None:
            entity_key_normalized_from = canonicalized_from

        # 验证必填字段
        if not entity_key:
            raise ValueError("entity_key is required")
        if not content:
            raise ValueError("content is required")

        # 验证 claim_type
        valid_types = {t.value for t in ClaimType}
        if claim_type not in valid_types:
            claim_type = "event"  # 默认类型

        # 根据置信度层级决定初始状态
        tier = get_confidence_tier(claim_type, confidence)
        state = ClaimState.ACTIVE.value if tier == "PASS" else ClaimState.FLAGGED.value

        # 解析可选 span 信息
        span_start: int | None = None
        span_end: int | None = None

        # 支持多种 span 格式: {"start": N, "end": M} 或 {"span_start": N, "span_end": M}
        evidence_span = data.get("evidence_span")
        if isinstance(evidence_span, dict):
            span_start = evidence_span.get("start") or evidence_span.get("span_start")
            span_end = evidence_span.get("end") or evidence_span.get("span_end")
        elif "span_start" in data or "span_end" in data:
            span_start = data.get("span_start")
            span_end = data.get("span_end")

        meta: dict[str, Any] = {"extraction_tier": tier, "source_type": evidence.type}
        if entity_key_normalized_from is not None:
            meta["entity_key_normalized_from"] = entity_key_normalized_from
        if span_start is not None:
            meta["span_start"] = span_start
        if span_end is not None:
            meta["span_end"] = span_end

        return Claim(
            id=self._generate_claim_id(),
            claim_type=claim_type,
            entity_key=entity_key,
            content=content,
            confidence=confidence,
            evidence_ids=(evidence.id,),  # Evidence-First: 绑定源 Evidence
            state=state,
            created_at=utc_now_iso(),
            superseded_by=None,
            metadata_json=meta,
        )

    def _generate_claim_id(self) -> str:
        """生成 Claim ID（UUID v7）"""
        from openeternal.core.evidence.factory import generate_evidence_id

        return generate_evidence_id()


def _normalize_entity_key(entity_key: Any) -> tuple[str, str | None]:
    original = str(entity_key or "")
    normalized = original.strip()

    if normalized.startswith("person."):
        suffix = normalized.removeprefix("person.").strip()
        if suffix:
            normalized = f"person:{suffix}"

    if normalized != original:
        return normalized, original
    return normalized, None


def _canonicalize_person_entity_key(
    entity_key: str,
    evidence: Evidence,
) -> tuple[str, str | None]:
    """Rewrite LLM-invented person slugs to canonical keys from evidence metadata.

    If the evidence metadata has a ``people`` list with canonical ``person:*`` keys
    and the entity_key is a person key that doesn't match any of them, rewrite to
    the first canonical key.  Returns ``(entity_key, original_if_rewritten)``.
    """
    if not entity_key.startswith("person:"):
        return entity_key, None

    metadata = evidence.metadata_json
    if not isinstance(metadata, dict):
        return entity_key, None

    canonical_people = metadata.get("people")
    if not isinstance(canonical_people, list) or not canonical_people:
        return entity_key, None

    canonical_keys = [p for p in canonical_people if isinstance(p, str) and p.startswith("person:")]
    if not canonical_keys:
        return entity_key, None

    if entity_key in canonical_keys:
        return entity_key, None

    # LLM invented a slug; rewrite to canonical key
    return canonical_keys[0], entity_key


def _serialize_metadata_for_prompt(
    metadata: Any,
    *,
    prompt_profile: PromptProfile,
) -> str:
    rendered = json_dumps(metadata, indent=2)
    if len(rendered) <= PROMPT_METADATA_CHAR_LIMIT:
        return rendered
    if prompt_profile != "person_targeted" or not isinstance(metadata, dict):
        return rendered[:PROMPT_METADATA_CHAR_LIMIT]

    prioritized: dict[str, Any] = {}
    for key in ("people", "sender", "is_self"):
        if key in metadata:
            prioritized[key] = metadata[key]

    remaining_keys = [key for key in sorted(metadata.keys()) if key not in prioritized]
    for key in remaining_keys:
        candidate = {**prioritized, key: metadata[key]}
        candidate_rendered = json_dumps(candidate, indent=2)
        if len(candidate_rendered) > PROMPT_METADATA_CHAR_LIMIT:
            break
        prioritized[key] = metadata[key]

    truncated_keys = [key for key in remaining_keys if key not in prioritized]
    if truncated_keys:
        prioritized["_truncated_keys"] = truncated_keys

    return json_dumps(prioritized, indent=2)[:PROMPT_METADATA_CHAR_LIMIT]
