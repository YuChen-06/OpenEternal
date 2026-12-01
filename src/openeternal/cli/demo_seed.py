"""Demo seed data for quickstart体验。

提供一组贴近真实使用场景的中文 sample data，
用于 `openeternal init --demo` 注入到新数据库中。
"""

from __future__ import annotations

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.model import Claim, ClaimState, ClaimType
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import create_session, prepare_database
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.graph_store import (
    ClaimRelationWriteResult,
    GraphStore,
    RelationType,
)
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import PersonORM
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# Sample Evidence（5 条，覆盖日常对话、事件、关系等场景）
# ---------------------------------------------------------------------------

SAMPLE_EVIDENCE: list[Evidence] = [
    Evidence(
        id="demo-ev-001",
        content="Alice 喜欢喝咖啡，每天早上都会去星巴克买一杯拿铁。",
        source="demo:text:001",
        captured_at="2026-05-01T08:30:00Z",
        ingested_at="2026-05-01T08:30:00Z",
        type="text",
        metadata_json={"demo": True, "people": ["person:alice"]},
    ),
    Evidence(
        id="demo-ev-002",
        content=(
            "Bob 和 Alice 是大学同学，现在都在北京工作。"
            "Bob 在字节跳动做后端，Alice 在美团做产品经理。"
        ),
        source="demo:text:002",
        captured_at="2026-05-02T14:00:00Z",
        ingested_at="2026-05-02T14:00:00Z",
        type="text",
        metadata_json={"demo": True, "people": ["person:alice", "person:bob"]},
    ),
    Evidence(
        id="demo-ev-003",
        content="Alice 上周五去了故宫，觉得很有意思，拍了很多照片。",
        source="demo:text:003",
        captured_at="2026-05-09T19:00:00Z",
        ingested_at="2026-05-09T19:00:00Z",
        type="text",
        metadata_json={"demo": True, "people": ["person:alice"]},
    ),
    Evidence(
        id="demo-ev-004",
        content="用户说他最近在学 Rust，觉得所有权机制一开始很难理解，但现在越来越喜欢了。",
        source="demo:text:004",
        captured_at="2026-05-10T21:00:00Z",
        ingested_at="2026-05-10T21:00:00Z",
        type="text",
        metadata_json={"demo": True, "people": []},
    ),
    Evidence(
        id="demo-ev-005",
        content="Charlie 是 Alice 的男朋友，两人计划下个月一起去日本旅行。",
        source="demo:text:005",
        captured_at="2026-05-15T10:00:00Z",
        ingested_at="2026-05-15T10:00:00Z",
        type="text",
        metadata_json={"demo": True, "people": ["person:alice", "person:charlie"]},
    ),
]

# ---------------------------------------------------------------------------
# Sample Claims（12 条，覆盖 preference/event/relation/identity/opinion 类型）
# ---------------------------------------------------------------------------

