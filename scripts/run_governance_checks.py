from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from openeternal.infrastructure.verification import (
    IsolatedEnvironment,
    build_verification_receipt,
    capture_manifest,
    create_isolated_environment,
    repository_metadata,
    write_json,
)

ROOT = Path(__file__).resolve().parents[1]
_ORIGINAL_ENVIRONMENT = dict(os.environ)
_ISOLATED_RUN: IsolatedEnvironment | None = None
_COMMAND_RESULTS: list[dict[str, object]] = []
DEFAULT_CHECK_TIMEOUT_SECONDS = int(
    os.environ.get("OPENETERNAL_GOVERNANCE_CHECK_TIMEOUT_SECONDS", "1200")
)
DEFAULT_DB_TIMEOUT_SECONDS = int(
    os.environ.get("OPENETERNAL_GOVERNANCE_DB_TIMEOUT_SECONDS", "300")
)
RUFF_TARGETS = [
    "src/",
    "scripts/check_doc_sync.py",
    "scripts/check_doc_locales.py",
    "scripts/check_tracked_data_boundary.py",
    "scripts/check_plan_links.py",
    "scripts/check_runtime_state_hygiene.py",
    "scripts/check_db_path_sync.py",
    "scripts/check_sop_schema.py",
    "scripts/check_secret_leaks.py",
    "scripts/hooks/review_stop_scope.py",
    "scripts/run_governance_checks.py",
    "scripts/run_reliability_smoke.py",
    "scripts/check_wheel_contents.py",
    "scripts/smoke_mcp_stdio.py",
    "scripts/smoke_release_artifact.py",
    "tests/unit/test_governance_scripts.py",
    "tests/unit/test_tracked_data_boundary.py",
]
MYPY_TARGETS = [
    "src/",
    "scripts/check_doc_sync.py",
    "scripts/check_doc_locales.py",
    "scripts/check_tracked_data_boundary.py",
    "scripts/check_plan_links.py",
    "scripts/check_runtime_state_hygiene.py",
    "scripts/check_sop_schema.py",
    "scripts/hooks/review_stop_scope.py",
    "scripts/run_governance_checks.py",
    "scripts/check_wheel_contents.py",
    "scripts/smoke_release_artifact.py",
]


@dataclass(frozen=True)
class Check:
    name: str
    command: list[str]
    timeout_seconds: int = DEFAULT_CHECK_TIMEOUT_SECONDS


def _emit_console_text(text: str) -> None:
    line = text.rstrip()
    if not line:
        return
    try:
        print(line)
        return
    except UnicodeEncodeError:
        encoding = sys.stdout.encoding or sys.getdefaultencoding() or "utf-8"
        safe_line = line.encode(encoding, errors="backslashreplace").decode(
            encoding, errors="replace"
        )
    print(safe_line)


# Checks that are always run (governance-specific scripts)
_GOVERNANCE_CHECKS: list[str] = [
    "tracked-data-boundary",
    "doc-sync",
    "plan-links",
    "runtime-state-hygiene",
    "db-path-sync",
    "sop-schema",
    "secret-leaks",
    "db-doctor-strict-shadow (migrate)",
    "db-doctor-strict-shadow",
]

# Checks that can be run externally (pytest, ruff, mypy, etc.)
_SKIPABLE_CHECKS: set[str] = {
    "ruff",
    "mypy",
    "pytest",
    "coverage",
    "smoke-temp",
}


def build_checks() -> list[Check]:
    python = sys.executable
    return [
        Check(
            "tracked-data-boundary",
            [python, str(ROOT / "scripts" / "check_tracked_data_boundary.py")],
        ),
        Check("doc-sync", [python, str(ROOT / "scripts" / "check_doc_sync.py")]),
        Check("plan-links", [python, str(ROOT / "scripts" / "check_plan_links.py")]),
        Check(
            "runtime-state-hygiene",
            [python, str(ROOT / "scripts" / "check_runtime_state_hygiene.py")],
        ),
        Check("db-path-sync", [python, str(ROOT / "scripts" / "check_db_path_sync.py")]),
        Check("sop-schema", [python, str(ROOT / "scripts" / "check_sop_schema.py")]),
        Check("secret-leaks", [python, str(ROOT / "scripts" / "check_secret_leaks.py")]),
        Check("ruff", ["uv", "run", "ruff", "check", *RUFF_TARGETS]),
        Check("mypy", ["uv", "run", "mypy", *MYPY_TARGETS]),
        Check("pytest", ["uv", "run", "pytest", "-q"]),
        Check(
            "coverage",
            [
                "uv", "run", "pytest", "tests/unit/", "-q",
                "--cov=openeternal", "--cov-report=term",
                "--cov-fail-under=85",
            ],
        ),
        Check(
            "smoke-temp",
            [
                python,
                str(ROOT / "scripts" / "run_reliability_smoke.py"),
                "--mode",
                "temp_db_mutation",
                "--no-output",
            ],
        ),
    ]


