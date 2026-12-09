from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path


def check_version(root: Path, version: str, tag: str | None) -> None:
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise SystemExit("candidate version must be in MAJOR.MINOR.PATCH form")
    if tag is not None and tag != f"v{version}":
        raise SystemExit(f"release tag {tag!r} must be v{version}")

    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    (locked_project,) = (
        package for package in lock["package"] if package.get("source") == {"editable": "."}
    )
    module = ast.parse((root / "src/openeternal/__init__.py").read_text(encoding="utf-8"))
    (runtime_version,) = (
        ast.literal_eval(node.value)
        for node in module.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        )
    )
    package = json.loads((root / "web/package.json").read_text(encoding="utf-8"))
    npm_lock = json.loads((root / "web/package-lock.json").read_text(encoding="utf-8"))

    versions = {
        "pyproject.toml": project["version"],
        "uv.lock (editable project)": locked_project["version"],
        "src/openeternal/__init__.py": runtime_version,
        "web/package.json": package["version"],
        "web/package-lock.json (top level)": npm_lock["version"],
        "web/package-lock.json (root package)": npm_lock["packages"][""]["version"],
    }
    mismatches = [
        f"{source}={actual!r}" for source, actual in versions.items() if actual != version
    ]
    if mismatches:
        raise SystemExit(f"expected candidate version {version}, found {', '.join(mismatches)}")


def check_source(root: Path, expected_ref: str, expected_sha: str) -> str:
    ref = os.environ["GITHUB_REF"]
    sha = os.environ["GITHUB_SHA"]
    if ref != expected_ref or not ref.startswith(("refs/heads/", "refs/tags/")):
        raise SystemExit(f"workflow ref {ref!r} does not match an approved branch or tag ref")
    if sha != expected_sha or not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise SystemExit("workflow SHA does not match the approved full commit SHA")

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    if git("rev-parse", "HEAD") != expected_sha:
        raise SystemExit("checked-out HEAD does not match the approved commit SHA")
    if ref.startswith("refs/heads/"):
        return ""
    if os.environ["GITHUB_REPOSITORY"] != "YuChen-06/OpenEternal":
        raise SystemExit("tag builds require the canonical YuChen-06/OpenEternal repository")
    remote_head = git("ls-remote", "--symref", "origin", "HEAD")
    if "ref: refs/heads/main\tHEAD" not in remote_head.splitlines():
        raise SystemExit("tag builds require main to be the current default branch")

    fetch = ["fetch", "--no-tags"]
    if git("rev-parse", "--is-shallow-repository") == "true":
        fetch.append("--unshallow")
    main = "refs/remotes/origin/main"
    git(*fetch, "origin", f"+refs/heads/main:{main}", f"+{ref}:{ref}")
    if git("rev-parse", "--verify", f"{ref}^{{commit}}") != expected_sha:
        raise SystemExit("current remote tag does not point to the approved commit SHA")
    main_sha = git("rev-parse", "--verify", main)
    ancestry = subprocess.run(
        ["git", "merge-base", "--is-ancestor", expected_sha, main_sha], cwd=root
    )
    if ancestry.returncode:
        raise SystemExit(f"approved commit is not an ancestor of current main at {main_sha}")
    return main_sha


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check the OpenEternal release candidate version.")
    parser.add_argument("version")
    parser.add_argument("--tag", help="Actual Git tag name when building a tagged ref")
    parser.add_argument("--expected-ref", help="Approved full ref for a GitHub Actions build")
    parser.add_argument("--expected-sha", help="Approved full commit SHA for the workflow")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if (args.expected_ref is None) != (args.expected_sha is None):
        parser.error("--expected-ref and --expected-sha must be used together")
    tag = args.tag
    if args.expected_ref is not None:
        ref = os.environ["GITHUB_REF"]
        tag = ref.removeprefix("refs/tags/") if ref.startswith("refs/tags/") else None
    check_version(root, args.version, tag)
    if args.expected_ref is not None:
        print(check_source(root, args.expected_ref, args.expected_sha))
