from __future__ import annotations

import argparse
import ast
import json
import re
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check the OpenEternal release candidate version.")
    parser.add_argument("version")
    parser.add_argument("--tag", help="Actual Git tag name when building a tagged ref")
    args = parser.parse_args()
    check_version(Path(__file__).resolve().parents[1], args.version, args.tag)
