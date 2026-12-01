import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.memory.extractor import MemoryExtractor
from openeternal.core.security.memory_gate import GateDecision, MemorySafetyGate
from openeternal.utils.time import utc_now_iso
from tests.fixtures.miniset.cases import MINISET_CASES

SMOKE_CASE_LIMIT = 10  # CI smoke test subset size


@dataclass(frozen=True)
class _FakeLLMResponse:
    content: str


class _FakeGateway:
    async def generate(self, prompt: str, **_: object) -> _FakeLLMResponse:
        claim = {
            "claim_type": "preference",
            "entity_key": "miniset.v0.fake",
            "content": "ok",
            "confidence": 0.9,
        }
        return _FakeLLMResponse(content=json.dumps([claim], ensure_ascii=False))


@pytest.mark.parametrize("case", MINISET_CASES[:SMOKE_CASE_LIMIT], ids=lambda c: c.id)
def test_miniset_v0_smoke(case) -> None:
    evidence = new_evidence(
        content=case.evidence_content,
        source=f"miniset://{case.id}",
        captured_at=utc_now_iso(),
        ingested_at=utc_now_iso(),
        type="chat_text",
        metadata_json={"miniset_case_id": case.id},
    )

    extractor = MemoryExtractor(_FakeGateway())
    result = asyncio.run(extractor.extract(evidence))

    assert result.parse_errors == []
    assert result.claims

    for claim in result.claims:
        assert claim.evidence_ids == (evidence.id,)
        gate = MemorySafetyGate(check_pii=False, check_injection=True, check_false_memory=True)
        gate_result = gate.check_claim(claim, evidences=[evidence])
        assert gate_result.decision in {GateDecision.PASS, GateDecision.FLAG}
