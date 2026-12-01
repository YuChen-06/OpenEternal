"""Chat tool definitions and execution for OpenAI function calling protocol."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.model import Claim
from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate
from openeternal.core.security.trust_context import TrustContext
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.utils.ids import uuid7_str
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso

MAX_RESULT_SIZE = 8192  # 8KB

_gate = MemorySafetyGate(
    trust_context=TrustContext.cli(),
    check_injection=True,
    check_false_memory=True,
    check_pii=True,
)

CLAIM_TYPES = [
    "fact",
    "preference",
    "identity",
    "relation",
    "boundary",
    "opinion",
    "event",
]

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_claims",
            "description": (
                "搜索用户的记忆论断（claims）。用于查找关于某人、某事、偏好、事件等信息。"
                "返回匹配的记忆列表，包含内容、类型、实体键和置信度。"
                "使用场景：用户问「我有什么关于X的记录」「我的偏好是什么」「某人和我什么关系」"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索关键词，如「咖啡」「妈妈」「旅行」",
                    },
                    "entity_key": {
                        "type": "string",
                        "description": (
                            "可选，限定搜索范围。格式如 person:self（自己的记忆）、"
                            "person:mom（妈妈相关的）"
                        ),
                    },
                    "claim_type": {
                        "type": "string",
                        "enum": CLAIM_TYPES,
                        "description": (
                            "可选，限定记忆类型：identity(身份)、preference(偏好)、"
                            "relation(关系)、event(事件)、boundary(边界)、"
                            "opinion(观点)、fact(事实)"
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "default": 10,
                        "description": "返回结果数量，默认10",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": (
                "保存新的记忆论断。当用户分享了值得记住的个人信息时使用。"
                "适用场景：用户说「我喜欢X」「记住Y」「我的Z是...」"
                "注意：保存前应简要确认用户意图，避免误存。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "记忆内容，用简洁的陈述句表达。如「用户喜欢喝美式咖啡」",
                    },
                    "claim_type": {
                        "type": "string",
                        "enum": CLAIM_TYPES,
                        "description": (
                            "记忆类型：identity(身份)、preference(偏好)、relation(关系)、"
                            "event(事件)、boundary(边界)、opinion(观点)、fact(事实)"
                        ),
                    },
                    "entity_key": {
                        "type": "string",
                        "description": (
                            "实体键。用户自己的记忆用 person:self，其他人的用 person:名字"
                        ),
                    },
                    "confidence": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 1,
                        "default": 0.7,
                        "description": "置信度(0-1)。明确陈述用0.9+，推测用0.6-0.7",
                    },
                },
                "required": ["content", "claim_type", "entity_key"],
            },
        },
    },
]


def execute_search_claims(session: Session, args: dict[str, Any]) -> str:
    store = ClaimStore(session)
    results = store.search_claims(
        query=args["query"],
        entity_key=args.get("entity_key"),
        claim_type=args.get("claim_type"),
        limit=args.get("limit", 10),
    )
    result = json_dumps(
        [
            {
                "content": c.content,
                "claim_type": c.claim_type,
                "entity_key": c.entity_key,
                "confidence": c.confidence,
            }
            for c in results
        ],
    )
    if len(result) > MAX_RESULT_SIZE:
        result = result[:MAX_RESULT_SIZE] + f"\n... (truncated, {len(results)} total results)"
    return result


def execute_save_memory(session: Session, args: dict[str, Any]) -> str:
    store = ClaimStore(session)
    now = utc_now_iso()
    content = args["content"]
    entity_key = args["entity_key"]

    # Safety gate: check for injection, false memory, PII before inserting
    evidence_id = "chat:memory"
    probe_evidence = Evidence(
        id=evidence_id,
        content=content,
        source="chat:memory",
        captured_at=now,
        ingested_at=now,
        type="chat",
        metadata_json={},
    )
    decision = _gate.check_evidence(probe_evidence)
    if decision.decision == GateDecision.BLOCK:
        return json_dumps(
            {"saved": False, "reason": "; ".join(decision.reasons)},
        )

    confidence = args.get("confidence", 0.7)
    if not isinstance(confidence, (int, float)) or confidence < 0 or confidence > 1:
        confidence = 0.7

    claim = Claim(
        id=uuid7_str(),
        claim_type=args["claim_type"],
        entity_key=entity_key,
        content=content,
        confidence=confidence,
        evidence_ids=(evidence_id,),
        created_at=now,
    )

    # Safety gate: run check_claim on the constructed Claim
    claim_check = _gate.check_claim(claim, evidences=[probe_evidence])
    if claim_check.decision == GateDecision.BLOCK:
        return json_dumps(
            {"saved": False, "reason": "; ".join(claim_check.reasons)},
        )

    store.insert(claim)
    return json_dumps({"saved": True, "claim_id": claim.id})


TOOL_EXECUTORS: dict[str, Any] = {
    "search_claims": execute_search_claims,
    "save_memory": execute_save_memory,
}


def execute_tool(session: Session, name: str, arguments: str) -> str:
    executor = TOOL_EXECUTORS.get(name)
    if executor is None:
        return json_dumps({"error": f"Unknown tool: {name}"})
    try:
        args = json.loads(arguments)
    except json.JSONDecodeError:
        truncated = arguments[:200] + "…" if len(arguments) > 200 else arguments
        return json_dumps({"error": f"Invalid JSON arguments: {truncated}"})
    try:
        return str(executor(session, args))
    except Exception:
        return json_dumps({"error": "Tool execution failed"})