SAMPLE_CLAIMS: list[Claim] = [
    # --- Alice: preference ---
    Claim(
        id="demo-claim-001",
        claim_type=ClaimType.PREFERENCE.value,
        entity_key="person:alice",
        content="Alice 喜欢喝咖啡，每天早上去星巴克买拿铁",
        confidence=0.92,
        evidence_ids=("demo-ev-001",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-01T09:00:00Z",
        memory_level="working",
    ),
    # --- Alice: event ---
    Claim(
        id="demo-claim-002",
        claim_type=ClaimType.EVENT.value,
        entity_key="person:alice",
        content="Alice 上周五去了故宫，觉得很有趣",
        confidence=0.88,
        evidence_ids=("demo-ev-003",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-09T20:00:00Z",
        memory_level="working",
    ),
    # --- Alice: identity ---
    Claim(
        id="demo-claim-003",
        claim_type=ClaimType.IDENTITY.value,
        entity_key="person:alice",
        content="Alice 在美团做产品经理",
        confidence=0.85,
        evidence_ids=("demo-ev-002",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-02T15:00:00Z",
        memory_level="long_term",
    ),
    # --- Alice: relation ---
    Claim(
        id="demo-claim-004",
        claim_type=ClaimType.RELATION.value,
        entity_key="person:alice",
        content="Alice 和 Bob 是大学同学",
        confidence=0.90,
        evidence_ids=("demo-ev-002",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-02T15:00:00Z",
        memory_level="long_term",
    ),
    # --- Alice: relation (Charlie) ---
    Claim(
        id="demo-claim-005",
        claim_type=ClaimType.RELATION.value,
        entity_key="person:alice",
        content="Alice 的男朋友是 Charlie",
        confidence=0.87,
        evidence_ids=("demo-ev-005",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-15T11:00:00Z",
        memory_level="working",
    ),
    # --- Bob: identity ---
    Claim(
        id="demo-claim-006",
        claim_type=ClaimType.IDENTITY.value,
        entity_key="person:bob",
        content="Bob 在字节跳动做后端开发",
        confidence=0.85,
        evidence_ids=("demo-ev-002",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-02T15:00:00Z",
        memory_level="long_term",
    ),
    # --- Bob: relation ---
    Claim(
        id="demo-claim-007",
        claim_type=ClaimType.RELATION.value,
        entity_key="person:bob",
        content="Bob 和 Alice 是大学同学，都在北京工作",
        confidence=0.90,
        evidence_ids=("demo-ev-002",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-02T15:00:00Z",
        memory_level="long_term",
    ),
    # --- User: preference (learning) ---
    Claim(
        id="demo-claim-008",
        claim_type=ClaimType.PREFERENCE.value,
        entity_key="user.learning",
        content="用户在学 Rust，越来越喜欢所有权机制",
        confidence=0.82,
        evidence_ids=("demo-ev-004",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-10T22:00:00Z",
        memory_level="working",
    ),
    # --- User: opinion ---
    Claim(
        id="demo-claim-009",
        claim_type=ClaimType.OPINION.value,
        entity_key="user.opinion.rust",
        content="用户认为 Rust 的所有权机制一开始很难，但掌握后很有价值",
        confidence=0.78,
        evidence_ids=("demo-ev-004",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-10T22:00:00Z",
        memory_level="working",
    ),
    # --- Charlie: identity ---
    Claim(
        id="demo-claim-010",
        claim_type=ClaimType.IDENTITY.value,
        entity_key="person:charlie",
        content="Charlie 是 Alice 的男朋友",
        confidence=0.87,
        evidence_ids=("demo-ev-005",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-15T11:00:00Z",
        memory_level="working",
    ),
    # --- Alice + Charlie: event (plan) ---
    Claim(
        id="demo-claim-011",
        claim_type=ClaimType.EVENT.value,
        entity_key="person:alice",
        content="Alice 和 Charlie 计划下个月一起去日本旅行",
        confidence=0.85,
        evidence_ids=("demo-ev-005",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-15T11:00:00Z",
        memory_level="working",
    ),
    # --- User: boundary ---
    Claim(
        id="demo-claim-012",
        claim_type=ClaimType.BOUNDARY.value,
        entity_key="user.boundary.privacy",
        content="用户不希望在公开场合被提及真实姓名",
        confidence=0.95,
        evidence_ids=("demo-ev-004",),
        state=ClaimState.ACTIVE.value,
        created_at="2026-05-10T22:00:00Z",
        memory_level="long_term",
    ),
]

# ---------------------------------------------------------------------------
# Sample Relations（图谱边）
# ---------------------------------------------------------------------------

SAMPLE_RELATIONS: list[dict] = [
    {
        "relation_id": "demo-rel-001",
        "source_claim_id": "demo-claim-004",
        "target_claim_id": "demo-claim-007",
        "relation_type": RelationType.RELATED_TO.value,
        "confidence": 0.90,
        "evidence_ids": ["demo-ev-002"],
        "inferred_by": "demo_seed",
    },
    {
        "relation_id": "demo-rel-002",
        "source_claim_id": "demo-claim-005",
        "target_claim_id": "demo-claim-010",
        "relation_type": RelationType.RELATED_TO.value,
        "confidence": 0.87,
        "evidence_ids": ["demo-ev-005"],
        "inferred_by": "demo_seed",
    },
    {
        "relation_id": "demo-rel-003",
        "source_claim_id": "demo-claim-001",
        "target_claim_id": "demo-claim-008",
        "relation_type": RelationType.RELATED_TO.value,
        "confidence": 0.60,
        "evidence_ids": [],
        "inferred_by": "demo_seed",
    },
]

SAMPLE_PEOPLE: tuple[tuple[str, str], ...] = (
    ("person:alice", "Alice"),
    ("person:bob", "Bob"),
    ("person:charlie", "Charlie"),
)


def seed_demo_data(db_path: str | None = None) -> dict[str, int]:
    """初始化数据库并注入 demo 数据（幂等）。

    Args:
        db_path: 数据库路径，None 使用默认路径

    Returns:
        {"evidence": N, "claims": N, "relations": N} 注入数量
    """
    engine, _applied = prepare_database(db_path)
    session = create_session(engine)

    ev_store = EvidenceStore(session)
    claim_store = ClaimStore(session)
    graph_store = GraphStore(session)
    identity_store = IdentityStore(session)

    ev_inserted, _ev_updated = ev_store.upsert_many(SAMPLE_EVIDENCE)

    # Insert claims with idempotency (skip existing)
    claim_count = 0
    for claim in SAMPLE_CLAIMS:
        existing = claim_store.get_by_id(claim.id)
        if existing is None:
            claim_store.insert(claim)
            claim_count += 1

    for person_id, display_name in SAMPLE_PEOPLE:
        if session.get(PersonORM, person_id) is None:
            session.add(
                PersonORM(
                    id=person_id,
                    display_name=display_name,
                    created_at=utc_now_iso(),
                )
            )
            session.flush()
        identity_store.upsert_person_alias_if_safe(
            person_id=person_id,
            alias=display_name,
        )

    rel_count = 0
    now = utc_now_iso()
    for rel in SAMPLE_RELATIONS:
        result = graph_store.add_relation(
            relation_id=rel["relation_id"],
            source_claim_id=rel["source_claim_id"],
            target_claim_id=rel["target_claim_id"],
            relation_type=rel["relation_type"],
            confidence=rel["confidence"],
            evidence_ids=rel["evidence_ids"],
            inferred_by=rel["inferred_by"],
            created_at=now,
            updated_at=now,
        )
        if isinstance(result, ClaimRelationWriteResult) and result.created:
            rel_count += 1

    session.commit()
    session.close()

    return {
        "evidence": ev_inserted,
        "claims": claim_count,
        "relations": rel_count,
    }
