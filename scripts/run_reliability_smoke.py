from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
VALID_MODES = ("repo_validation", "read_only_real_db", "temp_db_mutation")
READ_ONLY_REAL_DB_AUDIT_SEMANTICS = (
    "Step ok means the read-only audit command returned a structured payload. "
    "Underlying DB health remains in payload.ok when present, plus db_exists/warnings."
)
REPORT_OK_SEMANTICS = (
    "report.ok means all selected smoke steps satisfied their own contract assertions. "
    "For read_only_real_db, that is audit visibility, not a clean-health guarantee."
)
REQUIRED_SEEDED_GROUNDED_CLAIM_IDS = {"claim-001"}
REQUIRED_SEEDED_GROUNDED_EVIDENCE_IDS = {"ev-001"}


@dataclass
class StepResult:
    step_id: str
    ok: bool
    duration_ms: int
    mode: str
    command: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@lru_cache(maxsize=1)
def load_runtime() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "src"))

    from typer.testing import CliRunner

    from openeternal.cli.app import app
    from openeternal.infrastructure.db.connection import open_session
    from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM, EvidenceORM
    from openeternal.interfaces.mcp import server as mcp_server

    return {
        "runner": CliRunner(),
        "app": app,
        "open_session": open_session,
        "EvidenceORM": EvidenceORM,
        "ClaimORM": ClaimORM,
        "ClaimRelationORM": ClaimRelationORM,
        "mcp_server": mcp_server,
    }


def load_simple_task(path: Path) -> dict[str, Any]:
    task: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith(" "):
            current_list_key = None
            if line.endswith(":"):
                key = line[:-1].strip()
                task[key] = []
                current_list_key = key
                continue
            key, value = line.split(":", maxsplit=1)
            task[key.strip()] = value.strip()
            continue
        if current_list_key and stripped.startswith("- "):
            task[current_list_key].append(stripped[2:].strip())
    return task


def load_contracts(task: dict[str, Any], fallback_contract: Path) -> list[dict[str, str]]:
    contract_paths = task.get("contracts") or [str(fallback_contract)]
    contracts: list[dict[str, str]] = []
    for contract_path in contract_paths:
        raw_path = Path(contract_path)
        resolved = (ROOT / raw_path).resolve() if not raw_path.is_absolute() else raw_path
        contracts.append(
            {
                "path": str(resolved),
                "content": resolved.read_text(encoding="utf-8"),
            }
        )
    return contracts


def parse_json_output(text: str) -> Any:
    return json.loads(text) if text.strip() else None


def invoke_cli(args: list[str]) -> tuple[Any, str]:
    runtime = load_runtime()
    runner = runtime["runner"]
    app = runtime["app"]
    result = runner.invoke(app, args)
    if result.exit_code != 0:
        raise RuntimeError(
            "CLI failed for "
            f"{' '.join(args)} (exit={result.exit_code}): "
            f"{result.stdout or result.exception}"
        )
    payload = parse_json_output(result.stdout)
    return payload, result.stdout


def strip_ansi(text: str) -> str:
    """Remove ANSI styling so output contracts compare plain text.

    Typer forces terminal mode when GITHUB_ACTIONS is set and then styles
    tokens inside option names, which breaks substring assertions in CI.
    """
    return _ANSI_RE.sub("", text)


def run_python_script(relative_path: str) -> dict[str, Any]:
    script_path = ROOT / relative_path
    result = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            result.stdout.strip() or result.stderr.strip() or f"{relative_path} failed"
        )
    return {
        "script": relative_path,
        "stdout": result.stdout.strip(),
    }


