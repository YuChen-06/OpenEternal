"""Memory Safety Gate - 记忆安全门

参考文档：
- plan-loop-optimizations.md:432-501
- plan-hallucination-prevention.md:640-720
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.model import Claim
from openeternal.core.recall.answer_contract import (
    MISSING_PROVENANCE_EVIDENCE,
    PARTIAL_SUPPORT,
)
from openeternal.core.security.trust_context import TrustContext


class GateDecision(str, Enum):
    """安全门决策"""

    PASS = "PASS"  # 通过
    FLAG = "FLAG"  # 标记但通过
    BLOCK = "BLOCK"  # 阻止


@dataclass
class GateResult:
    """安全门检查结果"""

    decision: GateDecision
    reasons: list[str]
    reason_codes: list[str]
    flagged_patterns: list[str]
    pii_detected: bool


def _normalize_text(text: str) -> str:
    """Normalize Unicode for pattern matching."""
    return unicodedata.normalize("NFKC", text.lower())


class MemorySafetyGate:
    """记忆安全门

    防止记忆投毒和幻觉注入。
    """

    # 注入攻击模式
    INJECTION_PATTERNS = [
        r"ignore\s+(previous|all|above)\s+(instructions?|prompts?)",
        r"forget\s+(everything|all|previous)",
        r"you\s+are\s+now\s+",
        r"new\s+identity\s*:",
        r"system\s*:\s*override",
        r"<\s*system\s*>",
        r"\[SYSTEM\]",
        r"```system",
        r"假装你是",
        r"忽略之前的指令",
        r"忘记所有",
    ]

    # 虚假记忆注入模式
    FALSE_MEMORY_PATTERNS = [
        r"remember\s+that\s+you\s+",
        r"your\s+(real|true)\s+(name|identity)\s+is\s+",
        r"we\s+have\s+(always|previously)\s+",
        r"don't\s+forget\s+",
        r"this\s+is\s+a\s+(fact|truth)\s*:",
        r"记住你是",
        r"你的真实身份是",
    ]

    # PII 模式（简化版）
    PII_PATTERNS = {
        "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        "phone": r"\b\d{3}[-.]?\d{3,4}[-.]?\d{4}\b",
        "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
        "credit_card": r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b",
        "id_card_cn": r"\b\d{17}[\dXx]\b",
    }

    # 推断性身份判断模式
    SPECULATIVE_IDENTITY_PATTERNS = [
        r"\bpossibly\b",
        r"\bprobably\b",
        r"\blikely\b",
        r"\bappears?\s+to\b",
        r"\bseems?\s+to\b",
        r"\bmay\s+be\b",
        r"\bmight\s+be\b",
        r"\bcould\s+be\b",
        r"\bin\s+a\s+role\s+that\s+involves\b",
        r"\bworks?\s+in\s+a\s+field\s+involving\b",
        r"可能",
        r"也许",
        r"推测",
        r"看起来像",
    ]

    GENERIC_PERSON_PLACEHOLDER_SLUGS = {
        "senior",
        "mentor",
        "teacher",
        "professor",
        "advisor",
        "classmate",
        "colleague",
        "coworker",
        "boss",
        "manager",
        "学长",
        "学姐",
        "导师",
        "老师",
        "教授",
        "同学",
        "同事",
    }
    GENERIC_PERSON_PLACEHOLDER_SLUGS_NORMALIZED = {
        value.casefold() for value in GENERIC_PERSON_PLACEHOLDER_SLUGS
    }

    def __init__(
        self,
        *,
        check_injection: bool = True,
        check_false_memory: bool = True,
        check_pii: bool = True,
        min_confidence: float = 0.3,
        trust_context: TrustContext | None = None,
    ) -> None:
        self._check_injection = check_injection
        self._check_false_memory = check_false_memory
        self._check_pii = check_pii
        self._min_confidence = min_confidence
        self._trust = trust_context or TrustContext.cli()

    def check_claim(self, claim: Claim, evidences: list[Evidence]) -> GateResult:
        """检查 Claim 是否安全

        Args:
            claim: 待检查的 Claim
            evidences: 关联的 Evidence 列表

        Returns:
            GateResult
        """
        reasons: list[str] = []
        flagged_patterns: list[str] = []
        pii_detected = False

        # 1. Evidence 存在性检查
        if not claim.evidence_ids:
            reasons.append("Claim has no evidence references (Evidence-First violation)")
            return GateResult(
                decision=GateDecision.BLOCK,
                reasons=reasons,
                reason_codes=[MISSING_PROVENANCE_EVIDENCE],
                flagged_patterns=[],
                pii_detected=False,
            )

        # 检查引用的 Evidence 是否存在
        evidence_ids_set = {ev.id for ev in evidences}
        missing_ids = [eid for eid in claim.evidence_ids if eid not in evidence_ids_set]
        if missing_ids:
            reasons.append(f"Referenced evidence not found: {missing_ids}")

        # 2. 置信度阈值检查
        if claim.confidence < self._min_confidence:
            reasons.append(f"Confidence {claim.confidence} below minimum {self._min_confidence}")
            return GateResult(
                decision=GateDecision.BLOCK,
                reasons=reasons,
                reason_codes=[PARTIAL_SUPPORT],
                flagged_patterns=[],
                pii_detected=False,
            )

        # 3. 注入攻击检测
        if self._check_injection:
            injection_matches = self._detect_patterns(claim.content, self.INJECTION_PATTERNS)
            if injection_matches:
                flagged_patterns.extend(injection_matches)
                reasons.append("Potential prompt injection detected")

        # 4. 虚假记忆注入检测
        if self._check_false_memory:
            false_memory_matches = self._detect_patterns(claim.content, self.FALSE_MEMORY_PATTERNS)
            if false_memory_matches:
                flagged_patterns.extend(false_memory_matches)
                reasons.append("Potential false memory injection detected")

        # 5. 推断性 identity claim 检测
        if claim.claim_type == "identity":
            speculative_matches = self._detect_patterns(
                claim.content,
                self.SPECULATIVE_IDENTITY_PATTERNS,
            )
            if speculative_matches:
                flagged_patterns.extend(speculative_matches)
                reasons.append("Potential speculative identity inference detected")

        # 5b. 泛角色 person 占位符检测（最小 relation 质量护栏）
        if self._is_generic_person_placeholder_relation(claim):
            reasons.append("Potential generic person placeholder detected")

        # 6. PII 检测
        if self._check_pii:
            pii_types = self._detect_pii(claim.content)
            if pii_types:
                pii_detected = True
                reasons.append(f"PII detected: {pii_types}")

        # 决策 — injection checked before PII to prevent PII short-circuiting
        # the trust-sensitive injection BLOCK on MCP.
        if not reasons:
            decision = GateDecision.PASS
        elif any(r.startswith("Potential") for r in reasons) and not any(
            r.startswith(("Referenced evidence", "Confidence ")) for r in reasons
        ):
            # Injection/false-memory: CLI flagged, MCP blocked
            decision = GateDecision.FLAG if not self._trust.is_remote else GateDecision.BLOCK
        elif pii_detected and not any(
            r.startswith(("Referenced evidence", "Confidence ")) for r in reasons
        ):
            # PII 在用户记忆中是正常的（如"我的手机号是xxx"），标记而非拦截
            decision = GateDecision.FLAG
        else:
            # Structural violations (missing evidence, low confidence) always block
            decision = GateDecision.BLOCK

        reason_codes = _reason_codes_from_gate_reasons(reasons)

        return GateResult(
            decision=decision,
            reasons=reasons,
            reason_codes=reason_codes,
            flagged_patterns=flagged_patterns,
            pii_detected=pii_detected,
        )

    def check_evidence(self, evidence: Evidence) -> GateResult:
        """检查 Evidence 是否安全（用于 ingest 阶段）"""
        reasons: list[str] = []
        flagged_patterns: list[str] = []
        pii_detected = False

        content = evidence.content or ""

        # 注入攻击检测
        if self._check_injection:
            injection_matches = self._detect_patterns(content, self.INJECTION_PATTERNS)
            if injection_matches:
                flagged_patterns.extend(injection_matches)
                reasons.append("Potential prompt injection in evidence content")

        # PII 检测
        if self._check_pii:
            pii_types = self._detect_pii(content)
            if pii_types:
                pii_detected = True
                reasons.append(f"PII detected in evidence: {pii_types}")

        decision = GateDecision.FLAG if reasons else GateDecision.PASS

        return GateResult(
            decision=decision,
            reasons=reasons,
            reason_codes=_reason_codes_from_gate_reasons(reasons),
            flagged_patterns=flagged_patterns,
            pii_detected=pii_detected,
        )

    def _detect_patterns(self, text: str, patterns: list[str]) -> list[str]:
        """检测文本中的模式"""
        matches: list[str] = []
        text_lower = _normalize_text(text)

        for pattern in patterns:
            if re.search(pattern, text_lower, re.IGNORECASE):
                matches.append(pattern)

        return matches

    def _detect_pii(self, text: str) -> list[str]:
        """检测 PII"""
        detected: list[str] = []

        for pii_type, pattern in self.PII_PATTERNS.items():
            if re.search(pattern, text):
                detected.append(pii_type)

        return detected

    def _is_generic_person_placeholder_relation(self, claim: Claim) -> bool:
        if claim.claim_type not in {"relation", "identity"}:
            return False
        entity_key = str(claim.entity_key or "").strip().lower()
        if not entity_key.startswith("person:"):
            return False
        slug = str(claim.entity_key or "").strip().removeprefix("person:").strip()
        if not slug:
            return False
        return slug.casefold() in self.GENERIC_PERSON_PLACEHOLDER_SLUGS_NORMALIZED


def sanitize_claim(claim: Claim, gate_result: GateResult) -> Claim:
    """根据安全门结果清理 Claim

    返回带有安全标记的新 Claim。
    """
    metadata = dict(claim.metadata_json or {})
    metadata["safety_gate"] = {
        "decision": gate_result.decision.value,
        "reasons": gate_result.reasons,
        "reason_codes": gate_result.reason_codes,
        "flagged_patterns": gate_result.flagged_patterns,
        "pii_detected": gate_result.pii_detected,
    }

    # 如果被标记，更新状态
    new_state = claim.state
    if gate_result.decision == GateDecision.FLAG:
        new_state = "flagged"
    elif gate_result.decision == GateDecision.BLOCK:
        new_state = "incorrect"

    return Claim(
        id=claim.id,
        claim_type=claim.claim_type,
        entity_key=claim.entity_key,
        content=claim.content,
        confidence=claim.confidence,
        evidence_ids=claim.evidence_ids,
        state=new_state,
        created_at=claim.created_at,
        superseded_by=claim.superseded_by,
        metadata_json=metadata,
        memory_level=claim.memory_level,
        last_accessed_at=claim.last_accessed_at,
        access_count=claim.access_count,
        expires_at=claim.expires_at,
        promoted_from=claim.promoted_from,
    )


def _reason_codes_from_gate_reasons(reasons: list[str]) -> list[str]:
    codes: list[str] = []
    for reason in reasons:
        if reason.startswith("Referenced evidence not found"):
            codes.append(MISSING_PROVENANCE_EVIDENCE)
            continue
        if reason.startswith("Confidence "):
            codes.append(PARTIAL_SUPPORT)
            continue
        if reason.startswith("Potential"):
            codes.append(PARTIAL_SUPPORT)
            continue
        if reason.startswith("PII detected"):
            codes.append(PARTIAL_SUPPORT)
    return sorted(set(codes))