def run_check(check: Check, *, env: dict[str, str] | None = None) -> None:
    print(f"[start] {check.name}")
    started_at = time.perf_counter()
    command_env = env or (
        _ISOLATED_RUN.env if _ISOLATED_RUN is not None else dict(os.environ)
    )
    try:
        result = subprocess.run(
            check.command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=command_env,
            check=False,
            timeout=check.timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - started_at
        _COMMAND_RESULTS.append(
            {
                "name": check.name,
                "argv": check.command,
                "duration_ms": round(elapsed * 1000),
                "result": "fail",
                "reason": "timeout",
            }
        )
        print(
            f"[fail] {check.name} (timeout after {check.timeout_seconds}s, elapsed {elapsed:.2f}s)"
        )
        stdout = _coerce_timeout_stream(exc.stdout)
        stderr = _coerce_timeout_stream(exc.stderr)
        if stdout.strip():
            _emit_console_text(stdout)
        if stderr.strip():
            _emit_console_text(stderr)
        raise SystemExit(124) from exc
    elapsed = time.perf_counter() - started_at
    _COMMAND_RESULTS.append(
        {
            "name": check.name,
            "argv": check.command,
            "duration_ms": round(elapsed * 1000),
            "exit_code": result.returncode,
            "result": "pass" if result.returncode == 0 else "fail",
        }
    )
    if result.returncode == 0:
        print(f"[ok] {check.name} ({elapsed:.2f}s)")
        return

    print(f"[fail] {check.name} ({elapsed:.2f}s)")
    if result.stdout.strip():
        _emit_console_text(result.stdout)
    if result.stderr.strip():
        _emit_console_text(result.stderr)
    raise SystemExit(result.returncode)


def run_shadow_doctor_gate() -> None:
    isolated = create_isolated_environment(base_environment=_ORIGINAL_ENVIRONMENT)
    env = dict(isolated.env)
    env["OPENETERNAL_DATA_DIR"] = str(isolated.roots.shadow / "doctor-data")
    env["OPENETERNAL_DB_PATH"] = ""
    run_check(
        Check(
            "db-doctor-strict-shadow (migrate)",
            ["uv", "run", "openeternal", "db", "migrate"],
            timeout_seconds=DEFAULT_DB_TIMEOUT_SECONDS,
        ),
        env=env,
    )
    run_check(
        Check(
            "db-doctor-strict-shadow",
            [
                "uv",
                "run",
                "openeternal",
                "db",
                "doctor",
                "--json",
                "--strict",
            ],
            timeout_seconds=DEFAULT_DB_TIMEOUT_SECONDS,
        ),
        env=env,
    )


def _coerce_timeout_stream(stream: bytes | str | None) -> str:
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode("utf-8", errors="replace")
    return stream


def run_optional_pip_audit() -> None:
    """Run pip-audit if available; skip gracefully otherwise."""
    import shutil

    if shutil.which("pip-audit") is None:
        print("[skip] pip-audit (not installed)")
        return
    run_check(Check("pip-audit", ["pip-audit", "--desc"]))


def main() -> int:
    global _ISOLATED_RUN
    _COMMAND_RESULTS.clear()
    _ISOLATED_RUN = create_isolated_environment(base_environment=_ORIGINAL_ENVIRONMENT)
    os.environ.update(_ISOLATED_RUN.env)
    pre_manifest = capture_manifest(_ISOLATED_RUN.roots.canonical)
    exit_code = 0
    skip_tests = "--skip-tests" in sys.argv
    checks = build_checks()
    if skip_tests:
        checks = [c for c in checks if c.name not in _SKIPABLE_CHECKS]
        print("[--skip-tests] Skipping ruff, mypy, pytest, coverage, smoke-temp")

    try:
        for check in checks:
            run_check(check)
        run_shadow_doctor_gate()
        if not skip_tests:
            run_optional_pip_audit()
    except SystemExit as exc:
        exit_code = int(exc.code or 1)

    post_manifest = capture_manifest(_ISOLATED_RUN.roots.canonical)
    receipt = build_verification_receipt(
        goal_id="ISO-001",
        roots=_ISOLATED_RUN.roots,
        commands=_COMMAND_RESULTS,
        pre_manifest=pre_manifest,
        post_manifest=post_manifest,
        environment=_ISOLATED_RUN.env,
        repository=repository_metadata(ROOT),
        cleanup={"owned_paths_only": True, "result": "pass"},
    )
    write_json(_ISOLATED_RUN.roots.artifact / "receipts" / "governance.json", receipt)
    if receipt["verdict"] != "pass":
        exit_code = exit_code or 1
    if exit_code == 0:
        print("governance checks passed")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
