"""Tests for batch extraction runner."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from scripts.run_batch_extraction import run_batch_extraction


def _fake_run_extract_batch(**kwargs):
    return {
        "success": True,
        "returncode": 0,
        "parsed": {},
        "evidence_processed": 10,
        "claims_extracted": 5,
        "claims_merged": 1,
        "claims_blocked": 0,
        "claims_flagged": 0,
        "llm_failures": 0,
        "parse_or_empty": 0,
        "duration_s": 1.5,
    }


def _fake_run_extract_batch_empty(**kwargs):
    return {
        "success": True,
        "returncode": 0,
        "parsed": {},
        "evidence_processed": 0,
        "claims_extracted": 0,
        "claims_merged": 0,
        "claims_blocked": 0,
        "claims_flagged": 0,
        "llm_failures": 0,
        "parse_or_empty": 0,
        "duration_s": 0.1,
    }


def _fake_run_extract_batch_fail(**kwargs):
    return {
        "success": False,
        "returncode": 1,
        "stdout": "",
        "stderr": "LLM connection failed",
    }


def test_batch_extraction_stops_on_empty(tmp_path: Path) -> None:
    call_count = 0

    def mock_extract(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count <= 2:
            return _fake_run_extract_batch(**kwargs)
        return _fake_run_extract_batch_empty(**kwargs)

    with patch("scripts.run_batch_extraction._run_extract_batch", side_effect=mock_extract):
        report = run_batch_extraction(
            batch_size=10,
            max_batches=0,
            output_dir=tmp_path / "reports",
        )

    assert report["totals"]["batches_run"] == 3
    assert report["totals"]["evidence_processed"] == 20
    assert report["totals"]["claims_extracted"] == 10
    assert report["exit_reason"] == "no_more_evidence"

    # Verify report file written
    report_files = list((tmp_path / "reports").glob("batch_*.json"))
    assert len(report_files) == 1
    saved = json.loads(report_files[0].read_text(encoding="utf-8"))
    assert saved["totals"]["evidence_processed"] == 20


def test_batch_extraction_stops_on_max_batches(tmp_path: Path) -> None:
    with patch("scripts.run_batch_extraction._run_extract_batch", side_effect=_fake_run_extract_batch):
        report = run_batch_extraction(
            batch_size=10,
            max_batches=3,
            output_dir=tmp_path / "reports",
        )

    assert report["totals"]["batches_run"] == 3
    assert report["exit_reason"] == "max_batches_reached"


def test_batch_extraction_stops_on_failure(tmp_path: Path) -> None:
    call_count = 0

    def mock_extract(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _fake_run_extract_batch(**kwargs)
        return _fake_run_extract_batch_fail(**kwargs)

    with patch("scripts.run_batch_extraction._run_extract_batch", side_effect=mock_extract):
        report = run_batch_extraction(
            batch_size=10,
            max_batches=5,
            output_dir=tmp_path / "reports",
        )

    assert report["totals"]["batches_run"] == 2
    assert report["totals"]["evidence_processed"] == 10
    assert report["exit_reason"] == "batch_failed"
    assert report["batches"][1]["success"] is False


def test_batch_extraction_totals_accumulate(tmp_path: Path) -> None:
    with patch("scripts.run_batch_extraction._run_extract_batch", side_effect=_fake_run_extract_batch):
        report = run_batch_extraction(
            batch_size=10,
            max_batches=5,
            output_dir=tmp_path / "reports",
        )

    t = report["totals"]
    assert t["batches_run"] == 5
    assert t["evidence_processed"] == 50
    assert t["claims_extracted"] == 25
    assert t["claims_merged"] == 5
    assert t["total_duration_s"] >= 0
