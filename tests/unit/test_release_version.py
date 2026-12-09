from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.check_release_version import check_source, check_version

VERSION = "1.2.3"
METADATA = {
    "pyproject.toml": '[project]\nversion = "1.2.3"\n',
    "uv.lock": '[[package]]\nversion = "1.2.3"\nsource = { editable = "." }\n',
    "src/openeternal/__init__.py": '__version__ = "1.2.3"\n',
    "web/package.json": '{"version": "1.2.3"}',
    "web/package-lock.json": '{"version": "1.2.3", "packages": {"": {"version": "1.2.3"}}}',
}


@pytest.fixture
def candidate(tmp_path: Path) -> Path:
    for name, contents in METADATA.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("tag", [None, "v1.2.3"])
def test_accepts_branch_and_matching_tag(candidate: Path, tag: str | None) -> None:
    check_version(candidate, VERSION, tag)


@pytest.mark.parametrize("tag", ["", "1.2.3", "v1.2.4"])
def test_rejects_wrong_tag(candidate: Path, tag: str) -> None:
    with pytest.raises(SystemExit, match=r"must be v1\.2\.3"):
        check_version(candidate, VERSION, tag)


@pytest.mark.parametrize("version", ["v1.2.3", "01.2.3", "1.2.3-alpha.1"])
def test_rejects_noncanonical_version(candidate: Path, version: str) -> None:
    with pytest.raises(SystemExit, match="MAJOR.MINOR.PATCH"):
        check_version(candidate, version, None)


@pytest.mark.parametrize("path", METADATA)
def test_rejects_version_drift(candidate: Path, path: str) -> None:
    (candidate / path).write_text(METADATA[path].replace(VERSION, "1.2.4", 1), encoding="utf-8")
    with pytest.raises(SystemExit, match=r"expected candidate version 1\.2\.3"):
        check_version(candidate, VERSION, None)


def test_checks_root_lock_entry_separately(candidate: Path) -> None:
    lock = candidate / "web/package-lock.json"
    lock.write_text(
        "1.2.4".join(METADATA["web/package-lock.json"].rsplit(VERSION, 1)), encoding="utf-8"
    )
    with pytest.raises(SystemExit, match=r"package-lock\.json \(root package\)"):
        check_version(candidate, VERSION, None)


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


@pytest.fixture
def source_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-b", "main")
    git(origin, "config", "user.name", "Synthetic fixture")
    git(origin, "config", "user.email", "fixture@example.invalid")
    git(origin, "commit", "--allow-empty", "-m", "main")
    monkeypatch.setenv("GITHUB_REPOSITORY", "YuChen-06/OpenEternal")
    return origin


def test_branch_checks_dispatch_ref_sha_and_checkout(
    source_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = "refs/heads/main"
    sha = git(source_repo, "rev-parse", "HEAD")
    monkeypatch.setenv("GITHUB_REF", ref)
    monkeypatch.setenv("GITHUB_SHA", sha)
    assert check_source(source_repo, ref, sha) == ""

    with pytest.raises(SystemExit, match="workflow ref"):
        check_source(source_repo, "refs/heads/candidate", sha)
    with pytest.raises(SystemExit, match="workflow SHA"):
        check_source(source_repo, ref, sha[:8])
    monkeypatch.setenv("GITHUB_SHA", "0" * 40)
    with pytest.raises(SystemExit, match="checked-out HEAD"):
        check_source(source_repo, ref, "0" * 40)


@pytest.mark.parametrize(
    ("scenario", "error"),
    [
        ("on_main", None),
        ("off_main", "not an ancestor of current main"),
        ("moved_tag", "current remote tag does not point"),
        ("wrong_default", "require main to be the current default branch"),
        ("wrong_repository", "require the canonical"),
    ],
)
def test_tag_checks_current_main_and_tag_from_shallow_checkout(
    source_repo: Path, monkeypatch: pytest.MonkeyPatch, scenario: str, error: str | None
) -> None:
    tag = f"v{VERSION}"
    git(source_repo, "switch", "-c", "candidate")
    git(source_repo, "commit", "--allow-empty", "-m", "candidate")
    sha = git(source_repo, "rev-parse", "HEAD")
    git(source_repo, "tag", "-a", tag, "-m", "synthetic tag")
    checkout = source_repo.parent / "checkout"
    git(
        source_repo.parent,
        "clone",
        "--branch",
        "candidate",
        "--depth",
        "1",
        source_repo.as_uri(),
        str(checkout),
    )
    git(source_repo, "switch", "main")
    if scenario != "off_main":
        git(source_repo, "merge", "--ff-only", "candidate")
    git(source_repo, "commit", "--allow-empty", "-m", "advance main")
    if scenario == "moved_tag":
        git(source_repo, "tag", "-f", tag)
    if scenario == "wrong_default":
        git(source_repo, "switch", "candidate")
    if scenario == "wrong_repository":
        monkeypatch.setenv("GITHUB_REPOSITORY", "example/OpenEternal")
    ref = f"refs/tags/{tag}"
    monkeypatch.setenv("GITHUB_REF", ref)
    monkeypatch.setenv("GITHUB_SHA", sha)

    if error:
        with pytest.raises(SystemExit, match=error):
            check_source(checkout, ref, sha)
    else:
        assert check_source(checkout, ref, sha) == git(source_repo, "rev-parse", "main")
