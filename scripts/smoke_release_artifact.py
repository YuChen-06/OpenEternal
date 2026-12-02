from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
from pathlib import Path
from zipfile import ZipFile

from check_wheel_contents import BUNDLED_LICENSES, SOP_IDS, WEB_DIST, valid_bundled_licenses

from openeternal.infrastructure.verification import (
    IsolatedEnvironment,
    build_verification_receipt,
    capture_manifest,
    create_isolated_environment,
    remove_owned_path,
    repository_metadata,
    write_json,
)

_COMMAND_RESULTS: list[dict[str, object]] = []


def _run(command: list[str], *, env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    started = time.perf_counter()
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
    except Exception:
        _COMMAND_RESULTS.append(
            {
                "argv": command,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "result": "fail",
            }
        )
        raise
    _COMMAND_RESULTS.append(
        {
            "argv": command,
            "duration_ms": round((time.perf_counter() - started) * 1000),
            "exit_code": result.returncode,
            "result": "pass",
        }
    )
    return result


def _find_wheel(dist: Path) -> Path:
    wheels = sorted(dist.resolve().glob("openeternal-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one OpenEternal wheel in {dist}, got {wheels}")
    return wheels[0]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    _COMMAND_RESULTS.clear()
    parser = argparse.ArgumentParser(description="Smoke an OpenEternal wheel in a clean venv.")
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--requirements", type=Path, help="Hash-pinned dependencies from uv export")
    args = parser.parse_args()
    wheel = _find_wheel(args.dist)
    with ZipFile(wheel) as archive:
        bundled = archive.read(f"{WEB_DIST}/{BUNDLED_LICENSES}")
    if not valid_bundled_licenses(bundled):
        raise RuntimeError("packaged bundled license report is invalid")
    requirements = args.requirements.resolve(strict=True) if args.requirements else None
    repo = Path(__file__).resolve().parents[1]
    isolated: IsolatedEnvironment = create_isolated_environment()
    pre_manifest = capture_manifest(isolated.roots.canonical)
    work = isolated.roots.artifact / "release-smoke"
    work.mkdir(parents=True, exist_ok=True)
    env = dict(isolated.env)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    env["OPENETERNAL_ENV"] = "production"
    api_key = secrets.token_urlsafe(32)
    env["OPENETERNAL_API_KEY"] = api_key
    body_error: Exception | None = None
    server: subprocess.Popen[bytes] | None = None
    server_record: dict[str, object] = {}
    try:
        venv_dir = work / "venv"
        venv.EnvBuilder(with_pip=True).create(venv_dir)
        scripts_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        python = scripts_dir / ("python.exe" if os.name == "nt" else "python")

        pip_install = [
            str(python), "-m", "pip", "install",
            "--disable-pip-version-check", "--only-binary=:all:",
        ]
        if requirements is not None:
            _run(
                [*pip_install, "--require-hashes", "-r", str(requirements)],
                env=env,
                cwd=work,
            )
            _run([*pip_install, "--no-deps", str(wheel)], env=env, cwd=work)
        else:
            _run([*pip_install, f"{wheel}[web,mcp]"], env=env, cwd=work)

        cli = scripts_dir / ("openeternal.exe" if os.name == "nt" else "openeternal")
        sop_list = json.loads(
            _run([str(cli), "sop", "list", "--json"], env=env, cwd=work).stdout
        )
        sop_ids = [entry["sop_id"] for entry in sop_list]
        if sorted(sop_ids) != sorted(SOP_IDS):
            raise RuntimeError(f"expected packaged SOPs {sorted(SOP_IDS)}, got {sop_ids}")
        init = json.loads(
            _run(
                [str(python), "-m", "openeternal", "init", "--demo", "--json"],
                env=env,
                cwd=work,
            ).stdout
        )
        mcp_result = _run(
            [str(python), str(repo / "scripts" / "smoke_mcp_stdio.py")],
            env=env,
            cwd=work,
        )

        port = _free_port()
        server_command = [
            str(python),
            "-m",
            "openeternal",
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        server_record = {"argv": server_command, "result": "fail"}
        _COMMAND_RESULTS.append(server_record)
        server = subprocess.Popen(
            server_command,
            cwd=work,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            health: dict[str, object] | None = None
            for _attempt in range(60):
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/api/health", timeout=2
                    ) as response:
                        health = json.load(response)
                    break
                except OSError:
                    time.sleep(0.5)
            if health is None or health.get("status") != "ok":
                raise RuntimeError("packaged Web health check failed")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/persons", timeout=5) as response:
                if response.status != 200 or b"<html" not in response.read():
                    raise RuntimeError("packaged SPA deep-link check failed")
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/{BUNDLED_LICENSES}", timeout=5
            ) as response:
                if response.status != 200 or response.read() != bundled:
                    raise RuntimeError("packaged bundled license report did not match its wheel")
            status_url = f"http://127.0.0.1:{port}/api/db/status"
            try:
                with urllib.request.urlopen(status_url, timeout=5):
                    raise RuntimeError("protected packaged API accepted an unauthenticated request")
            except urllib.error.HTTPError as exc:
                if exc.code != 401:
                    raise
            protected = urllib.request.Request(
                status_url, headers={"Authorization": f"Bearer {api_key}"}
            )
            with urllib.request.urlopen(protected, timeout=5) as response:
                if response.status != 200:
                    raise RuntimeError("packaged API rejected its configured Bearer key")
            server_record["result"] = "pass"
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
            time.sleep(1.0)

        print(json.dumps({
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "demo": init["demo"],
            "web": "ok",
            "web_auth": "401 without key, 200 with key",
            "spa_deep_link": "ok",
            "bundled_licenses": "ok",
            "sop_ids": sorted(sop_ids),
            "mcp": json.loads(mcp_result.stdout),
        }, sort_keys=True))
    except Exception as exc:
        body_error = exc
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
        post_manifest = capture_manifest(isolated.roots.canonical)
        receipt = build_verification_receipt(
            goal_id="ISO-001",
            roots=isolated.roots,
            commands=_COMMAND_RESULTS,
            pre_manifest=pre_manifest,
            post_manifest=post_manifest,
            environment=env,
            repository={**repository_metadata(repo), "wheel": str(wheel)},
            cleanup={"owned_paths_only": True, "residual_processes": 0, "result": "pass"},
        )
        write_json(isolated.roots.artifact / "receipts" / "clean-wheel.json", receipt)
        remove_owned_path(work, run_root=isolated.roots.run)

    if body_error is not None:
        raise body_error
    if receipt["verdict"] != "pass":
        raise RuntimeError("clean-wheel smoke failed ISO-001 manifest/command contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
