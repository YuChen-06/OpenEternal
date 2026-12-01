"""Retrieval benchmark cases for evaluating person recall quality."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SeedEvidence:
    evidence_id: str
    person_key: str
    captured_at: str = "2026-01-15T10:00:00Z"
    source_type: str = "wechat"
    content: str = ""


@dataclass(frozen=True)
class SeedClaim:
    claim_id: str
    person_key: str
    evidence_id: str
    content: str
    entity_key: str = ""
    confidence: float = 0.85
    claim_type: str = "PREFERENCE"
    memory_level: str = "long_term"
    flagged: bool = False
    state: str = ""
    created_at: str = "2026-01-15T10:00:00Z"


@dataclass(frozen=True)
class SeedRelation:
    relation_id: str
    source_claim_id: str
    target_claim_id: str
    relation_type: str = "RELATED_TO"
    confidence: float = 0.80


@dataclass(frozen=True)
class SeedAlias:
    canonical: str
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalCase:
    id: str
    description: str
    query_person: str
    expected_claim_ids: list[str]
    seed_evidence: list[SeedEvidence] = field(default_factory=list)
    seed_claims: list[SeedClaim] = field(default_factory=list)
    seed_relations: list[SeedRelation] = field(default_factory=list)
    seed_aliases: list[SeedAlias] = field(default_factory=list)
    limit_claims: int = 50


RETRIEVAL_CASES: list[RetrievalCase] = [
    # 1. Simple lookup: one person, one claim
    RetrievalCase(
        id="simple-single-claim",
        description="Single person with one active claim returns that claim",
        query_person="Alice",
        expected_claim_ids=["c-alice-1"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-alice-1", person_key="person:alice"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-alice-1",
                person_key="person:alice",
                evidence_id="ev-alice-1",
                content="Alice likes coffee",
                entity_key="person:alice",
            ),
        ],
    ),
    # 2. Multiple claims for same person
    RetrievalCase(
        id="multi-claim-recall",
        description="Person with multiple active claims returns all of them",
        query_person="Bob",
        expected_claim_ids=["c-bob-1", "c-bob-2", "c-bob-3"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-bob-1", person_key="person:bob"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-bob-1",
                person_key="person:bob",
                evidence_id="ev-bob-1",
                content="Bob works at Acme Corp",
                entity_key="person:bob",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-bob-2",
                person_key="person:bob",
                evidence_id="ev-bob-1",
                content="Bob prefers tea over coffee",
                entity_key="person:bob",
                claim_type="PREFERENCE",
            ),
            SeedClaim(
                claim_id="c-bob-3",
                person_key="person:bob",
                evidence_id="ev-bob-1",
                content="Bob is planning a trip to Japan",
                entity_key="person:bob",
                claim_type="EVENT",
            ),
        ],
    ),
    # 3. Alias resolution
    RetrievalCase(
        id="alias-resolution",
        description="Query by alias resolves to canonical person and returns claims",
        query_person="小明",
        expected_claim_ids=["c-xiaoming-1"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-xiaoming-1", person_key="person:xiaoming"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-xiaoming-1",
                person_key="person:xiaoming",
                evidence_id="ev-xiaoming-1",
                content="小明喜欢打篮球",
                entity_key="person:xiaoming",
            ),
        ],
        seed_aliases=[
            SeedAlias(canonical="person:xiaoming", aliases=["小明", "Xiaoming"]),
        ],
    ),
    # 4. Flagged claims excluded from active recall
    RetrievalCase(
        id="flagged-excluded",
        description="Flagged claims are excluded from recall results",
        query_person="Carol",
        expected_claim_ids=["c-carol-active"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-carol-1", person_key="person:carol"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-carol-active",
                person_key="person:carol",
                evidence_id="ev-carol-1",
                content="Carol is a software engineer",
                entity_key="person:carol",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-carol-flagged",
                person_key="person:carol",
                evidence_id="ev-carol-1",
                content="Carol likes hiking (unverified)",
                entity_key="person:carol",
                flagged=True,
            ),
        ],
    ),
    # 5. Confidence filtering: low confidence claim still returned (filter is at graph level, not claim level)
    RetrievalCase(
        id="confidence-variant",
        description="Claims with varying confidence are all returned (confidence affects ranking, not filtering)",
        query_person="Dave",
        expected_claim_ids=["c-dave-high", "c-dave-low"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-dave-1", person_key="person:dave"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-dave-high",
                person_key="person:dave",
                evidence_id="ev-dave-1",
                content="Dave is a teacher",
                entity_key="person:dave",
                confidence=0.92,
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-dave-low",
                person_key="person:dave",
                evidence_id="ev-dave-1",
                content="Dave might enjoy chess",
                entity_key="person:dave",
                confidence=0.55,
                claim_type="PREFERENCE",
            ),
        ],
    ),
    # 6. Conflict detection via CONTRADICTS
    RetrievalCase(
        id="conflict-detection",
        description="Contradicting claims are both returned (answer contract handles conflict)",
        query_person="Eve",
        expected_claim_ids=["c-eve-1", "c-eve-2"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-eve-1", person_key="person:eve"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-eve-1",
                person_key="person:eve",
                evidence_id="ev-eve-1",
                content="Eve lives in Beijing",
                entity_key="person:eve",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-eve-2",
                person_key="person:eve",
                evidence_id="ev-eve-1",
                content="Eve lives in Shanghai",
                entity_key="person:eve",
                claim_type="FACT",
            ),
        ],
        seed_relations=[
            SeedRelation(
                relation_id="rel-eve-conflict",
                source_claim_id="c-eve-1",
                target_claim_id="c-eve-2",
                relation_type="CONTRADICTS",
                confidence=0.90,
            ),
        ],
    ),
    # 7. Person not found
    RetrievalCase(
        id="person-not-found",
        description="Query for non-existent person returns empty result",
        query_person="Ghost",
        expected_claim_ids=[],
    ),
    # 8. Memory level mix: working and long_term
    RetrievalCase(
        id="memory-level-mix",
        description="Claims from both working and long_term memory levels are returned",
        query_person="Frank",
        expected_claim_ids=["c-frank-working", "c-frank-longterm"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-frank-1", person_key="person:frank"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-frank-working",
                person_key="person:frank",
                evidence_id="ev-frank-1",
                content="Frank is currently working on Project X",
                entity_key="person:frank",
                memory_level="working",
                claim_type="EVENT",
            ),
            SeedClaim(
                claim_id="c-frank-longterm",
                person_key="person:frank",
                evidence_id="ev-frank-1",
                content="Frank graduated from MIT",
                entity_key="person:frank",
                memory_level="long_term",
                claim_type="FACT",
            ),
        ],
    ),
    # 9. Superseded claims excluded
    RetrievalCase(
        id="superseded-excluded",
        description="Superseded claims are excluded from recall results",
        query_person="Grace",
        expected_claim_ids=["c-grace-active"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-grace-1", person_key="person:grace"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-grace-active",
                person_key="person:grace",
                evidence_id="ev-grace-1",
                content="Grace works at Google",
                entity_key="person:grace",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-grace-superseded",
                person_key="person:grace",
                evidence_id="ev-grace-1",
                content="Grace works at Facebook",
                entity_key="person:grace",
                claim_type="FACT",
                state="superseded",
            ),
        ],
    ),
    # 10. Limit claims truncation
    RetrievalCase(
        id="limit-claims-truncation",
        description="When person has more claims than limit_claims, only top-K are returned",
        query_person="Helen",
        expected_claim_ids=["c-helen-7", "c-helen-6", "c-helen-5"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-helen-1", person_key="person:helen"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id=f"c-helen-{i}",
                person_key="person:helen",
                evidence_id="ev-helen-1",
                content=f"Helen fact {i}",
                entity_key="person:helen",
                claim_type="FACT",
            )
            for i in range(1, 8)
        ],
        limit_claims=3,
    ),
    # 11. Multiple evidence sources
    RetrievalCase(
        id="multiple-evidence",
        description="Claims from multiple evidence sources are all returned",
        query_person="Ivan",
        expected_claim_ids=["c-ivan-ev1", "c-ivan-ev2"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-ivan-1", person_key="person:ivan", source_type="wechat"),
            SeedEvidence(evidence_id="ev-ivan-2", person_key="person:ivan", source_type="obsidian"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-ivan-ev1",
                person_key="person:ivan",
                evidence_id="ev-ivan-1",
                content="Ivan likes photography",
                entity_key="person:ivan",
                claim_type="PREFERENCE",
            ),
            SeedClaim(
                claim_id="c-ivan-ev2",
                person_key="person:ivan",
                evidence_id="ev-ivan-2",
                content="Ivan is learning Rust",
                entity_key="person:ivan",
                claim_type="EVENT",
            ),
        ],
    ),
    # 12. IMPLIES relation between claims
    RetrievalCase(
        id="implies-relation",
        description="Claims connected by IMPLIES relation are both returned",
        query_person="Jack",
        expected_claim_ids=["c-jack-1", "c-jack-2"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-jack-1", person_key="person:jack"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-jack-1",
                person_key="person:jack",
                evidence_id="ev-jack-1",
                content="Jack is a PhD student",
                entity_key="person:jack",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-jack-2",
                person_key="person:jack",
                evidence_id="ev-jack-1",
                content="Jack has a bachelor's degree",
                entity_key="person:jack",
                claim_type="FACT",
            ),
        ],
        seed_relations=[
            SeedRelation(
                relation_id="rel-jack-implies",
                source_claim_id="c-jack-1",
                target_claim_id="c-jack-2",
                relation_type="IMPLIES",
                confidence=0.85,
            ),
        ],
    ),
    # 13. Multiple aliases — query by different alias
    RetrievalCase(
        id="multiple-aliases",
        description="Person with multiple aliases found via any alias",
        query_person="Kathy",
        expected_claim_ids=["c-kathy-1"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-kathy-1", person_key="person:katherine"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-kathy-1",
                person_key="person:katherine",
                evidence_id="ev-kathy-1",
                content="Katherine speaks French fluently",
                entity_key="person:katherine",
                claim_type="FACT",
            ),
        ],
        seed_aliases=[
            SeedAlias(
                canonical="person:katherine",
                aliases=["Katherine", "Kathy", "Kate"],
            ),
        ],
    ),
    # 14. Noise filtering — other person's claims don't leak
    RetrievalCase(
        id="noise-filtering",
        description="Query for one person does not return another person's claims",
        query_person="Leo",
        expected_claim_ids=["c-leo-1"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-leo-1", person_key="person:leo"),
            SeedEvidence(evidence_id="ev-mia-1", person_key="person:mia"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-leo-1",
                person_key="person:leo",
                evidence_id="ev-leo-1",
                content="Leo is a designer",
                entity_key="person:leo",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-mia-1",
                person_key="person:mia",
                evidence_id="ev-mia-1",
                content="Mia is a musician",
                entity_key="person:mia",
                claim_type="FACT",
            ),
        ],
    ),
    # 15. Mixed language claims
    RetrievalCase(
        id="mixed-language",
        description="Person with both Chinese and English claims returns both",
        query_person="Nora",
        expected_claim_ids=["c-nora-zh", "c-nora-en"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-nora-1", person_key="person:nora"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-nora-zh",
                person_key="person:nora",
                evidence_id="ev-nora-1",
                content="Nora 喜欢弹钢琴",
                entity_key="person:nora",
                claim_type="PREFERENCE",
            ),
            SeedClaim(
                claim_id="c-nora-en",
                person_key="person:nora",
                evidence_id="ev-nora-1",
                content="Nora graduated from Peking University",
                entity_key="person:nora",
                claim_type="FACT",
            ),
        ],
    ),
    # 16. High confidence claims
    RetrievalCase(
        id="high-confidence",
        description="All high confidence claims are returned and ranked",
        query_person="Oscar",
        expected_claim_ids=["c-oscar-1", "c-oscar-2"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-oscar-1", person_key="person:oscar"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-oscar-1",
                person_key="person:oscar",
                evidence_id="ev-oscar-1",
                content="Oscar is a surgeon",
                entity_key="person:oscar",
                confidence=0.95,
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-oscar-2",
                person_key="person:oscar",
                evidence_id="ev-oscar-1",
                content="Oscar plays tennis",
                entity_key="person:oscar",
                confidence=0.92,
                claim_type="PREFERENCE",
            ),
        ],
    ),
    # 17. Incorrect claims excluded
    RetrievalCase(
        id="incorrect-excluded",
        description="Claims with state='incorrect' are excluded from recall",
        query_person="Pam",
        expected_claim_ids=["c-pam-active"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-pam-1", person_key="person:pam"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-pam-active",
                person_key="person:pam",
                evidence_id="ev-pam-1",
                content="Pam is a writer",
                entity_key="person:pam",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-pam-incorrect",
                person_key="person:pam",
                evidence_id="ev-pam-1",
                content="Pam is a pilot",
                entity_key="person:pam",
                claim_type="FACT",
                state="incorrect",
            ),
        ],
    ),
    # 18. Contradicting claims with IMPLIES — mixed relation types
    RetrievalCase(
        id="mixed-relations",
        description="Person with both CONTRADICTS and RELATED_TO relations",
        query_person="Quinn",
        expected_claim_ids=["c-quinn-1", "c-quinn-2", "c-quinn-3"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-quinn-1", person_key="person:quinn"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-quinn-1",
                person_key="person:quinn",
                evidence_id="ev-quinn-1",
                content="Quinn lives in Berlin",
                entity_key="person:quinn",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-quinn-2",
                person_key="person:quinn",
                evidence_id="ev-quinn-1",
                content="Quinn lives in Munich",
                entity_key="person:quinn",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-quinn-3",
                person_key="person:quinn",
                evidence_id="ev-quinn-1",
                content="Quinn speaks German",
                entity_key="person:quinn",
                claim_type="FACT",
            ),
        ],
        seed_relations=[
            SeedRelation(
                relation_id="rel-quinn-contradicts",
                source_claim_id="c-quinn-1",
                target_claim_id="c-quinn-2",
                relation_type="CONTRADICTS",
                confidence=0.88,
            ),
            SeedRelation(
                relation_id="rel-quinn-related",
                source_claim_id="c-quinn-1",
                target_claim_id="c-quinn-3",
                relation_type="RELATED_TO",
                confidence=0.75,
            ),
        ],
    ),
    # 19. Duplicate content — same claim from different evidence
    RetrievalCase(
        id="duplicate-content",
        description="Same content from different evidence sources handled correctly",
        query_person="Rosa",
        expected_claim_ids=["c-rosa-1", "c-rosa-2"],
        seed_evidence=[
            SeedEvidence(evidence_id="ev-rosa-1", person_key="person:rosa", source_type="wechat"),
            SeedEvidence(evidence_id="ev-rosa-2", person_key="person:rosa", source_type="obsidian"),
        ],
        seed_claims=[
            SeedClaim(
                claim_id="c-rosa-1",
                person_key="person:rosa",
                evidence_id="ev-rosa-1",
                content="Rosa is a veterinarian",
                entity_key="person:rosa",
                claim_type="FACT",
            ),
            SeedClaim(
                claim_id="c-rosa-2",
                person_key="person:rosa",
                evidence_id="ev-rosa-2",
                content="Rosa has two cats",
                entity_key="person:rosa",
                claim_type="FACT",
            ),
        ],
    ),
    # 20. Empty person (no claims but person exists)
    RetrievalCase(
        id="person-exists-no-claims",
        description="Person exists in alias map but has no claims returns empty",
        query_person="Sam",
        expected_claim_ids=[],
        seed_evidence=[],
        seed_claims=[],
        seed_aliases=[
            SeedAlias(canonical="person:sam", aliases=["Sam"]),
        ],
    ),
]


def get_case_by_id(case_id: str) -> RetrievalCase | None:
    for case in RETRIEVAL_CASES:
        if case.id == case_id:
            return case
    return None


def get_all_case_ids() -> list[str]:
    return [c.id for c in RETRIEVAL_CASES]
