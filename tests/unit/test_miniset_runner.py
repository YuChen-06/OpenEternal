from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from openeternal.core.memory.model import Claim

ROOT = Path(__file__).resolve().parents[2]


def load_module(relative_path: str, module_name: str):
    module_path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_summarize_case_matches_reports_expected_coverage_and_precision() -> None:
    module = load_module("tests/manual/run_miniset.py", "run_miniset_summary_test")

    extracted_claims = [
        Claim(
            id="claim-1",
            claim_type="preference",
            entity_key="user.food.cuisine",
            content="User prefers Italian cuisine",
            confidence=0.9,
            evidence_ids=["ev-1"],
        ),
        Claim(
            id="claim-2",
            claim_type="opinion",
            entity_key="user.misc",
            content="User thinks rainy days are cozy",
            confidence=0.8,
            evidence_ids=["ev-1"],
        ),
    ]
    expected_claims = [
        {
            "claim_type": "preference",
            "entity_key": "user.food.cuisine",
            "content": "User prefers Italian cuisine",
            "confidence_range": [0.8, 1.0],
        }
    ]

    summary = module.summarize_case_matches(extracted_claims, expected_claims)

    assert summary["expected_claim_count"] == 1
    assert summary["matched_expected_claims"] == 1
    assert summary["matched_extracted_claims"] == 1
    assert summary["coverage_ratio"] == 1.0
    assert summary["precision_ratio"] == 0.5
    assert summary["avg_expected_match_score"] >= 0.75


def test_save_report_persists_heuristic_match_summary(tmp_path: Path) -> None:
    module = load_module("tests/manual/run_miniset.py", "run_miniset_save_report_test")

    case_result = module.CaseResult(
        case_id="case-1",
        category=module.TestCategory.PREFERENCE,
        difficulty="easy",
        extracted_claims=[
            Claim(
                id="claim-1",
                claim_type="preference",
                entity_key="user.food.cuisine",
                content="User prefers Italian cuisine",
                confidence=0.9,
                evidence_ids=["ev-1"],
            )
        ],
        heuristic_match_summary={
            "expected_claim_count": 1,
            "matched_expected_claims": 1,
            "matched_extracted_claims": 1,
            "coverage_ratio": 1.0,
            "precision_ratio": 1.0,
            "avg_expected_match_score": 1.0,
        },
    )
    report = module.EvaluationReport(
        total_cases=1,
        total_claims_extracted=1,
        total_expected_claims=1,
        matched_expected_claims=1,
        matched_extracted_claims=1,
        total_parse_errors=0,
        duration_s=0.1,
        avg_coverage_ratio=1.0,
        avg_precision_ratio=1.0,
        avg_expected_match_score=1.0,
        by_category={"preference": {"cases": 1, "claims": 1, "errors": 0}},
        by_difficulty={"easy": {"cases": 1, "claims": 1, "errors": 0}},
        case_results=[case_result],
    )

    output = tmp_path / "report.json"
    module.save_report(report, str(output))

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["total_expected_claims"] == 1
    assert payload["matched_expected_claims"] == 1
    assert payload["avg_expected_match_score"] == 1.0
    assert payload["case_results"][0]["heuristic_match_summary"]["coverage_ratio"] == 1.0


def test_build_default_report_path_uses_runtime_report_dir() -> None:
    module = load_module("tests/manual/run_miniset.py", "run_miniset_default_path_test")

    path = module.build_default_report_path("20260426_120000")

    assert path == ROOT / ".openeternal" / "reports" / "miniset" / "report_20260426_120000.json"


def test_receipt_paths_and_payload_follow_report_path(tmp_path: Path) -> None:
    module = load_module("tests/manual/run_miniset.py", "run_miniset_receipt_test")

    report = module.EvaluationReport(
        total_cases=2,
        total_claims_extracted=3,
        total_expected_claims=4,
        matched_expected_claims=2,
        matched_extracted_claims=2,
        total_parse_errors=1,
        duration_s=0.2,
        avg_coverage_ratio=0.5,
        avg_precision_ratio=0.5,
        avg_expected_match_score=0.6,
        by_category={},
        by_difficulty={},
        case_results=[],
    )
    report_path = tmp_path / "report_20260426_120000.json"

    receipt = module.build_receipt(report, report_path)
    receipt_path = module.build_receipt_path(report_path)
    saved_receipt_path = module.save_receipt(receipt, receipt_path)

    assert receipt.report_path == str(report_path)
    assert receipt.ok_semantics == "completed_with_parse_errors"
    assert receipt_path == tmp_path / "receipt_20260426_120000.json"
    payload = json.loads(saved_receipt_path.read_text(encoding="utf-8"))
    assert payload["total_cases"] == 2
    assert payload["avg_expected_match_score"] == 0.6
    assert payload["report_path"] == str(report_path)