def seed_temp_memory_graph_data(db_path: Path) -> None:
    runtime = load_runtime()
    open_session = runtime["open_session"]
    evidence_orm = runtime["EvidenceORM"]
    claim_orm = runtime["ClaimORM"]
    claim_relation_orm = runtime["ClaimRelationORM"]
    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                evidence_orm(
                    id="ev-001",
                    content="John is only available after lunch today",
                    source="seed://ev-001",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                evidence_orm(
                    id="ev-101",
                    content="Alice has two collaborators",
                    source="seed://ev-101",
                    captured_at="2026-04-04T00:00:00Z",
                    ingested_at="2026-04-04T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:alice"]}',
                    is_deleted=0,
                ),
                evidence_orm(
                    id="ev-102",
                    content="Jane works directly with Alice",
                    source="seed://ev-102",
                    captured_at="2026-04-04T00:00:01Z",
                    ingested_at="2026-04-04T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                evidence_orm(
                    id="ev-103",
                    content="Alice and Bob share one project",
                    source="seed://ev-103",
                    captured_at="2026-04-04T00:00:02Z",
                    ingested_at="2026-04-04T00:00:02Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                evidence_orm(
                    id="ev-104",
                    content="Alice and Bob share another project",
                    source="seed://ev-104",
                    captured_at="2026-04-04T00:00:03Z",
                    ingested_at="2026-04-04T00:00:03Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                evidence_orm(
                    id="ev-105",
                    content="Carol contradicts Alice's availability",
                    source="seed://ev-105",
                    captured_at="2026-04-04T00:00:04Z",
                    ingested_at="2026-04-04T00:00:04Z",
                    type="text",
                    metadata_json='{"people":["person:carol"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                claim_orm(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John is only available after lunch today",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-03T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane coordinates John's calendar",
                    confidence=0.8,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-03T00:01:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-003",
                    claim_type="project",
                    entity_key="user.project.calendar_management",
                    content="John's schedule is part of calendar management work",
                    confidence=0.82,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-03T00:01:30Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-101",
                    claim_type="person_attribute",
                    entity_key="person:alice",
                    content="Alice has two collaborators",
                    confidence=0.9,
                    evidence_ids='["ev-101"]',
                    state="active",
                    created_at="2026-04-04T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-102",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane works directly with Alice",
                    confidence=0.5,
                    evidence_ids='["ev-102"]',
                    state="active",
                    created_at="2026-04-04T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-103",
                    claim_type="relation",
                    entity_key="user.relation.bob_project_one",
                    content="Alice and Bob share one project",
                    confidence=0.95,
                    evidence_ids='["ev-103"]',
                    state="active",
                    created_at="2026-04-04T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-104",
                    claim_type="relation",
                    entity_key="user.relation.bob_project_two",
                    content="Alice and Bob share another project",
                    confidence=0.99,
                    evidence_ids='["ev-104"]',
                    state="active",
                    created_at="2026-04-04T00:00:03Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_orm(
                    id="claim-105",
                    claim_type="person_attribute",
                    entity_key="person:carol",
                    content="Carol contradicts Alice's availability",
                    confidence=0.4,
                    evidence_ids='["ev-105"]',
                    state="active",
                    created_at="2026-04-04T00:00:04Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=0,
                ),
                claim_relation_orm(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids='["ev-001"]',
                    inferred_by="system",
                    created_at="2026-04-03T00:02:00Z",
                    updated_at="2026-04-03T00:02:00Z",
                ),
                claim_relation_orm(
                    id="rel-101",
                    source_claim_id="claim-101",
                    target_claim_id="claim-102",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-101","ev-102"]',
                    inferred_by="system",
                    created_at="2026-04-04T00:00:04Z",
                    updated_at="2026-04-04T00:00:04Z",
                ),
                claim_relation_orm(
                    id="rel-102",
                    source_claim_id="claim-101",
                    target_claim_id="claim-103",
                    relation_type="RELATED_TO",
                    confidence=0.95,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at="2026-04-04T00:00:05Z",
                    updated_at="2026-04-04T00:00:05Z",
                ),
                claim_relation_orm(
                    id="rel-103",
                    source_claim_id="claim-101",
                    target_claim_id="claim-104",
                    relation_type="RELATED_TO",
                    confidence=0.99,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at="2026-04-04T00:00:06Z",
                    updated_at="2026-04-04T00:00:06Z",
                ),
                claim_relation_orm(
                    id="rel-104",
                    source_claim_id="claim-101",
                    target_claim_id="claim-105",
                    relation_type="CONTRADICTS",
                    confidence=0.82,
                    evidence_ids='["ev-101","ev-105"]',
                    inferred_by="system",
                    created_at="2026-04-04T00:00:07Z",
                    updated_at="2026-04-04T00:00:07Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()


@contextmanager
def temp_env(**updates: str) -> Iterator[None]:
    previous = {key: os.environ.get(key) for key in updates}
    try:
        os.environ.update(updates)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def count_person_alias_rows(db_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) FROM person_alias").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def run_step(step_id: str, mode: str, func) -> StepResult:
    started = time.perf_counter()
    try:
        details = func()
        return StepResult(
            step_id=step_id,
            ok=True,
            duration_ms=int((time.perf_counter() - started) * 1000),
            mode=mode,
            details=details or {},
            command=(details or {}).get("command"),
        )
    except Exception as err:  # noqa: BLE001
        return StepResult(
            step_id=step_id,
            ok=False,
            duration_ms=int((time.perf_counter() - started) * 1000),
            mode=mode,
            error=str(err),
        )


def selected_modes(raw_modes: list[str] | None) -> tuple[str, ...]:
    if not raw_modes:
        return VALID_MODES
    # Preserve CLI order while de-duplicating repeated flags.
    return tuple(dict.fromkeys(raw_modes))


def build_real_db_audit_details(command: str, payload: dict[str, Any]) -> dict[str, Any]:
    warnings = payload.get("warnings")
    return {
        "command": command,
        "payload": payload,
        "verdict_scope": "audit_visibility",
        "audit_semantics": READ_ONLY_REAL_DB_AUDIT_SEMANTICS,
        "reported_payload_ok": payload.get("ok"),
        "reported_db_exists": payload.get("db_exists"),
        "reported_warning_count": len(warnings) if isinstance(warnings, list) else None,
    }


def assert_seeded_grounded_answer_contract(
    answer_contract: dict[str, Any] | None,
    *,
    surface: str,
) -> None:
    if not isinstance(answer_contract, dict):
        raise AssertionError(f"{surface} missing answer_contract block: {answer_contract!r}")
    if answer_contract.get("mode") != "grounded":
        raise AssertionError(f"{surface} answer_contract must stay grounded: {answer_contract}")
    if answer_contract.get("reason_codes") != []:
        raise AssertionError(
            f"{surface} grounded answer_contract reason_codes must stay empty: {answer_contract}"
        )
    grounded_evidence_ids = answer_contract.get("grounded_evidence_ids")
    if not isinstance(grounded_evidence_ids, list):
        raise AssertionError(
            f"{surface} grounded_evidence_ids must stay machine-assertable: {answer_contract}"
        )
    missing_evidence_ids = REQUIRED_SEEDED_GROUNDED_EVIDENCE_IDS.difference(
        grounded_evidence_ids
    )
    if missing_evidence_ids:
        raise AssertionError(
            f"{surface} grounded_evidence_ids missing seeded support "
            f"{sorted(missing_evidence_ids)}: {answer_contract}"
        )
    grounded_claim_ids = answer_contract.get("grounded_claim_ids")
    if not isinstance(grounded_claim_ids, list):
        raise AssertionError(
            f"{surface} grounded_claim_ids must stay machine-assertable: {answer_contract}"
        )
    missing_claim_ids = REQUIRED_SEEDED_GROUNDED_CLAIM_IDS.difference(grounded_claim_ids)
    if missing_claim_ids:
        raise AssertionError(
            f"{surface} grounded_claim_ids missing seeded support {sorted(missing_claim_ids)}: "
            f"{answer_contract}"
        )
    if answer_contract.get("speculative_claim_ids") != []:
        raise AssertionError(
            f"{surface} grounded answer_contract should not expose speculative claims: "
            f"{answer_contract}"
        )
    if answer_contract.get("speculative_notes") != []:
        raise AssertionError(
            f"{surface} grounded answer_contract should not expose speculative notes: "
            f"{answer_contract}"
        )
    if answer_contract.get("conflict_detected") is not False:
        raise AssertionError(
            f"{surface} grounded answer_contract should stay conflict-free: {answer_contract}"
        )
    if answer_contract.get("conflict_receipt") is not None:
        raise AssertionError(
            f"{surface} grounded answer_contract conflict receipt should stay null: "
            f"{answer_contract}"
        )


def assert_seeded_memory_audit_surface(
    payload: dict[str, Any],
    *,
    surface: str,
    expected_access_count: int,
) -> None:
    memory_audit = payload.get("memory_audit")
    if not isinstance(memory_audit, dict):
        raise AssertionError(f"{surface} missing top-level memory_audit block: {payload}")
    if memory_audit.get("scope") != "visible_claims_only":
        raise AssertionError(f"{surface} memory_audit scope drifted: {payload}")
    claims = payload.get("claims")
    if not isinstance(claims, list) or not claims:
        raise AssertionError(f"{surface} missing claims payload for memory_audit: {payload}")
    if memory_audit.get("visible_claim_count") != len(claims):
        raise AssertionError(
            f"{surface} visible_claim_count drifted from claims window: {payload}"
        )
    audited_claim = next(
        (claim for claim in claims if claim.get("id") == "claim-memory-audit"),
        None,
    )
    if audited_claim is None:
        raise AssertionError(f"{surface} missing seeded eligible claim: {payload}")
    claim_audit = audited_claim.get("memory_audit")
    if not isinstance(claim_audit, dict):
        raise AssertionError(f"{surface} missing claim-level memory_audit block: {payload}")
    if claim_audit.get("eligible_actions") != ["promote", "demote"]:
        raise AssertionError(f"{surface} eligible_actions drifted on seeded claim: {payload}")
    if audited_claim.get("access_count") != expected_access_count:
        raise AssertionError(
            f"{surface} seeded claim access_count drifted under read-only audit: {payload}"
        )
    promote_action = claim_audit.get("actions", {}).get("promote", {})
    if promote_action.get("eligible") is not True:
        raise AssertionError(f"{surface} promote action lost eligibility: {payload}")
    if promote_action.get("suggested_next_level") != "long_term":
        raise AssertionError(f"{surface} promote suggested_next_level drifted: {payload}")
    promote_basis = promote_action.get("decision_basis")
    if not isinstance(promote_basis, dict):
        raise AssertionError(f"{surface} promote action lost decision_basis: {payload}")
    if promote_basis.get("access_count") != expected_access_count:
        raise AssertionError(f"{surface} promote decision_basis access_count drifted: {payload}")
    demote_action = claim_audit.get("actions", {}).get("demote", {})
    if demote_action.get("eligible") is not True:
        raise AssertionError(f"{surface} demote action lost eligibility: {payload}")
    if demote_action.get("suggested_next_level") != "session":
        raise AssertionError(f"{surface} demote suggested_next_level drifted: {payload}")
    if memory_audit.get("auto_promoted_claim_count") != 0:
        raise AssertionError(
            f"{surface} should stay read-only under track_access=False: {payload}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the OpenEternal reliability smoke harness.")
    parser.add_argument(
        "--task",
        default=str(ROOT / "evals" / "tasks" / "reliability-smoke.yaml"),
        help="Path to the task YAML file.",
    )
    parser.add_argument(
        "--contract",
        default=str(ROOT / "evals" / "contracts" / "reliability-smoke.md"),
        help="Path to the contract markdown file.",
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "evals" / "reports" / "reliability-smoke-latest.json"),
        help="Path to the JSON report.",
    )
    parser.add_argument(
        "--mode",
        action="append",
        choices=VALID_MODES,
        help="Only run the specified smoke mode. Repeat to run multiple modes.",
    )
    parser.add_argument(
        "--no-output",
        action="store_true",
        help="Do not write a JSON report file; print only the final summary.",
    )
    args = parser.parse_args()

    task_path = Path(args.task).resolve()
    contract_path = Path(args.contract).resolve()
    output_path = Path(args.output).resolve()
    active_mode_order = selected_modes(args.mode)
    active_modes = set(active_mode_order)

    task = load_simple_task(task_path)
    contracts = load_contracts(task, contract_path)
    steps: list[StepResult] = []

    if "repo_validation" in active_modes:
        steps.append(
            run_step(
                "doc-governance-repo",
                "repo_validation",
                lambda: {
                    "command": (
                        "python scripts/check_doc_sync.py && "
                        "python scripts/check_plan_links.py"
                    ),
                    "checks": [
                        run_python_script("scripts/check_doc_sync.py"),
                        run_python_script("scripts/check_plan_links.py"),
                    ],
                },
            )
        )

    if "read_only_real_db" in active_modes:
        steps.append(
            run_step(
                "db-status-real",
                "read_only_real_db",
                lambda: build_real_db_audit_details(
                    "openeternal db status",
                    _check_real_db_status(),
                ),
            )
        )
        steps.append(
            run_step(
                "db-doctor-real",
                "read_only_real_db",
                lambda: build_real_db_audit_details(
                    "openeternal db doctor",
                    _check_real_db_doctor(),
                ),
            )
        )

    if "temp_db_mutation" in active_modes:
        # The data directory must live under $HOME or the cwd; /tmp is not.
        temp_dir = Path(mkdtemp(prefix="openeternal-eval-", dir=Path.home()))
        runtime = load_runtime()
        runner = runtime["runner"]
        app = runtime["app"]
        mcp_server = runtime["mcp_server"]
        temp_db = temp_dir / "db" / "openeternal.db"
        alias_path = temp_dir / "people_aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John", "约翰"],
                    "person:alice": ["Alice"],
                    "person:jane": ["Jane"],
                    "person:bob": ["Bob"],
                    "person:carol": ["Carol"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        def _migrate_temp() -> dict[str, Any]:
            payload, _ = invoke_cli(["db", "migrate", "--db", str(temp_db)])
            if Path(payload["resolved_db_path"]) != temp_db.resolve():
                raise AssertionError("db migrate did not use the provided temp DB path")
            return {"command": f"openeternal db migrate --db {temp_db}", "payload": payload}

        def _claim_relations_unique_temp() -> dict[str, Any]:
            preflight_before, _ = invoke_cli(
                ["db", "preflight-claim-relations-unique", "--db", str(temp_db), "--strict"]
            )
            if preflight_before["resolved_db_is_canonical"] is not True:
                raise AssertionError(
                    f"temp preflight should treat temp DB as canonical: {preflight_before}"
                )
            if preflight_before["migration_state"] != "ready":
                raise AssertionError(
                    f"expected ready preflight before explicit migration: {preflight_before}"
                )

            migrate_first, _ = invoke_cli(
                ["db", "migrate", "--db", str(temp_db), "--claim-relations-unique"]
            )
            if migrate_first["explicit_migration_gate"]["executed"] is not True:
                raise AssertionError(
                    f"explicit migration did not execute on temp canonical DB: {migrate_first}"
                )
            receipt_first = migrate_first["post_migration_audit"]
            if receipt_first["verification_state"] != "verified":
                raise AssertionError(
                    "explicit migration receipt should report verification_state=verified: "
                    f"{migrate_first}"
                )
            if receipt_first["schema_contract_enforced"] is not True:
                raise AssertionError(
                    "explicit migration receipt should confirm schema_contract_enforced=true: "
                    f"{migrate_first}"
                )

            preflight_after, _ = invoke_cli(
                ["db", "preflight-claim-relations-unique", "--db", str(temp_db), "--strict"]
            )
            if preflight_after["migration_state"] != "already_applied":
                raise AssertionError(
                    "expected already_applied preflight after explicit migration: "
                    f"{preflight_after}"
                )
            if preflight_after["already_applied"] is not True:
                raise AssertionError(
                    f"post-migration preflight missing already_applied=true: {preflight_after}"
                )
            if preflight_after["schema_contract_enforced"] is not True:
                raise AssertionError(
                    "post-migration preflight missing "
                    f"schema_contract_enforced=true: {preflight_after}"
                )

            migrate_second, _ = invoke_cli(
                ["db", "migrate", "--db", str(temp_db), "--claim-relations-unique"]
            )
            gate = migrate_second["explicit_migration_gate"]
            if gate["executed"] is not False or gate["already_applied"] is not True:
                raise AssertionError(
                    "rerun explicit migration should be a no-op already_applied "
                    f"contract: {migrate_second}"
                )
            receipt_second = migrate_second["post_migration_audit"]
            if receipt_second["verification_state"] != "verified":
                raise AssertionError(
                    "rerun explicit migration receipt should stay verified: "
                    f"{migrate_second}"
                )
            if migrate_second["applied_migrations"] != []:
                raise AssertionError(
                    f"rerun explicit migration should not apply new migrations: {migrate_second}"
                )
            return {
                "command": (
                    "openeternal db preflight-claim-relations-unique --strict && "
                    f"openeternal db migrate --db {temp_db} --claim-relations-unique"
                ),
                "preflight_before": preflight_before,
                "migrate_first": migrate_first,
                "preflight_after": preflight_after,
                "migrate_second": migrate_second,
            }

        def _import_aliases_temp() -> dict[str, Any]:
            result = runner.invoke(
                app,
                [
                    "identity",
                    "import-aliases",
                    "--path",
                    str(alias_path),
                    "--db",
                    str(temp_db),
                ],
            )
            if result.exit_code != 0:
                raise RuntimeError(result.stdout or result.exception)
            alias_count = count_person_alias_rows(temp_db)
            if alias_count < 2:
                raise AssertionError(f"person_alias import too low: {alias_count}")
            return {
                "command": (
                    "openeternal identity import-aliases "
                    f"--path {alias_path} --db {temp_db}"
                ),
                "stdout": result.stdout.strip(),
                "person_alias_count": alias_count,
            }

        def _recall_session_temp() -> dict[str, Any]:
            seed_temp_memory_graph_data(temp_db)
            add_payload, _ = invoke_cli(
                [
                    "memory",
                    "session-add",
                    "--session-id",
                    "sess-001",
                    "--user-id",
                    "user:default",
                    "--content",
                    "John is only available after lunch today",
                    "--ttl-minutes",
                    "120",
                    "--db",
                    str(temp_db),
                ]
            )
            recall_payload, _ = invoke_cli(
                [
                    "recall",
                    "person",
                    "--name",
                    "John",
                    "--db",
                    str(temp_db),
                    "--format",
                    "json",
                    "--include-session",
                    "--session-id",
                    "sess-001",
                    "--user-id",
                    "user:default",
                ]
            )
            memories = recall_payload["session_memories"]
            if recall_payload["person_key"] != "person:john":
                raise AssertionError("recall did not resolve alias to person:john")
            if not memories or memories[0]["content"] != "John is only available after lunch today":
                raise AssertionError("recall did not return the session memory payload")
            assert_seeded_grounded_answer_contract(
                recall_payload.get("answer_contract"),
                surface="CLI recall success path",
            )
            return {
                "command": (
                    "openeternal recall person "
                    f"--name John --db {temp_db} --include-session"
                ),
                "session_add": add_payload,
                "recall": {
                    "person_key": recall_payload["person_key"],
                    "claim_count": recall_payload["claim_count"],
                    "session_memory_count": recall_payload["session_memory_count"],
                    "answer_contract": recall_payload["answer_contract"],
                },
            }

        def _recall_memory_audit_temp() -> dict[str, Any]:
            runtime = load_runtime()
            open_temp_session = runtime["open_session"]
            claim_orm = runtime["ClaimORM"]

            session = open_temp_session(str(temp_db))
            try:
                existing = session.query(claim_orm).filter_by(id="claim-memory-audit").one_or_none()
                if existing is None:
                    session.add(
                        claim_orm(
                            id="claim-memory-audit",
                            claim_type="person_attribute",
                            entity_key="person:john",
                            content="John keeps the afternoon-availability detail active",
                            confidence=0.95,
                            evidence_ids='["ev-001"]',
                            state="active",
                            created_at="2026-03-01T00:00:00Z",
                            metadata_json="{}",
                            memory_level="working",
                            access_count=5,
                            last_accessed_at="2026-03-01T00:00:00Z",
                        )
                    )
                    session.commit()
            finally:
                session.close()

            payload, _ = invoke_cli(
                [
                    "recall",
                    "person",
                    "--name",
                    "John",
                    "--db",
                    str(temp_db),
                    "--format",
                    "json",
                    "--show-memory-audit",
                    "--no-track-access",
                ]
            )
            assert_seeded_memory_audit_surface(
                payload,
                surface="CLI recall memory_audit success path",
                expected_access_count=5,
            )
            memory_audit = payload["memory_audit"]
            audited_claim = next(
                claim for claim in payload["claims"] if claim.get("id") == "claim-memory-audit"
            )
            claim_audit = audited_claim["memory_audit"]
            eligible_actions = claim_audit["eligible_actions"]
            promote_action = claim_audit["actions"]["promote"]
            demote_action = claim_audit["actions"]["demote"]

            rejection = runner.invoke(
                app,
                [
                    "recall",
                    "person",
                    "--name",
                    "John",
                    "--db",
                    str(temp_db),
                    "--graph",
                    "--show-memory-audit",
                ],
            )
            if rejection.exit_code == 0:
                raise AssertionError(
                    "recall memory audit graph boundary unexpectedly succeeded"
                )
            rejection_output = strip_ansi(rejection.output or "")
            if (
                "--show-memory-audit" not in rejection_output
                or "supported without" not in rejection_output
                or "--graph" not in rejection_output
            ):
                raise AssertionError(
                    "recall memory audit graph boundary message drifted: "
                    f"{rejection_output}"
                )
            session = open_temp_session(str(temp_db))
            try:
                seeded_claim = (
                    session.query(claim_orm)
                    .filter_by(id="claim-memory-audit")
                    .one_or_none()
                )
                if seeded_claim is not None:
                    session.delete(seeded_claim)
                    session.commit()
            finally:
                session.close()
            return {
                "command": (
                    "openeternal recall person "
                    f"--name John --db {temp_db} --show-memory-audit --no-track-access"
                ),
                "payload": {
                    "person_key": payload["person_key"],
                    "visible_claim_count": memory_audit["visible_claim_count"],
                    "eligible_actions": eligible_actions,
                    "promote_next_level": promote_action["suggested_next_level"],
                    "demote_next_level": demote_action["suggested_next_level"],
                    "auto_promoted_claim_count": memory_audit["auto_promoted_claim_count"],
                },
                "graph_boundary_rejected": True,
            }

        def _graph_duplicate_relation_write_temp() -> dict[str, Any]:
            runtime = load_runtime()
            open_temp_session = runtime["open_session"]
            claim_relation_orm = runtime["ClaimRelationORM"]

            first_payload, _ = invoke_cli(
                [
                    "graph",
                    "link",
                    "--from-claim-id",
                    "claim-001",
                    "--to-claim-id",
                    "claim-002",
                    "--relation",
                    "RELATED_TO",
                    "--confidence",
                    "0.95",
                    "--evidence",
                    "ev-smoke-graph-001",
                    "--db",
                    str(temp_db),
                ]
            )
            second_payload, _ = invoke_cli(
                [
                    "graph",
                    "link",
                    "--from-claim-id",
                    "claim-001",
                    "--to-claim-id",
                    "claim-002",
                    "--relation",
                    "RELATED_TO",
                    "--confidence",
                    "0.95",
                    "--evidence",
                    "ev-smoke-graph-002",
                    "--db",
                    str(temp_db),
                ]
            )
            if first_payload["created"] is not False or first_payload["updated"] is not True:
                raise AssertionError(
                    "duplicate graph link on migrated temp DB should update existing relation: "
                    f"{first_payload}"
                )
            if second_payload["created"] is not False or second_payload["updated"] is not True:
                raise AssertionError(
                    "second duplicate graph link on migrated temp DB should still update "
                    f"existing relation: {second_payload}"
                )
            relation = second_payload["relation"]
            if relation["id"] != "rel-001":
                raise AssertionError(f"duplicate graph link rewrote relation id: {relation}")
            if relation["inferred_by"] != "user":
                raise AssertionError(
                    f"duplicate graph link did not preserve user write semantics: {relation}"
                )
            if relation["evidence_ids"] != [
                "ev-001",
                "ev-smoke-graph-001",
                "ev-smoke-graph-002",
            ]:
                raise AssertionError(
                    "duplicate graph link did not merge provenance as expected: "
                    f"{relation}"
                )

            verify_session = open_temp_session(str(temp_db), readonly=True)
            try:
                stored = (
                    verify_session.query(claim_relation_orm)
                    .filter_by(
                        source_claim_id="claim-001",
                        target_claim_id="claim-002",
                        relation_type="RELATED_TO",
                    )
                    .all()
                )
            finally:
                verify_session.close()
            if len(stored) != 1:
                raise AssertionError(
                    "duplicate graph link should keep exactly one directed-edge row: "
                    f"{len(stored)}"
                )
            return {
                "command": (
                    "openeternal graph link "
                    f"--from-claim-id claim-001 --to-claim-id claim-002 --relation "
                    f"RELATED_TO --db {temp_db}"
                ),
                "first_payload": first_payload,
                "second_payload": second_payload,
            }

        def _memory_operator_surfaces_temp() -> dict[str, Any]:
            runtime = load_runtime()
            open_session = runtime["open_session"]
            claim_orm = runtime["ClaimORM"]

            session = open_session(str(temp_db))
            try:
                existing = (
                    session.query(claim_orm)
                    .filter_by(id="claim-memory-operator")
                    .one_or_none()
                )
                if existing is None:
                    session.add(
                        claim_orm(
                            id="claim-memory-operator",
                            claim_type="person_attribute",
                            entity_key="person:john",
                            content="John prefers afternoon meetings",
                            confidence=0.95,
                            evidence_ids='["ev-001"]',
                            state="active",
                            created_at="2026-04-01T00:00:00Z",
                            metadata_json="{}",
                            memory_level="working",
                            access_count=5,
                            last_accessed_at="2026-04-30T00:00:00Z",
                        )
                    )
                ambiguous = (
                    session.query(claim_orm)
                    .filter_by(id="claim-memory-operator-ambiguous")
                    .one_or_none()
                )
                if ambiguous is None:
                    session.add(
                        claim_orm(
                            id="claim-memory-operator-ambiguous",
                            claim_type="person_attribute",
                            entity_key="person:john",
                            content="John has not been referenced recently",
                            confidence=0.95,
                            evidence_ids='["ev-001"]',
                            state="active",
                            created_at="2026-03-01T00:00:00Z",
                            metadata_json="{}",
                            memory_level="working",
                            access_count=5,
                            last_accessed_at="2026-03-01T00:00:00Z",
                        )
                    )
                cleanup_only = (
                    session.query(claim_orm)
                    .filter_by(id="claim-memory-cleanup")
                    .one_or_none()
                )
                if cleanup_only is None:
                    session.add(
                        claim_orm(
                            id="claim-memory-cleanup",
                            claim_type="person_attribute",
                            entity_key="person:john",
                            content="John archived an old routine detail",
                            confidence=0.4,
                            evidence_ids='["ev-001"]',
                            state="active",
                            created_at="2026-02-01T00:00:00Z",
                            metadata_json="{}",
                            memory_level="working",
                            access_count=1,
                            last_accessed_at="2026-02-15T00:00:00Z",
                        )
                    )
                    session.commit()
            finally:
                session.close()

            inspect_payload, _ = invoke_cli(
                [
                    "memory",
                    "inspect",
                    "--claim-id",
                    "claim-memory-operator",
                    "--now-iso",
                    "2026-05-01T00:00:00Z",
                    "--db",
                    str(temp_db),
                ]
            )
            if inspect_payload["claim_id"] != "claim-memory-operator":
                raise AssertionError(f"unexpected memory inspect payload: {inspect_payload}")
            if "promote" not in inspect_payload["eligible_actions"]:
                raise AssertionError(
                    f"memory inspect did not expose expected promote action: {inspect_payload}"
                )

            candidate_payload, _ = invoke_cli(
                [
                    "memory",
                    "candidates",
                    "--action",
                    "promote",
                    "--now-iso",
                    "2026-05-01T00:00:00Z",
                    "--db",
                    str(temp_db),
                ]
            )
            candidate_ids = [item["claim_id"] for item in candidate_payload["candidates"]]
            if "claim-memory-operator" not in candidate_ids:
                raise AssertionError(
                    "memory candidates did not include expected promote candidate: "
                    f"{candidate_payload}"
                )

            promote_payload, _ = invoke_cli(
                [
                    "memory",
                    "promote-candidates",
                    "--limit",
                    "2",
                    "--now-iso",
                    "2026-05-01T00:00:00Z",
                    "--db",
                    str(temp_db),
                ]
            )
            promoted_ids = [item["claim_id"] for item in promote_payload["promoted"]]
            if "claim-memory-operator" not in promoted_ids:
                raise AssertionError(
                    "memory promote-candidates did not include the expected promoted row: "
                    f"{promote_payload}"
                )
            if promote_payload["skipped_count"] != 1:
                raise AssertionError(
                    "memory promote-candidates did not expose the expected skipped row: "
                    f"{promote_payload}"
                )
            skipped_rows = promote_payload["skipped"]
            if [item["claim_id"] for item in skipped_rows] != ["claim-memory-operator-ambiguous"]:
                raise AssertionError(
                    "memory promote-candidates skipped unexpected rows: "
                    f"{promote_payload}"
                )
            skipped_actions = skipped_rows[0].get("actions", {})
            if skipped_actions.get("promote", {}).get("eligible") is not True:
                raise AssertionError(
                    "memory promote-candidates skipped row lost promote inspection details: "
                    f"{promote_payload}"
                )
            if skipped_actions.get("demote", {}).get("eligible") is not True:
                raise AssertionError(
                    "memory promote-candidates skipped row lost demote inspection details: "
                    f"{promote_payload}"
                )

            cleanup_payload, _ = invoke_cli(
                [
                    "memory",
                    "cleanup",
                    "--level",
                    "working",
                    "--days-no-access",
                    "30",
                    "--now-iso",
                    "2026-05-01T00:00:00Z",
                    "--db",
                    str(temp_db),
                ]
            )
            demoted_ids = [item["claim_id"] for item in cleanup_payload["demoted"]]
            if demoted_ids != ["claim-memory-cleanup"]:
                raise AssertionError(
                    "memory cleanup --level working did not include the expected demoted row: "
                    f"{cleanup_payload}"
                )
            if cleanup_payload["skipped_count"] != 1:
                raise AssertionError(
                    "memory cleanup --level working did not expose the expected skipped row: "
                    f"{cleanup_payload}"
                )
            cleanup_skipped = cleanup_payload["skipped"]
            if [item["claim_id"] for item in cleanup_skipped] != [
                "claim-memory-operator-ambiguous"
            ]:
                raise AssertionError(
                    "memory cleanup --level working skipped unexpected rows: "
                    f"{cleanup_payload}"
                )
            cleanup_skipped_actions = cleanup_skipped[0].get("actions", {})
            if cleanup_skipped_actions.get("promote", {}).get("eligible") is not True:
                raise AssertionError(
                    "memory cleanup --level working skipped row lost promote inspection details: "
                    f"{cleanup_payload}"
                )
            if cleanup_skipped_actions.get("demote", {}).get("eligible") is not True:
                raise AssertionError(
                    "memory cleanup --level working skipped row lost demote inspection details: "
                    f"{cleanup_payload}"
                )

            malformed_commands = [
                [
                    "memory",
                    "inspect",
                    "--claim-id",
                    "claim-memory-operator",
                    "--now-iso",
                    "not-a-timestamp",
                    "--db",
                    str(temp_db),
                ],
                [
                    "memory",
                    "candidates",
                    "--action",
                    "promote",
                    "--now-iso",
                    "not-a-timestamp",
                    "--db",
                    str(temp_db),
                ],
                [
                    "memory",
                    "promote-candidates",
                    "--now-iso",
                    "not-a-timestamp",
                    "--db",
                    str(temp_db),
                ],
                [
                    "memory",
                    "cleanup",
                    "--level",
                    "working",
                    "--now-iso",
                    "not-a-timestamp",
                    "--db",
                    str(temp_db),
                ],
            ]
            for args in malformed_commands:
                result = runner.invoke(app, args)
                if result.exit_code == 0:
                    raise AssertionError(
                        f"malformed --now-iso unexpectedly succeeded for {' '.join(args)}"
                    )
                if "--now-iso must be a valid ISO-8601 timestamp" not in strip_ansi(result.output):
                    raise AssertionError(
                        f"malformed --now-iso error message drifted for {' '.join(args)}: "
                        f"{strip_ansi(result.output)}"
                    )

            return {
                "command": (
                    "openeternal memory inspect --claim-id claim-memory-operator "
                    "--now-iso 2026-05-01T00:00:00Z "
                    f"--db {temp_db}"
                ),
                "inspect": {
                    "claim_id": inspect_payload["claim_id"],
                    "eligible_actions": inspect_payload["eligible_actions"],
                },
                "promotion_candidates": {
                    "count": candidate_payload["count"],
                    "claim_ids": candidate_ids,
                },
                "promote_candidates": {
                    "promoted_count": promote_payload["promoted_count"],
                    "claim_ids": promoted_ids,
                    "skipped_count": promote_payload["skipped_count"],
                    "skipped_claim_ids": [item["claim_id"] for item in skipped_rows],
                },
                "cleanup_working": {
                    "demoted_count": cleanup_payload["demoted_count"],
                    "claim_ids": demoted_ids,
                    "skipped_count": cleanup_payload["skipped_count"],
                    "skipped_claim_ids": [item["claim_id"] for item in cleanup_skipped],
                },
                "malformed_now_iso": "rejected",
            }

        def _graph_neighbors_temp() -> dict[str, Any]:
            payload, _ = invoke_cli(
                [
                    "graph",
                    "neighbors",
                    "--claim-id",
                    "claim-001",
                    "--depth",
                    "1",
                    "--json",
                    "--db",
                    str(temp_db),
                ]
            )
            if payload["count"] != 1:
                raise AssertionError(f"expected 1 graph relation, got {payload['count']}")
            return {
                "command": (
                    "openeternal graph neighbors "
                    f"--claim-id claim-001 --depth 1 --db {temp_db}"
                ),
                "payload": payload,
            }

        def _graph_explain_temp() -> dict[str, Any]:
            payload, _ = invoke_cli(
                [
                    "graph",
                    "explain",
                    "--claim-id",
                    "claim-001",
                    "--depth",
                    "1",
                    "--db",
                    str(temp_db),
                ]
            )
            if payload["count"] != 1:
                raise AssertionError(f"expected 1 graph explanation, got {payload['count']}")
            explanation = payload["explanations"][0]
            required_keys = {
                "relation",
                "direction",
                "source_claim",
                "target_claim",
                "explanation",
                "distance",
                "support_mode",
                "support_note",
            }
            missing = required_keys.difference(explanation.keys())
            if missing:
                raise AssertionError(
                    f"graph explain payload missing required keys: {sorted(missing)}"
                )
            if explanation["relation"]["id"] != "rel-001":
                raise AssertionError(f"unexpected graph explain relation: {explanation}")
            if explanation["direction"] != "out" or explanation["distance"] != 1:
                raise AssertionError(f"unexpected graph explain traversal metadata: {explanation}")
            if explanation["support_mode"] != "speculative":
                raise AssertionError(f"unexpected graph explain support mode: {explanation}")
            return {
                "command": (
                    "openeternal graph explain "
                    f"--claim-id claim-001 --depth 1 --db {temp_db}"
                ),
                "payload": payload,
            }

        def _graph_paths_temp() -> dict[str, Any]:
            runtime = load_runtime()
            open_session = runtime["open_session"]
            claim_relation_orm = runtime["ClaimRelationORM"]

            session = open_session(str(temp_db))
            try:
                existing = (
                    session.query(claim_relation_orm)
                    .filter(claim_relation_orm.id == "rel-002")
                    .one_or_none()
                )
                if existing is None:
                    session.add(
                        claim_relation_orm(
                            id="rel-002",
                            source_claim_id="claim-002",
                            target_claim_id="claim-003",
                            relation_type="IMPLIES",
                            confidence=0.75,
                            evidence_ids='["ev-001"]',
                            inferred_by="system",
                            created_at="2026-04-03T00:03:00Z",
                            updated_at="2026-04-03T00:03:00Z",
                        )
                    )
                    session.commit()
            finally:
                session.close()

            payload, _ = invoke_cli(
                [
                    "graph",
                    "paths",
                    "--from-claim-id",
                    "claim-001",
                    "--to-claim-id",
                    "claim-003",
                    "--depth",
                    "3",
                    "--db",
                    str(temp_db),
                ]
            )
            if payload["path_count"] != 1:
                raise AssertionError(f"expected 1 graph path, got {payload}")
            path = payload["paths"][0]
            required_keys = {
                "rank",
                "path_index",
                "hop_count",
                "path_confidence",
                "node_path",
                "relation_path",
                "relation_ids",
                "support_mode",
                "support_note",
                "summary",
                "steps",
            }
            missing = required_keys.difference(path.keys())
            if missing:
                raise AssertionError(
                    f"graph paths payload missing required keys: {sorted(missing)}"
                )
            if path["rank"] != 1 or path["hop_count"] != 2:
                raise AssertionError(f"unexpected graph path ranking metadata: {path}")
            if path["node_path"] != ["claim-001", "claim-002", "claim-003"]:
                raise AssertionError(f"unexpected graph node path: {path}")
            if path["relation_path"] != ["RELATED_TO", "IMPLIES"]:
                raise AssertionError(f"unexpected graph relation path: {path}")
            if path["relation_ids"] != ["rel-001", "rel-002"]:
                raise AssertionError(f"unexpected graph relation ids: {path}")
            if path["support_mode"] != "speculative":
                raise AssertionError(f"unexpected graph path support mode: {path}")
            if path["steps"][0]["support_mode"] != "speculative":
                raise AssertionError(f"unexpected graph path step support mode: {path}")
            if [step["traversal_direction"] for step in path["steps"]] != [
                "forward",
                "forward",
            ]:
                raise AssertionError(f"unexpected graph path traversal direction: {path}")
            return {
                "command": (
                    "openeternal graph paths "
                    f"--from-claim-id claim-001 --to-claim-id claim-003 --depth 3 --db {temp_db}"
                ),
                "payload": payload,
            }

        def _mcp_graph_paths_temp() -> dict[str, Any]:
            with temp_env(OPENETERNAL_DB_PATH=str(temp_db)):
                payload = mcp_server.eternal_graph_paths(
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    depth=3,
                    max_paths=5,
                )
            if payload["success"] is not True:
                raise AssertionError(f"MCP graph paths failed on temp DB: {payload}")
            if payload["path_count"] != 1:
                raise AssertionError(f"MCP graph paths returned unexpected path count: {payload}")
            if payload["paths"][0]["relation_ids"] != ["rel-001", "rel-002"]:
                raise AssertionError(f"MCP graph paths returned unexpected relation ids: {payload}")
            if payload["paths"][0]["support_mode"] != "speculative":
                raise AssertionError(f"MCP graph paths returned unexpected support mode: {payload}")
            if [step["traversal_direction"] for step in payload["paths"][0]["steps"]] != [
                "forward",
                "forward",
            ]:
                raise AssertionError(
                    f"MCP graph paths returned unexpected step direction: {payload}"
                )
            return {
                "command": (
                    "mcp_server.eternal_graph_paths("
                    "source_claim_id='claim-001', target_claim_id='claim-003', depth=3)"
                ),
                "payload": payload,
            }

        def _recall_timeline_temp() -> dict[str, Any]:
            added_payload, _ = invoke_cli(
                [
                    "memory",
                    "session-add",
                    "--session-id",
                    "sess-001",
                    "--user-id",
                    "user:default",
                    "--content",
                    "Yesterday scheduling note",
                    "--ttl-minutes",
                    "2880",
                    "--db",
                    str(temp_db),
                ]
            )
            conn = sqlite3.connect(temp_db)
            try:
                conn.execute(
                    "UPDATE session_memories SET created_at = ? WHERE id = ?",
                    ("2026-04-02T00:00:00Z", added_payload["id"]),
                )
                conn.commit()
            finally:
                conn.close()
            payload, _ = invoke_cli(
                [
                    "recall",
                    "person",
                    "--name",
                    "John",
                    "--db",
                    str(temp_db),
                    "--format",
                    "json",
                    "--timeline",
                    "--include-session",
                    "--session-id",
                    "sess-001",
                    "--user-id",
                    "user:default",
                    "--limit-session-memories",
                    "1",
                ]
            )
            timeline = payload.get("timeline") or []
            if not timeline:
                raise AssertionError("recall timeline returned no buckets")
            evidence_bucket = next(
                (bucket for bucket in timeline if "ev-001" in bucket.get("evidence_ids", [])),
                None,
            )
            if evidence_bucket is None:
                raise AssertionError(f"timeline buckets missing evidence provenance: {timeline}")
            if "claim-001" not in evidence_bucket.get("claim_ids", []):
                raise AssertionError(
                    f"timeline evidence bucket missing supporting claim id: {evidence_bucket}"
                )
            if "timeline_bucket_count" not in payload:
                raise AssertionError("recall timeline payload missing timeline_bucket_count")
            if payload.get("session_memory_count") != 2:
                raise AssertionError(f"unexpected total session memory count: {payload}")
            visible_session_memories = payload.get("session_memories") or []
            if len(visible_session_memories) != 1:
                raise AssertionError(f"expected one visible session memory: {payload}")
            older_bucket = next(
                (bucket for bucket in timeline if bucket.get("bucket") == "2026-04-02"),
                None,
            )
            if older_bucket is None:
                raise AssertionError(
                    f"timeline buckets missing hidden session-memory support: {timeline}"
                )
            if older_bucket.get("session_memory_ids") != [added_payload["id"]]:
                raise AssertionError(
                    f"unexpected hidden session-memory bucket contract: {older_bucket}"
                )
            return {
                "command": (
                    "openeternal recall person "
                    f"--name John --db {temp_db} --timeline "
                    "--include-session --limit-session-memories 1"
                ),
                "payload": {
                    "timeline_bucket_count": payload["timeline_bucket_count"],
                    "evidence_bucket": evidence_bucket,
                    "older_bucket": older_bucket,
                },
            }

        def _recall_graph_timeline_markdown_temp() -> dict[str, Any]:
            result = runner.invoke(
                app,
                [
                    "recall",
                    "person",
                    "--name",
                    "Alice",
                    "--db",
                    str(temp_db),
                    "--graph",
                    "--timeline",
                    "--format",
                    "markdown",
                ],
            )
            if result.exit_code != 0:
                raise RuntimeError(result.stdout or result.exception)
            stdout = result.stdout
            if "## Timeline" not in stdout:
                raise AssertionError(f"graph timeline markdown missing timeline section: {stdout}")
            if not re.search(
                r"^- 2026-04-04 \(evidence: \d+, claims: \d+, session: \d+\) "
                r"Alice has two collaborators$",
                stdout,
                re.MULTILINE,
            ):
                raise AssertionError(
                    "graph timeline markdown missing readable timeline row: "
                    f"{stdout}"
                )
            if "support_mode: speculative" not in stdout:
                raise AssertionError(
                    "graph timeline markdown did not keep speculative graph framing: "
                    f"{stdout}"
                )
            return {
                "command": (
                    "openeternal recall person "
                    f"--name Alice --db {temp_db} --graph --timeline --format markdown"
                ),
                "payload": {
                    "has_timeline_section": True,
                    "has_readable_timeline_row": True,
                    "has_speculative_graph_framing": True,
                },
            }

        def _recall_category_suggestions_temp() -> dict[str, Any]:
            payload, _ = invoke_cli(
                [
                    "recall",
                    "person",
                    "--name",
                    "John",
                    "--db",
                    str(temp_db),
                    "--format",
                    "json",
                    "--suggest-categories",
                ]
            )
            suggestions = payload.get("category_suggestions") or []
            if len(suggestions) != 1:
                raise AssertionError(
                    f"expected exactly one category suggestion in smoke fixture, got {suggestions}"
                )
            suggestion = suggestions[0]
            required_keys = {
                "entity_key",
                "category_type",
                "label",
                "support_claim_ids",
                "support_evidence_ids",
                "support_claim_count",
                "support_evidence_count",
                "reason",
                "action_hint",
            }
            missing = required_keys.difference(suggestion.keys())
            if missing:
                raise AssertionError(
                    "category suggestion missing required keys: "
                    f"{sorted(missing)}"
                )
            if suggestion["entity_key"] != "user.project.calendar_management":
                raise AssertionError(f"unexpected suggestion entity key: {suggestion}")
            if suggestion["category_type"] != "project":
                raise AssertionError(f"unexpected category type: {suggestion}")
            if suggestion["support_claim_ids"] != ["claim-003"]:
                raise AssertionError(f"unexpected support claim ids: {suggestion}")
            if suggestion["support_evidence_ids"] != ["ev-001"]:
                raise AssertionError(f"unexpected support evidence ids: {suggestion}")
            if suggestion["support_claim_count"] != 1 or suggestion["support_evidence_count"] != 1:
                raise AssertionError(f"unexpected support counts: {suggestion}")
            return {
                "command": (
                    "openeternal recall person "
                    f"--name John --db {temp_db} --suggest-categories"
                ),
                "payload": {"category_suggestions": suggestions},
            }

        def _representative_path_projection(
            *,
            node_path: list[str],
            relation_ids: list[str],
            relation_types: list[str],
            path_confidence: float,
            traversal_directions: list[str] | None = None,
        ) -> dict[str, Any]:
            traversal_directions = traversal_directions or ["forward"] * len(relation_ids)
            steps = []
            for hop, (
                from_claim_id,
                to_claim_id,
                relation_id,
                relation_type,
                direction,
            ) in enumerate(
                zip(
                    node_path[:-1],
                    node_path[1:],
                    relation_ids,
                    relation_types,
                    traversal_directions,
                    strict=True,
                ),
                start=1,
            ):
                steps.append(
                    {
                        "hop": hop,
                        "from_claim_id": from_claim_id,
                        "to_claim_id": to_claim_id,
                        "relation_id": relation_id,
                        "relation_type": relation_type,
                        "traversal_direction": direction,
                    }
                )
            return {
                "source_claim_id": node_path[0],
                "target_claim_id": node_path[-1],
                "hop_count": len(relation_ids),
                "path_confidence": path_confidence,
                "node_path": node_path,
                "relation_path": relation_types,
                "relation_ids": relation_ids,
                "steps": steps,
                "summary": (
                    f"path 1: {node_path[0]} reaches {node_path[-1]} "
                    f"in {len(relation_ids)} hops via {' -> '.join(node_path)} "
                    f"({', '.join(relation_types)})"
                ),
            }

        def _recall_graph_temp() -> dict[str, Any]:
            payload, _ = invoke_cli(
                [
                    "recall",
                    "person",
                    "--name",
                    "Alice",
                    "--db",
                    str(temp_db),
                    "--format",
                    "json",
                    "--graph",
                ]
            )
            if payload["answer_contract"]["mode"] != "refused":
                raise AssertionError(
                    f"unexpected graph answer contract mode: {payload['answer_contract']}"
                )
            if payload["answer_contract"]["reason_codes"] != ["conflict_detected"]:
                raise AssertionError(
                    f"unexpected graph answer contract reason codes: {payload['answer_contract']}"
                )
            graph_overview = payload.get("graph_overview") or {}
            required_overview_keys = {
                "related_person_count",
                "direct_relation_count",
                "fallback_relation_count",
                "top_related_person_keys",
            }
            missing_overview = required_overview_keys.difference(graph_overview.keys())
            if missing_overview:
                raise AssertionError(
                    f"graph overview missing required keys: {sorted(missing_overview)}"
                )
            if graph_overview != {
                "related_person_count": 3,
                "direct_relation_count": 3,
                "fallback_relation_count": 1,
                "top_related_person_keys": ["person:carol", "person:jane", "person:bob"],
            }:
                raise AssertionError(f"unexpected graph overview: {graph_overview}")
            graph_stats = payload.get("graph_stats") or {}
            if graph_stats != {
                "total_relations": 4,
                "implies": 0,
                "contradicts": 1,
                "related_to": 3,
            }:
                raise AssertionError(f"unexpected graph stats: {graph_stats}")
            conflict_spotlight = payload.get("conflict_spotlight") or {}
            if conflict_spotlight != {
                "conflict_person_count": 1,
                "top_conflicting_person_keys": ["person:carol"],
                "top_conflicts": [
                    {
                        "person_key": "person:carol",
                        "name": "Carol",
                        "relation": "CONTRADICTS",
                        "confidence": 0.82,
                        "claim_count": 1,
                        "evidence_count": 1,
                        "related_claim_ids": ["claim-105"],
                        "relation_ids": ["rel-104"],
                        "evidence_ids": ["ev-101", "ev-105"],
                        "inferred_by": ["system"],
                        "graph_distance": 1,
                        "is_direct": True,
                        "used_evidence_people_fallback": False,
                        "provenance_evidence_count": 2,
                        "relation_count": 1,
                        "summary": (
                            "nearest CONTRADICTS relation at distance 1; direct: true; "
                            "evidence_people_fallback: false; 1 stored relation(s); "
                            "2 provenance evidence item(s); inferred_by: system"
                        ),
                        "support_mode": "speculative",
                        "support_note": (
                            "Graph relation output is inferred context and should not be treated "
                            "as a grounded fact."
                        ),
                        "representative_path": _representative_path_projection(
                            node_path=["claim-101", "claim-105"],
                            relation_ids=["rel-104"],
                            relation_types=["CONTRADICTS"],
                            path_confidence=0.82,
                        ),
                    }
                ],
            }:
                raise AssertionError(f"unexpected conflict spotlight: {conflict_spotlight}")
            related_persons = payload.get("related_persons") or []
            if len(related_persons) != 3:
                raise AssertionError(
                    f"expected exactly three related people in smoke fixture, got {related_persons}"
                )
            required_keys = {
                "person_key",
                "relation",
                "confidence",
                "claim_count",
                "evidence_count",
                "related_claim_ids",
                "relation_ids",
                "evidence_ids",
                "inferred_by",
                "graph_distance",
                "is_direct",
                "used_evidence_people_fallback",
                "provenance_evidence_count",
                "relation_count",
                "summary",
                "support_mode",
                "support_note",
                "representative_path",
            }
            for relation in related_persons:
                missing = required_keys.difference(relation.keys())
                if missing:
                    raise AssertionError(
                        f"graph related person missing required keys: {sorted(missing)}"
                    )
                if relation["relation"] not in {"CONTRADICTS", "RELATED_TO"}:
                    raise AssertionError(f"unexpected graph relation type: {relation}")
                if relation["graph_distance"] != 1 or relation["is_direct"] is not True:
                    raise AssertionError(f"unexpected graph distance contract: {relation}")
                if relation["support_mode"] != "speculative":
                    raise AssertionError(f"unexpected graph support mode: {relation}")
                representative_path = relation["representative_path"]
                if not isinstance(representative_path, dict):
                    raise AssertionError(f"unexpected representative_path shape: {relation}")
                if representative_path.get("steps") and not all(
                    step.get("traversal_direction") in {"forward", "reverse"}
                    for step in representative_path["steps"]
                ):
                    raise AssertionError(f"unexpected representative path direction: {relation}")
            ordered_projection = [
                {
                    "person_key": relation["person_key"],
                    "claim_count": relation["claim_count"],
                    "related_claim_ids": relation["related_claim_ids"],
                    "used_evidence_people_fallback": relation["used_evidence_people_fallback"],
                    "relation_count": relation["relation_count"],
                    "provenance_evidence_count": relation["provenance_evidence_count"],
                }
                for relation in related_persons
            ]
            if ordered_projection != [
                {
                    "person_key": "person:carol",
                    "claim_count": 1,
                    "related_claim_ids": ["claim-105"],
                    "used_evidence_people_fallback": False,
                    "relation_count": 1,
                    "provenance_evidence_count": 2,
                },
                {
                    "person_key": "person:jane",
                    "claim_count": 1,
                    "related_claim_ids": ["claim-102"],
                    "used_evidence_people_fallback": False,
                    "relation_count": 1,
                    "provenance_evidence_count": 2,
                },
                {
                    "person_key": "person:bob",
                    "claim_count": 2,
                    "related_claim_ids": ["claim-103", "claim-104"],
                    "used_evidence_people_fallback": True,
                    "relation_count": 2,
                    "provenance_evidence_count": 0,
                },
            ]:
                raise AssertionError(
                    f"unexpected graph related people ordering: {ordered_projection}"
                )
            expected_summaries = {
                "person:carol": (
                    "nearest CONTRADICTS relation at distance 1; direct: true; "
                    "evidence_people_fallback: false; 1 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "person:jane": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: false; 1 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "person:bob": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: true; 2 stored relation(s); "
                    "0 provenance evidence item(s); inferred_by: llm"
                ),
            }
            for relation in related_persons:
                if relation["summary"] != expected_summaries[relation["person_key"]]:
                    raise AssertionError(f"unexpected graph summary: {relation}")
            return {
                "command": (
                    "openeternal recall person "
                    f"--name Alice --db {temp_db} --graph"
                ),
                "payload": {
                    "reason_codes": payload["answer_contract"]["reason_codes"],
                    "graph_overview": graph_overview,
                    "conflict_spotlight": conflict_spotlight,
                    "related_persons": related_persons,
                },
            }

        def _mcp_reads_temp_db() -> dict[str, Any]:
            with temp_env(OPENETERNAL_DB_PATH=str(temp_db)):
                payload = mcp_server.eternal_claim_list(entity_key="person:john", limit=10)
            claim_ids = [claim["id"] for claim in payload["claims"]]
            if "claim-001" not in claim_ids:
                raise AssertionError(f"MCP claim list did not see seeded temp DB data: {payload}")
            return {
                "command": "mcp_server.eternal_claim_list(entity_key='person:john')",
                "payload": payload,
            }

        def _mcp_recall_unknown_person_error_temp() -> dict[str, Any]:
            with temp_env(OPENETERNAL_DB_PATH=str(temp_db)):
                payload = mcp_server.eternal_recall_person(
                    person_name="UnknownPerson",
                    max_claims=10,
                )
            if payload.get("success") is not False:
                raise AssertionError(
                    "MCP recall unknown-person path should return structured failure payload"
                )
            if (
                payload.get("error_code") != "not_found"
                or payload.get("error") != "Requested resource not found."
            ):
                raise AssertionError(f"unexpected MCP recall error payload: {payload}")
            return {
                "command": "mcp_server.eternal_recall_person(person_name='UnknownPerson')",
                "payload": payload,
            }

        def _mcp_recall_answer_contract_temp() -> dict[str, Any]:
            runtime = load_runtime()
            mcp_server = runtime["mcp_server"]
            open_temp_session = runtime["open_session"]
            claim_orm = runtime["ClaimORM"]

            session = open_temp_session(str(temp_db))
            try:
                existing = session.query(claim_orm).filter_by(id="claim-memory-audit").one_or_none()
                if existing is None:
                    session.add(
                        claim_orm(
                            id="claim-memory-audit",
                            claim_type="person_attribute",
                            entity_key="person:john",
                            content="John keeps the afternoon-availability detail active",
                            confidence=0.95,
                            evidence_ids='["ev-001"]',
                            state="active",
                            created_at="2026-03-01T00:00:00Z",
                            metadata_json="{}",
                            memory_level="working",
                            access_count=5,
                            last_accessed_at="2026-03-01T00:00:00Z",
                        )
                    )
                    session.commit()
            finally:
                session.close()

            with temp_env(OPENETERNAL_DB_PATH=str(temp_db)):
                payload = mcp_server.eternal_recall_person(
                    person_name="John",
                    session_id="sess-001",
                    user_id="user:default",
                    include_session=True,
                    include_memory_audit=True,
                    track_access=False,
                    max_claims=20,
                    max_session_memories=10,
                )
            if payload.get("success") is not True:
                raise AssertionError(f"MCP recall success path failed unexpectedly: {payload}")
            if payload.get("person_key") != "person:john":
                raise AssertionError(f"unexpected MCP recall person key: {payload}")
            assert_seeded_grounded_answer_contract(
                payload.get("answer_contract"),
                surface="same-process MCP recall success path",
            )
            assert_seeded_memory_audit_surface(
                payload,
                surface="same-process MCP recall success path",
                expected_access_count=5,
            )
            session = open_temp_session(str(temp_db))
            try:
                seeded_claim = (
                    session.query(claim_orm)
                    .filter_by(id="claim-memory-audit")
                    .one_or_none()
                )
                if seeded_claim is not None:
                    session.delete(seeded_claim)
                    session.commit()
            finally:
                session.close()
            return {
                "command": (
                    "mcp_server.eternal_recall_person("
                    "person_name='John', include_memory_audit=True, track_access=False)"
                ),
                "payload": {
                    "person_key": payload["person_key"],
                    "claim_count": payload["claim_count"],
                    "session_memory_count": payload["session_memory_count"],
                    "answer_contract": payload["answer_contract"],
                    "memory_audit": payload["memory_audit"],
                },
            }

        with temp_env(
            OPENETERNAL_DATA_DIR=str(temp_dir),
            OPENETERNAL_DB_PATH=str(temp_db),
        ):
            steps.extend(
                [
                    run_step("db-migrate-temp", "temp_db_mutation", _migrate_temp),
                    run_step(
                        "db-claim-relations-unique-temp",
                        "temp_db_mutation",
                        _claim_relations_unique_temp,
                    ),
                    run_step(
                        "identity-import-aliases-temp",
                        "temp_db_mutation",
                        _import_aliases_temp,
                    ),
                    run_step("recall-session-temp", "temp_db_mutation", _recall_session_temp),
                    run_step(
                        "recall-memory-audit-temp",
                        "temp_db_mutation",
                        _recall_memory_audit_temp,
                    ),
                    run_step(
                        "memory-operator-surfaces-temp",
                        "temp_db_mutation",
                        _memory_operator_surfaces_temp,
                    ),
                    run_step(
                        "graph-duplicate-write-temp",
                        "temp_db_mutation",
                        _graph_duplicate_relation_write_temp,
                    ),
                    run_step("recall-timeline-temp", "temp_db_mutation", _recall_timeline_temp),
                    run_step(
                        "recall-graph-timeline-markdown-temp",
                        "temp_db_mutation",
                        _recall_graph_timeline_markdown_temp,
                    ),
                    run_step(
                        "recall-category-suggestions-temp",
                        "temp_db_mutation",
                        _recall_category_suggestions_temp,
                    ),
                    run_step("recall-graph-temp", "temp_db_mutation", _recall_graph_temp),
                    run_step("graph-neighbors-temp", "temp_db_mutation", _graph_neighbors_temp),
                    run_step("graph-explain-temp", "temp_db_mutation", _graph_explain_temp),
                    run_step("graph-paths-temp", "temp_db_mutation", _graph_paths_temp),
                    run_step("mcp-graph-paths-temp", "temp_db_mutation", _mcp_graph_paths_temp),
                    run_step("mcp-path-temp", "temp_db_mutation", _mcp_reads_temp_db),
                    run_step(
                        "mcp-recall-answer-contract-temp",
                        "temp_db_mutation",
                        _mcp_recall_answer_contract_temp,
                    ),
                    run_step(
                        "mcp-recall-unknown-person-error-temp",
                        "temp_db_mutation",
                        _mcp_recall_unknown_person_error_temp,
                    ),
                ]
            )
        shutil.rmtree(temp_dir, ignore_errors=True)

    report = {
        "task": task,
        "selected_modes": list(active_mode_order),
        "ok_semantics": REPORT_OK_SEMANTICS,
        "contracts": contracts,
        "ok": all(step.ok for step in steps),
        "step_count": len(steps),
        "passed_steps": sum(1 for step in steps if step.ok),
        "failed_steps": sum(1 for step in steps if not step.ok),
        "steps": [asdict(step) for step in steps],
    }

    if not args.no_output:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": report["ok"], "output": str(output_path)}, ensure_ascii=False))
    else:
        print(
            json.dumps(
                {"ok": report["ok"], "selected_modes": list(active_mode_order)},
                ensure_ascii=False,
            )
        )
    return 0 if report["ok"] else 1


def _check_real_db_status() -> dict[str, Any]:
    payload, _ = invoke_cli(["db", "status"])
    if payload["resolved_db_path"] != payload["canonical_db_path"]:
        raise AssertionError("real db status drifted from canonical path")
    normalized_path = payload["resolved_db_path"].replace("\\", "/")
    if not normalized_path.endswith(".openeternal/db/openeternal.db"):
        raise AssertionError(f"unexpected canonical path: {payload['resolved_db_path']}")
    return payload


def _check_real_db_doctor() -> dict[str, Any]:
    payload, _ = invoke_cli(["db", "doctor"])
    if not isinstance(payload.get("warnings"), list):
        raise AssertionError("db doctor did not return a warnings list")
    return payload


if __name__ == "__main__":
    raise SystemExit(main())
