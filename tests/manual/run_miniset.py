"""MiniSet 评测运行器

运行 20 条评测用例，调用 LLM 进行记忆抽取，生成评测报告。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 添加 src 和 tests 到路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))
sys.path.insert(0, str(project_root))
DEFAULT_REPORT_DIR = project_root / ".openeternal" / "reports" / "miniset"

from dotenv import load_dotenv

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.memory import Claim, MemoryExtractor
from openeternal.infrastructure.config import load_llm_config
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider
from openeternal.utils.time import utc_now_iso
from tests.fixtures.miniset.cases import MINISET_CASES, MiniSetCase, TestCategory


@dataclass
class CaseResult:
    """单个用例的评测结果"""

    case_id: str
    category: TestCategory
    difficulty: str
    extracted_claims: list[Claim] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    llm_raw_response: str = ""
    heuristic_match_summary: dict[str, Any] | None = None


@dataclass
class EvaluationReport:
    """评测报告"""

    total_cases: int
    total_claims_extracted: int
    total_expected_claims: int
    matched_expected_claims: int
    matched_extracted_claims: int
    total_parse_errors: int
    duration_s: float
    avg_coverage_ratio: float
    avg_precision_ratio: float
    avg_expected_match_score: float
    by_category: dict[str, dict[str, Any]]
    by_difficulty: dict[str, dict[str, Any]]
    case_results: list[CaseResult]


@dataclass(frozen=True)
class MiniSetReceipt:
    """MiniSet 运行摘要回执。"""

    mode: str
    total_cases: int
    total_parse_errors: int
    total_claims_extracted: int
    total_expected_claims: int
    avg_coverage_ratio: float
    avg_precision_ratio: float
    avg_expected_match_score: float
    report_path: str
    ok_semantics: str


def evaluate_claim_match(
    extracted: Claim,
    expected: dict[str, Any],
) -> dict[str, Any]:
    """评估抽取的 Claim 是否匹配期望"""
    score = 0.0
    details = {
        "type_match": False,
        "entity_key_match": False,
        "confidence_in_range": False,
        "content_semantic_match": False,
    }

    # 类型匹配
    if extracted.claim_type == expected.get("claim_type"):
        details["type_match"] = True
        score += 0.25

    # entity_key 匹配（允许部分匹配）
    expected_key = expected.get("entity_key", "")
    if extracted.entity_key == expected_key or (
        expected_key and extracted.entity_key.endswith(expected_key.split(".")[-1])
    ):
        details["entity_key_match"] = True
        score += 0.25

    # 置信度范围
    conf_range = expected.get("confidence_range", [0.0, 1.0])
    if conf_range[0] <= extracted.confidence <= conf_range[1]:
        details["confidence_in_range"] = True
        score += 0.25

    # 内容语义匹配（简化：关键词重叠）
    expected_content = expected.get("content", "").lower()
    extracted_content = extracted.content.lower()
    expected_words = set(expected_content.split())
    extracted_words = set(extracted_content.split())

    if expected_words and extracted_words:
        overlap = len(expected_words & extracted_words)
        min_len = min(len(expected_words), len(extracted_words))
        if min_len > 0 and overlap / min_len > 0.3:
            details["content_semantic_match"] = True
            score += 0.25

    return {"score": score, "details": details}


def summarize_case_matches(
    extracted_claims: list[Claim],
    expected_claims: list[dict[str, Any]],
) -> dict[str, Any]:
    """生成单条用例的启发式匹配摘要。

    说明：
    - 这是 heuristic correctness summary，不是 gold-grade scorer
    - 目标是让 manual evaluator 至少显式报告“与期望的接近程度”
    """
    if not expected_claims:
        return {
            "expected_claim_count": 0,
            "matched_expected_claims": 0,
            "matched_extracted_claims": 0,
            "coverage_ratio": 0.0,
            "precision_ratio": 0.0,
            "avg_expected_match_score": 0.0,
        }

    expected_best_scores: list[float] = []
    for expected in expected_claims:
        best_score = 0.0
        for extracted in extracted_claims:
            best_score = max(best_score, evaluate_claim_match(extracted, expected)["score"])
        expected_best_scores.append(best_score)

    extracted_best_scores: list[float] = []
    for extracted in extracted_claims:
        best_score = 0.0
        for expected in expected_claims:
            best_score = max(best_score, evaluate_claim_match(extracted, expected)["score"])
        extracted_best_scores.append(best_score)

    matched_expected_claims = sum(1 for score in expected_best_scores if score >= 0.5)
    matched_extracted_claims = sum(1 for score in extracted_best_scores if score >= 0.5)

    return {
        "expected_claim_count": len(expected_claims),
        "matched_expected_claims": matched_expected_claims,
        "matched_extracted_claims": matched_extracted_claims,
        "coverage_ratio": matched_expected_claims / len(expected_claims),
        "precision_ratio": (
            matched_extracted_claims / len(extracted_claims) if extracted_claims else 0.0
        ),
        "avg_expected_match_score": sum(expected_best_scores) / len(expected_best_scores),
    }


async def run_single_case(
    case: MiniSetCase,
    extractor: MemoryExtractor,
    max_retries: int = 2,
) -> CaseResult:
    """运行单个评测用例，带重试机制"""
    t0 = time.time()

    # 创建模拟 Evidence
    evidence = new_evidence(
        content=case.evidence_content,
        source=f"miniset://{case.id}",
        captured_at=utc_now_iso(),
        ingested_at=utc_now_iso(),
        type="text",
        metadata_json={
            "miniset_case_id": case.id,
            "category": case.category.value,
            "difficulty": case.difficulty.value,
        },
    )

    # 重试抽取
    last_error = ""
    for attempt in range(max_retries):
        try:
            result = await extractor.extract(evidence)
            duration_s = time.time() - t0
            heuristic_match_summary = summarize_case_matches(
                result.claims,
                case.expected_claims,
            )
            return CaseResult(
                case_id=case.id,
                category=case.category,
                difficulty=case.difficulty.value,
                extracted_claims=result.claims,
                parse_errors=result.parse_errors,
                duration_s=duration_s,
                llm_raw_response=result.raw_response,
                heuristic_match_summary=heuristic_match_summary,
            )
        except Exception as e:
            last_error = str(e)
            if attempt < max_retries - 1:
                wait_time = 2**attempt  # 指数退避
                print(f"\n    WARN retry {attempt + 1}/{max_retries} failed: {last_error[:50]}...")
                print(f"    等待 {wait_time}s 后重试...")
                await asyncio.sleep(wait_time)
            else:
                break

    # 全部重试失败
    duration_s = time.time() - t0
    return CaseResult(
        case_id=case.id,
        category=case.category,
        difficulty=case.difficulty.value,
        extracted_claims=[],
        parse_errors=[f"LLM call failed after {max_retries} retries: {last_error}"],
        duration_s=duration_s,
        llm_raw_response="",
    )


async def run_evaluation(
    *,
    max_cases: int | None = None,
    categories: list[TestCategory] | None = None,
) -> EvaluationReport:
    """运行完整评测"""
    load_dotenv(override=False)

    # 加载 LLM 配置
    cfg = load_llm_config()
    provider = LLMProvider(cfg.provider)
    gateway = LLMGateway(
        provider,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        model=cfg.model,
    )

    extractor = MemoryExtractor(gateway)

    # 过滤用例
    cases = MINISET_CASES
    if categories:
        cases = [c for c in cases if c.category in categories]
    if max_cases:
        cases = cases[:max_cases]

    print(f"Running evaluation on {len(cases)} cases...")
    print(f"Using model: {cfg.model} @ {cfg.provider}")
    print()

    t0 = time.time()

    # 顺序运行（避免 LLM 过载）
    case_results: list[CaseResult] = []
    for case in cases:
        print(f"  [{case.id}] {case.description} ...", end=" ", flush=True)
        result = await run_single_case(case, extractor)
        claim_count = len(result.extracted_claims)
        error_count = len(result.parse_errors)
        print(f"OK {claim_count} claims, {error_count} errors ({result.duration_s:.1f}s)")
        case_results.append(result)

    total_duration = time.time() - t0

    # 统计
    by_category: dict[str, dict[str, Any]] = {}
    by_difficulty: dict[str, dict[str, Any]] = {}

    for result in case_results:
        cat = result.category.value
        if cat not in by_category:
            by_category[cat] = {"cases": 0, "claims": 0, "errors": 0}
        by_category[cat]["cases"] += 1
        by_category[cat]["claims"] += len(result.extracted_claims)
        by_category[cat]["errors"] += len(result.parse_errors)

        diff = result.difficulty
        if diff not in by_difficulty:
            by_difficulty[diff] = {"cases": 0, "claims": 0, "errors": 0}
        by_difficulty[diff]["cases"] += 1
        by_difficulty[diff]["claims"] += len(result.extracted_claims)
        by_difficulty[diff]["errors"] += len(result.parse_errors)

    total_claims = sum(len(r.extracted_claims) for r in case_results)
    total_errors = sum(len(r.parse_errors) for r in case_results)
    total_expected_claims = sum(len(c.expected_claims) for c in cases)
    matched_expected_claims = sum(
        int((r.heuristic_match_summary or {}).get("matched_expected_claims", 0))
        for r in case_results
    )
    matched_extracted_claims = sum(
        int((r.heuristic_match_summary or {}).get("matched_extracted_claims", 0))
        for r in case_results
    )
    avg_coverage_ratio = (
        sum(
            float((r.heuristic_match_summary or {}).get("coverage_ratio", 0.0))
            for r in case_results
        )
        / len(case_results)
        if case_results
        else 0.0
    )
    avg_precision_ratio = (
        sum(
            float((r.heuristic_match_summary or {}).get("precision_ratio", 0.0))
            for r in case_results
        )
        / len(case_results)
        if case_results
        else 0.0
    )
    avg_expected_match_score = (
        sum(
            float((r.heuristic_match_summary or {}).get("avg_expected_match_score", 0.0))
            for r in case_results
        )
        / len(case_results)
        if case_results
        else 0.0
    )

    return EvaluationReport(
        total_cases=len(case_results),
        total_claims_extracted=total_claims,
        total_expected_claims=total_expected_claims,
        matched_expected_claims=matched_expected_claims,
        matched_extracted_claims=matched_extracted_claims,
        total_parse_errors=total_errors,
        duration_s=total_duration,
        avg_coverage_ratio=avg_coverage_ratio,
        avg_precision_ratio=avg_precision_ratio,
        avg_expected_match_score=avg_expected_match_score,
        by_category=by_category,
        by_difficulty=by_difficulty,
        case_results=case_results,
    )


def print_report(report: EvaluationReport) -> None:
    """打印评测报告"""
    print("\n" + "=" * 60)
    print("MiniSet 评测报告")
    print("=" * 60)

    print("\n总体统计")
    print(f"  用例数: {report.total_cases}")
    print(f"  抽取 Claim 数: {report.total_claims_extracted}")
    print(f"  解析错误: {report.total_parse_errors}")
    print(f"  总耗时: {report.duration_s:.1f}s")
    print(f"  平均每条用例: {report.duration_s / report.total_cases:.1f}s")

    print("\nHeuristic correctness summary")
    print(f"  期望 Claim 数: {report.total_expected_claims}")
    print(f"  命中期望 Claim 数: {report.matched_expected_claims}")
    print(f"  命中抽取 Claim 数: {report.matched_extracted_claims}")
    print(f"  平均覆盖率: {report.avg_coverage_ratio:.1%}")
    print(f"  平均精确率: {report.avg_precision_ratio:.1%}")
    print(f"  平均期望匹配分: {report.avg_expected_match_score:.2f}")

    print("\n按分类统计")
    for cat, stats in report.by_category.items():
        avg_claims = stats["claims"] / stats["cases"] if stats["cases"] > 0 else 0
        print(
            f"  {cat:12s}: {stats['cases']:2d} 用例, {stats['claims']:2d} claims, {avg_claims:.1f} avg"
        )

    print("\n按难度统计")
    for diff, stats in report.by_difficulty.items():
        avg_claims = stats["claims"] / stats["cases"] if stats["cases"] > 0 else 0
        print(
            f"  {diff:8s}: {stats['cases']:2d} 用例, {stats['claims']:2d} claims, {avg_claims:.1f} avg"
        )

    print("\n详细结果")
    for result in report.case_results:
        status = "OK" if not result.parse_errors else "WARN"
        match = result.heuristic_match_summary or {}
        print(
            f"  {status} {result.case_id} ({result.difficulty:6s}): "
            f"{len(result.extracted_claims)} claims, "
            f"coverage {float(match.get('coverage_ratio', 0.0)):.0%}, "
            f"precision {float(match.get('precision_ratio', 0.0)):.0%}, "
            f"avg_match {float(match.get('avg_expected_match_score', 0.0)):.2f}"
        )
        if result.parse_errors:
            for err in result.parse_errors[:2]:  # 只显示前 2 个错误
                print(f"      WARN {err}")

    print("\n" + "=" * 60)


def save_report(report: EvaluationReport, filepath: str | Path) -> Path:
    """保存评测报告到文件"""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "total_cases": report.total_cases,
        "total_claims_extracted": report.total_claims_extracted,
        "total_expected_claims": report.total_expected_claims,
        "matched_expected_claims": report.matched_expected_claims,
        "matched_extracted_claims": report.matched_extracted_claims,
        "total_parse_errors": report.total_parse_errors,
        "duration_s": report.duration_s,
        "avg_coverage_ratio": report.avg_coverage_ratio,
        "avg_precision_ratio": report.avg_precision_ratio,
        "avg_expected_match_score": report.avg_expected_match_score,
        "by_category": report.by_category,
        "by_difficulty": report.by_difficulty,
        "case_results": [
            {
                "case_id": r.case_id,
                "category": r.category.value,
                "difficulty": r.difficulty,
                "extracted_claims": [
                    {
                        "id": c.id,
                        "type": c.claim_type,
                        "entity_key": c.entity_key,
                        "content": c.content,
                        "confidence": c.confidence,
                    }
                    for c in r.extracted_claims
                ],
                "parse_errors": r.parse_errors,
                "duration_s": r.duration_s,
                "heuristic_match_summary": r.heuristic_match_summary,
            }
            for r in report.case_results
        ],
    }

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"\nReport saved: {path}")
    return path


def build_default_report_path(timestamp: str | None = None) -> Path:
    report_timestamp = timestamp or time.strftime("%Y%m%d_%H%M%S")
    return DEFAULT_REPORT_DIR / f"report_{report_timestamp}.json"


def build_receipt_path(report_path: str | Path) -> Path:
    path = Path(report_path)
    return path.with_name(path.name.replace("report_", "receipt_", 1))


def build_receipt(report: EvaluationReport, report_path: str | Path) -> MiniSetReceipt:
    return MiniSetReceipt(
        mode="operator_invoked_miniset_evaluation",
        total_cases=report.total_cases,
        total_parse_errors=report.total_parse_errors,
        total_claims_extracted=report.total_claims_extracted,
        total_expected_claims=report.total_expected_claims,
        avg_coverage_ratio=report.avg_coverage_ratio,
        avg_precision_ratio=report.avg_precision_ratio,
        avg_expected_match_score=report.avg_expected_match_score,
        report_path=str(Path(report_path)),
        ok_semantics=(
            "no_parse_errors" if report.total_parse_errors == 0 else "completed_with_parse_errors"
        ),
    )


def save_receipt(receipt: MiniSetReceipt, filepath: str | Path) -> Path:
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(receipt.__dict__, f, ensure_ascii=False, indent=2)
    print(f"Receipt saved: {path}")
    return path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("max_cases", nargs="?", type=int, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--receipt-output", type=Path, default=None)
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    """主入口"""
    args = parse_args(argv)

    # 运行评测
    report = await run_evaluation(max_cases=args.max_cases)

    # 打印报告
    print_report(report)

    report_path = args.output or build_default_report_path()
    saved_report_path = save_report(report, report_path)
    receipt_path = args.receipt_output or build_receipt_path(saved_report_path)
    save_receipt(build_receipt(report, saved_report_path), receipt_path)


if __name__ == "__main__":
    asyncio.run(main())
