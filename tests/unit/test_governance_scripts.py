from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def current_active_plan() -> str | None:
    readme = ROOT / "plans" / "README.md"
    if not readme.exists():
        return None
    plans_readme = readme.read_text(encoding="utf-8").splitlines()
    in_active = False
    for line in plans_readme:
        stripped = line.strip()
        if stripped == "### active":
            in_active = True
            continue
        if in_active and stripped.startswith("### "):
            break
        if in_active and stripped.startswith("- active/"):
            return stripped.removeprefix("- ").strip()
    return None


ACTIVE_PLAN = current_active_plan() or "active/plan-placeholder.md"


def load_module(relative_path: str, module_name: str):
    module_path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_minimal_repo(tmp_path: Path) -> Path:
    write_file(
        tmp_path / "README.md",
        "\n".join(
            [
                "使用指南：docs/USAGE.md",
                "文档地图：docs/README.md",
                "计划索引：plans/README.md",
                "本地优先的个人记忆整理工具。",
                "当前只把 tracked `plans/` + tracked `docs/` 作为项目真相源。",
                ".codex/ 是本地历史镜像。",
                "refs/ 是外部参考库。",
                f"执行基线：plans/{ACTIVE_PLAN}",
                ".openeternal/db/openeternal.db",
            ]
        ),
    )
    write_file(
        tmp_path / "AGENTS.md",
        "\n".join(
            [
                "不把对话历史当成可信状态源。",
                "plans/active/",
                "plans/done/",
                "plans/future/",
                "plans/research/",
                "中断恢复时必须先读仓库内计划文件，而不是依赖聊天历史。",
            ]
        ),
    )
    write_file(
        tmp_path / "RULES.md",
        "\n".join(
            [
                "当前单一计划真相源：`plans/`",
                "docs/README.md",
                "refs/",
                f"plans/{ACTIVE_PLAN}",
            ]
        ),
    )
    write_file(
        tmp_path / "CLAUDE.md",
        "\n".join(
            [
                "当前计划真相源在 `plans/`",
                "docs/README.md",
            ]
        ),
    )
    write_file(
        tmp_path / "docs" / "README.md",
        "\n".join(
            [
                "AGENTS.md",
                "tracked `plans/` + tracked `docs/`",
                "当前状态判断只允许依赖 tracked `plans/` + tracked `docs/`。",
                "current",
                "archive / mirror",
                "reference",
                ".codex/",
                "refs/",
                "plans/README.md",
                "plans/MASTER-ROADMAP.md",
                f"plans/{ACTIVE_PLAN}",
            ]
        ),
    )
    write_file(
        tmp_path / "docs" / "phase1-product-definition.md",
        "\n".join(
            [
                "状态：current",
                f"当前基线：plans/{ACTIVE_PLAN}",
            ]
        ),
    )
    write_file(tmp_path / "docs" / "USAGE.md", ".openeternal/db/openeternal.db")
    write_file(tmp_path / "docs" / "mcp_setup.md", ".openeternal/db/openeternal.db")
    write_file(tmp_path / ".env.example", "OPENETERNAL_DB_PATH=.openeternal/db/openeternal.db")
    write_file(
        tmp_path / "plans" / "PLAN-MVP.md",
        f"# mvp\n\nactive: plans/{ACTIVE_PLAN}\n",
    )
    write_file(
        tmp_path / "plans" / "MASTER-ROADMAP.md",
        "\n".join(
            [
                ACTIVE_PLAN,
                "tracked current layer",
                "README.md",
                "RULES.md",
                "AGENTS.md",
                "CLAUDE.md",
                "plans/",
                "tracked `docs/`",
                "future/plan-mcp-integration.md",
                "PLAN-MVP.md",
            ]
        ),
    )
    write_file(
        tmp_path / "plans" / "README.md",
        "\n".join(
            [
                "## Machine-Readable Index",
                "### active",
                f"- {ACTIVE_PLAN}",
                "### future",
                "- future/plan-mcp-integration.md",
                "### research",
                "- research/research-note.md",
                "### done",
                "- done/plan-done.md",
                ACTIVE_PLAN,
            ]
        ),
    )
    write_file(
        tmp_path / "plans" / Path(ACTIVE_PLAN),
        "\n".join(
            [
                "> 状态：active。",
                "## 背景 / 问题定义",
                "## 目标",
                "## 非目标",
                "## 已知约束",
                "## 风险点",
                "## refs/ 同域查阅结论",
                "已检索 `refs/`：",
                "- 已检索但无同域参考",
                "## 方案候选及取舍",
                "## 最终方案",
                "## 影响范围",
                "## 验证方案",
                "## DoD",
            ]
        ),
    )
    write_file(tmp_path / "plans" / "future" / "plan-mcp-integration.md", "# future")
    write_file(tmp_path / "plans" / "research" / "research-note.md", "# research")
    write_file(
        tmp_path / "plans" / "done" / "plan-done.md",
        "\n".join(
            [
                "> 状态：done。",
                "## DoD",
                "- [x] done",
                "## 执行记录",
                "- completed",
            ]
        ),
    )
    return tmp_path


def test_check_doc_sync_rejects_codex_truth_source(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_test")
    repo = make_minimal_repo(tmp_path)
    write_file(repo / "README.md", "当前唯一生效的计划目录是 `.codex/plans/`")

    errors = module.check_doc_sync(repo)

    assert any(".codex/plans/" in error for error in errors)


def test_check_doc_sync_rejects_missing_indexed_active_plan(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_missing_active_test")
    repo = make_minimal_repo(tmp_path)
    (repo / "plans" / Path(ACTIVE_PLAN)).unlink()

    errors = module.check_doc_sync(repo)

    assert any("active plan indexed but missing on disk" in error for error in errors)


def test_check_doc_sync_rejects_unindexed_active_plan_on_disk(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_extra_active_test")
    repo = make_minimal_repo(tmp_path)
    write_file(repo / "plans" / "active" / "unindexed.md", "> 状态：active。")

    errors = module.check_doc_sync(repo)

    assert any("active plan index does not match plans/active" in error for error in errors)


def test_check_doc_sync_requires_local_first_in_readme(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_local_first_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "README.md",
        "\n".join(
            [
                "使用指南：docs/USAGE.md",
                "文档地图：docs/README.md",
                "计划索引：plans/README.md",
                "当前只把 tracked `plans/` + tracked `docs/` 作为项目真相源。",
                ".codex/ 是本地历史镜像。",
                "refs/ 是外部参考库。",
                f"执行基线：plans/{ACTIVE_PLAN}",
                ".openeternal/db/openeternal.db",
            ]
        ),
    )

    errors = module.check_doc_sync(repo)

    assert any("本地优先" in error for error in errors)


def test_check_plan_links_detects_missing_future_file(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "MASTER-ROADMAP.md",
        "\n".join(
            [
                ACTIVE_PLAN,
                "future/plan-missing.md",
                "PLAN-MVP.md",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert any("Roadmap references missing files" in problem for problem in problems)


def test_check_plan_links_requires_full_machine_index(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_full_index")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "README.md",
        "\n".join(
            [
                "## Machine-Readable Index",
                "### active",
                f"- {ACTIVE_PLAN}",
                "### future",
                "- future/plan-mcp-integration.md",
                "### research",
                "### done",
                "- done/plan-done.md",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert any("research: present on disk but unlisted" in problem for problem in problems)


def test_check_doc_sync_requires_phase1_definition_to_track_active_plan(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_phase1_definition_test")
    repo = make_minimal_repo(tmp_path)
    write_file(repo / "docs" / "phase1-product-definition.md", "状态：current")

    errors = module.check_doc_sync(repo)

    assert any(
        "docs/phase1-product-definition.md: missing required text" in error for error in errors
    )


def test_check_doc_sync_requires_rules_to_track_refs_surface(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_rules_refs_test")
    repo = make_minimal_repo(tmp_path)
    write_file(repo / "RULES.md", "\n".join(["当前单一计划真相源：`plans/`", "docs/README.md"]))

    errors = module.check_doc_sync(repo)

    assert any("RULES.md: missing required text: refs/" in error for error in errors)


def test_check_doc_sync_requires_agents_repo_truth_source_rule(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_agents_truth_source_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "AGENTS.md",
        "\n".join(
            [
                "plans/active/",
                "plans/done/",
                "plans/future/",
                "plans/research/",
            ]
        ),
    )

    errors = module.check_doc_sync(repo)

    assert any(
        "AGENTS.md: missing required semantic anchor: repo truth-source marker" in error
        for error in errors
    )


def _remove_dev_surface(repo: Path) -> None:
    import shutil

    for rel in ("AGENTS.md", "RULES.md", "CLAUDE.md", "docs/phase1-product-definition.md"):
        (repo / rel).unlink()
    shutil.rmtree(repo / "plans")


def test_check_doc_sync_public_only_tree_passes_without_dev_docs(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_public_only_test")
    repo = make_minimal_repo(tmp_path)
    _remove_dev_surface(repo)
    write_file(
        repo / "README.md",
        "本地优先 personal memory tool. Docs: docs/README.md. DB: .openeternal/db/openeternal.db",
    )
    write_file(repo / "docs" / "README.md", "# Docs index")

    assert module.dev_surface_state(repo) == "absent"
    assert module.check_doc_sync(repo) == []


def test_check_doc_sync_public_rules_still_apply_without_dev_docs(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_public_rules_test")
    repo = make_minimal_repo(tmp_path)
    _remove_dev_surface(repo)
    write_file(repo / "README.md", "docs/README.md .openeternal/db/openeternal.db")

    errors = module.check_doc_sync(repo)

    assert any("本地优先" in error for error in errors)


def test_check_doc_sync_rejects_partial_dev_surface(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_partial_dev_test")
    repo = make_minimal_repo(tmp_path)
    (repo / "AGENTS.md").unlink()

    errors = module.check_doc_sync(repo)

    assert errors == ["missing required dev file: AGENTS.md"]


def test_check_plan_links_and_sop_schema_skip_when_dev_dirs_absent(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    plan_links = load_module("scripts/check_plan_links.py", "check_plan_links_skip_test")
    monkeypatch.setattr(plan_links, "PLANS", tmp_path / "plans")
    assert plan_links.main() == 0
    assert "[skip] plans/" in capsys.readouterr().out

    sop = load_module("scripts/check_sop_schema.py", "check_sop_schema_skip_test")
    monkeypatch.setattr(sop, "SOPS_DIR", tmp_path / "docs" / "sops")
    assert sop.main() == 0
    assert "[skip] docs/sops/" in capsys.readouterr().out


def test_check_doc_sync_requires_roadmap_truth_source_layer(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_roadmap_truth_layer_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "MASTER-ROADMAP.md",
        "\n".join(
            [
                ACTIVE_PLAN,
                "future/plan-mcp-integration.md",
                "PLAN-MVP.md",
            ]
        ),
    )

    errors = module.check_doc_sync(repo)

    assert any(
        "plans/MASTER-ROADMAP.md: missing required semantic anchor: roadmap truth-source marker"
        in error
        for error in errors
    )


def test_check_doc_sync_accepts_semantically_equivalent_truth_source_wording(
    tmp_path: Path,
) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_semantic_equivalence_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "AGENTS.md",
        "\n".join(
            [
                "不要把聊天历史当成可信状态源。",
                "恢复时先读仓库内计划文件。",
                "plans/active/",
                "plans/done/",
                "plans/future/",
                "plans/research/",
            ]
        ),
    )
    write_file(
        repo / "docs" / "README.md",
        "\n".join(
            [
                "AGENTS.md",
                "current",
                "docs/ 与 plans/ 才是当前 truth source 判断面。",
                ".codex/ 仅作 archive / local mirror。",
                "refs/ 仅作 external reference。",
                "plans/README.md",
                "plans/MASTER-ROADMAP.md",
                f"plans/{ACTIVE_PLAN}",
            ]
        ),
    )
    write_file(
        repo / "README.md",
        "\n".join(
            [
                "使用指南：docs/USAGE.md",
                "文档地图：docs/README.md",
                "计划索引：plans/README.md",
                "本地优先的个人记忆整理工具。",
                "当前 truth source 只认 plans/ 与 docs/。",
                ".codex/ 只是本地 mirror。",
                "refs/ 只是外部 reference。",
                f"执行基线：plans/{ACTIVE_PLAN}",
                ".openeternal/db/openeternal.db",
            ]
        ),
    )
    write_file(
        repo / "plans" / "MASTER-ROADMAP.md",
        "\n".join(
            [
                ACTIVE_PLAN,
                (
                    "当前 truth source 收敛到 README.md / RULES.md / AGENTS.md / "
                    "CLAUDE.md / plans/ / docs/"
                ),
                "future/plan-mcp-integration.md",
                "PLAN-MVP.md",
            ]
        ),
    )

    errors = module.check_doc_sync(repo)

    assert not errors


def test_check_doc_sync_rejects_done_entry_retaining_active_prefix(
    tmp_path: Path,
) -> None:
    module = load_module("scripts/check_doc_sync.py", "check_doc_sync_stale_active_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "README.md",
        "\n".join(
            [
                "## Machine-Readable Index",
                "### active",
                f"- {ACTIVE_PLAN}",
                "### future",
                "- future/plan-mcp-integration.md",
                "### research",
                "- research/research-note.md",
                "### done",
                "- active/plan-stale-done.md",
                ACTIVE_PLAN,
            ]
        ),
    )

    errors = module.check_doc_sync(repo)

    assert any("active/plan-stale-done.md" in e for e in errors)
    assert any("done entry retains active/ prefix" in e for e in errors)


def test_check_plan_links_requires_done_plan_status_marker_to_declare_done(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_done_status_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "done" / "plan-done.md",
        "\n".join(
            [
                "> 状态：active。",
                "## DoD",
                "## 执行记录",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert "done/plan-done.md: done plan status marker must declare done" in problems


def test_check_plan_links_requires_done_plan_execution_log(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_done_execution_log_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "done" / "plan-done.md",
        "\n".join(
            [
                "> 状态：done。",
                "## DoD",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert "done/plan-done.md: done plan missing execution log section" in problems


def test_check_plan_links_rejects_empty_execution_log(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_empty_exec_log_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "done" / "plan-done.md",
        "\n".join(
            [
                "> 状态：done。",
                "## DoD",
                "- [x] done",
                "## 执行记录",
                "",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert "done/plan-done.md: done plan execution log is empty" in problems


def test_check_plan_links_requires_single_active_plan_entry(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_single_active_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / "README.md",
        "\n".join(
            [
                "## Machine-Readable Index",
                "### active",
                f"- {ACTIVE_PLAN}",
                "- active/plan-extra.md",
                "### future",
                "- future/plan-mcp-integration.md",
                "### research",
                "- research/research-note.md",
                "### done",
                "- done/plan-done.md",
            ]
        ),
    )
    write_file(repo / "plans" / "active" / "plan-extra.md", "# extra")

    problems = module.check_plan_links(repo)

    assert "active: expected zero or one active plan entry, got 2" in problems


def test_check_plan_links_requires_active_plan_status_marker(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_active_status_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / Path(ACTIVE_PLAN),
        "\n".join(
            [
                "> 状态：done。",
                "## 背景 / 问题定义",
                "## 目标",
                "## 非目标",
                "## 已知约束",
                "## 风险点",
                "## 方案候选及取舍",
                "## 最终方案",
                "## 影响范围",
                "## 验证方案",
                "## DoD",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert f"{ACTIVE_PLAN}: active plan status marker must declare active" in problems


def test_check_plan_links_requires_active_plan_required_sections(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_active_sections_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / Path(ACTIVE_PLAN),
        "\n".join(
            [
                "> 状态：active。",
                "## 背景 / 问题定义",
                "## 目标",
                "## 非目标",
                "## 已知约束",
                "## 风险点",
                "## 最终方案",
                "## 影响范围",
                "## 验证方案",
                "## DoD",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert any(
        f"{ACTIVE_PLAN}: active plan missing required sections:" in problem for problem in problems
    )


def test_check_plan_links_requires_active_plan_refs_provenance_section(tmp_path: Path) -> None:
    module = load_module("scripts/check_plan_links.py", "check_plan_links_active_refs_test")
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / Path(ACTIVE_PLAN),
        "\n".join(
            [
                "> 状态：active。",
                "## 背景 / 问题定义",
                "## 目标",
                "## 非目标",
                "## 已知约束",
                "## 风险点",
                "## 方案候选及取舍",
                "## 最终方案",
                "## 影响范围",
                "## 验证方案",
                "## DoD",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert f"{ACTIVE_PLAN}: active plan missing refs provenance section" in problems


def test_check_plan_links_requires_active_plan_refs_provenance_details(tmp_path: Path) -> None:
    module = load_module(
        "scripts/check_plan_links.py",
        "check_plan_links_active_refs_details_test",
    )
    repo = make_minimal_repo(tmp_path)
    write_file(
        repo / "plans" / Path(ACTIVE_PLAN),
        "\n".join(
            [
                "> 状态：active。",
                "## 背景 / 问题定义",
                "## 目标",
                "## 非目标",
                "## 已知约束",
                "## 风险点",
                "## refs/ 同域查阅结论",
                "已检索 `refs/`：",
                "## 方案候选及取舍",
                "## 最终方案",
                "## 影响范围",
                "## 验证方案",
                "## DoD",
            ]
        ),
    )

    problems = module.check_plan_links(repo)

    assert any(
        "active plan refs provenance must record either consulted `refs/` paths" in problem
        for problem in problems
    )


def test_check_plan_links_accepts_explicit_no_refs_reference_result(tmp_path: Path) -> None:
    module = load_module(
        "scripts/check_plan_links.py",
        "check_plan_links_active_no_refs_result_test",
    )
    repo = make_minimal_repo(tmp_path)

    problems = module.check_plan_links(repo)

    assert not any("refs provenance" in problem for problem in problems)


def test_check_runtime_state_hygiene_rejects_pytest_temp_roots(tmp_path: Path) -> None:
    module = load_module(
        "scripts/check_runtime_state_hygiene.py",
        "check_runtime_state_hygiene_test",
    )
    pytest_root = "C:/Users/Test/AppData/Local/Temp/pytest-of-Test/pytest-7/test_iter/Photos"
    write_file(
        tmp_path / ".openeternal" / "state" / "local_media_cursor.json",
        json.dumps(
            {
                "version": 2,
                "roots": {pytest_root: {"seen_files": {f"{pytest_root}/IMG_0001.jpg": "sig"}}},
            }
        ),
    )

    errors = module.check_runtime_state_hygiene(tmp_path)

    assert any("contains pytest temp root" in error for error in errors)


def test_run_governance_checks_builds_expected_check_list() -> None:
    module = load_module("scripts/run_governance_checks.py", "run_governance_checks_test")

    checks = module.build_checks()

    assert [check.name for check in checks] == [
        "tracked-data-boundary",
        "doc-sync",
        "plan-links",
        "runtime-state-hygiene",
        "db-path-sync",
        "sop-schema",
        "secret-leaks",
        "ruff",
        "mypy",
        "pytest",
        "coverage",
        "smoke-temp",
    ]
    smoke_temp = next(check for check in checks if check.name == "smoke-temp")
    assert smoke_temp.command[-3:] == ["--mode", "temp_db_mutation", "--no-output"]
    assert all(check.timeout_seconds > 0 for check in checks)


def test_run_governance_checks_prints_start_and_elapsed_on_success(
    monkeypatch,
    capsys,
) -> None:
    module = load_module(
        "scripts/run_governance_checks.py",
        "run_governance_checks_start_elapsed_test",
    )
    check = module.Check("demo", ["python", "-V"], timeout_seconds=12)
    times = iter([10.0, 12.5])

    def fake_perf_counter() -> float:
        return next(times)

    def fake_run(command, **kwargs):
        assert kwargs["timeout"] == 12
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr(module.time, "perf_counter", fake_perf_counter)
    monkeypatch.setattr(module.subprocess, "run", fake_run)

    module.run_check(check)

    output = capsys.readouterr().out
    assert "[start] demo" in output
    assert "[ok] demo (2.50s)" in output


def test_run_governance_checks_times_out_cleanly(
    monkeypatch,
    capsys,
) -> None:
    module = load_module(
        "scripts/run_governance_checks.py",
        "run_governance_checks_timeout_test",
    )
    check = module.Check("demo-timeout", ["python", "-V"], timeout_seconds=9)
    times = iter([20.0, 29.0])

    def fake_perf_counter() -> float:
        return next(times)

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(
            command,
            timeout=kwargs["timeout"],
            output="partial-stdout\n",
            stderr="partial-stderr\n",
        )

    monkeypatch.setattr(module.time, "perf_counter", fake_perf_counter)
    monkeypatch.setattr(module.subprocess, "run", fake_run)

    try:
        module.run_check(check)
    except SystemExit as exc:
        assert exc.code == 124
    else:
        raise AssertionError("expected timeout to raise SystemExit")

    output = capsys.readouterr().out
    assert "[start] demo-timeout" in output
    assert "[fail] demo-timeout (timeout after 9s, elapsed 9.00s)" in output
    assert "partial-stdout" in output
    assert "partial-stderr" in output


def test_run_governance_checks_failure_output_is_console_safe(monkeypatch) -> None:
    module = load_module(
        "scripts/run_governance_checks.py",
        "run_governance_checks_failure_console_safe_test",
    )
    check = module.Check("demo-fail", ["python", "-V"], timeout_seconds=12)
    times = iter([10.0, 11.0])

    class StrictGbkStdout:
        encoding = "gbk"

        def __init__(self) -> None:
            self.parts: list[str] = []

        def write(self, text: str) -> int:
            text.encode(self.encoding, errors="strict")
            self.parts.append(text)
            return len(text)

        def flush(self) -> None:
            return None

    def fake_perf_counter() -> float:
        return next(times)

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            command,
            7,
            "stdout: bad 😀\n",
            "stderr: bad 😀\n",
        )

    fake_stdout = StrictGbkStdout()
    monkeypatch.setattr(module.sys, "stdout", fake_stdout)
    monkeypatch.setattr(module.time, "perf_counter", fake_perf_counter)
    monkeypatch.setattr(module.subprocess, "run", fake_run)

    try:
        module.run_check(check)
    except SystemExit as exc:
        assert exc.code == 7
    else:
        raise AssertionError("expected failure to raise SystemExit")

    output = "".join(fake_stdout.parts)
    assert "[start] demo-fail" in output
    assert "[fail] demo-fail (1.00s)" in output
    assert r"\U0001f600" in output


def test_run_governance_checks_timeout_output_is_console_safe(monkeypatch) -> None:
    module = load_module(
        "scripts/run_governance_checks.py",
        "run_governance_checks_timeout_console_safe_test",
    )
    check = module.Check("demo-timeout", ["python", "-V"], timeout_seconds=9)
    times = iter([20.0, 29.0])

    class StrictGbkStdout:
        encoding = "gbk"

        def __init__(self) -> None:
            self.parts: list[str] = []

        def write(self, text: str) -> int:
            text.encode(self.encoding, errors="strict")
            self.parts.append(text)
            return len(text)

        def flush(self) -> None:
            return None

    def fake_perf_counter() -> float:
        return next(times)

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(
            command,
            timeout=kwargs["timeout"],
            output="partial 😀 stdout\n",
            stderr="partial 😀 stderr\n",
        )

    fake_stdout = StrictGbkStdout()
    monkeypatch.setattr(module.sys, "stdout", fake_stdout)
    monkeypatch.setattr(module.time, "perf_counter", fake_perf_counter)
    monkeypatch.setattr(module.subprocess, "run", fake_run)

    try:
        module.run_check(check)
    except SystemExit as exc:
        assert exc.code == 124
    else:
        raise AssertionError("expected timeout to raise SystemExit")

    output = "".join(fake_stdout.parts)
    assert "[start] demo-timeout" in output
    assert "[fail] demo-timeout (timeout after 9s, elapsed 9.00s)" in output
    assert r"\U0001f600" in output


def test_run_reliability_smoke_temp_mode_is_local_safe(monkeypatch, tmp_path: Path) -> None:
    module = load_module("scripts/run_reliability_smoke.py", "run_reliability_smoke_test")
    recorded: list[tuple[str, str]] = []

    def fake_load_simple_task(path: Path) -> dict[str, str]:
        return {"task_id": "smoke-test"}

    def fake_load_contracts(task, contract_path: Path) -> list[dict[str, str]]:
        return []

    def fake_run_step(step_id: str, mode: str, func):
        recorded.append((step_id, mode))
        return module.StepResult(step_id=step_id, ok=True, duration_ms=1, mode=mode)

    monkeypatch.setattr(module, "load_simple_task", fake_load_simple_task)
    monkeypatch.setattr(module, "load_contracts", fake_load_contracts)
    monkeypatch.setattr(module, "run_step", fake_run_step)
    monkeypatch.setattr(
        module,
        "load_runtime",
        lambda: {"runner": object(), "app": object(), "mcp_server": object()},
    )

    def fake_mkdtemp(prefix: str, *, dir: str | None = None) -> str:
        target = tmp_path / "temp-smoke"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)

    monkeypatch.setattr(module, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_reliability_smoke.py",
            "--mode",
            "temp_db_mutation",
            "--no-output",
            "--output",
            str(tmp_path / "should-not-exist.json"),
        ],
    )

    rc = module.main()

    assert rc == 0
    assert recorded
    assert {mode for _, mode in recorded} == {"temp_db_mutation"}
    step_ids = [step_id for step_id, _mode in recorded]
    assert "db-migrate-temp" in step_ids
    assert "db-claim-relations-unique-temp" in step_ids
    assert "recall-memory-audit-temp" in step_ids
    assert "recall-graph-timeline-markdown-temp" in step_ids
    assert "mcp-recall-answer-contract-temp" in step_ids
    assert "mcp-recall-unknown-person-error-temp" in step_ids
    assert step_ids.index("db-migrate-temp") < step_ids.index("db-claim-relations-unique-temp")
    assert step_ids.index("recall-session-temp") < step_ids.index("recall-memory-audit-temp")
    assert step_ids.index("recall-memory-audit-temp") < step_ids.index(
        "memory-operator-surfaces-temp"
    )
    assert step_ids.index("recall-timeline-temp") < step_ids.index(
        "recall-graph-timeline-markdown-temp"
    )
    assert step_ids.index("recall-graph-timeline-markdown-temp") < step_ids.index(
        "recall-category-suggestions-temp"
    )
    assert step_ids.index("mcp-path-temp") < step_ids.index("mcp-recall-answer-contract-temp")
    assert step_ids.index("mcp-recall-answer-contract-temp") < step_ids.index(
        "mcp-recall-unknown-person-error-temp"
    )
    assert not (tmp_path / "should-not-exist.json").exists()


def test_run_reliability_smoke_graph_timeline_markdown_step_keeps_command_contract(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = load_module(
        "scripts/run_reliability_smoke.py",
        "run_reliability_smoke_graph_timeline_markdown_step_test",
    )
    recorded_details: dict[str, object] = {}

    class FakeRunner:
        def invoke(self, app, args):
            if args[:2] == ["recall", "person"]:
                return type(
                    "Result",
                    (),
                    {
                        "exit_code": 0,
                        "stdout": (
                            "## Timeline\n"
                            "- 2026-04-04 (evidence: 1, claims: 1, session: 0) "
                            "Alice has two collaborators\n"
                            "support_mode: speculative\n"
                        ),
                        "exception": None,
                    },
                )()
            return type(
                "Result",
                (),
                {"exit_code": 0, "stdout": "ok", "exception": None},
            )()

    def fake_run_step(step_id: str, mode: str, func):
        if step_id == "recall-graph-timeline-markdown-temp":
            details = func()
            recorded_details.update(details)
            return module.StepResult(
                step_id=step_id,
                ok=True,
                duration_ms=1,
                mode=mode,
                details=details,
                command=details.get("command"),
            )
        return module.StepResult(step_id=step_id, ok=True, duration_ms=1, mode=mode)

    monkeypatch.setattr(module, "load_simple_task", lambda path: {"task_id": "smoke-test"})
    monkeypatch.setattr(module, "load_contracts", lambda task, contract_path: [])
    monkeypatch.setattr(module, "run_step", fake_run_step)
    monkeypatch.setattr(
        module,
        "load_runtime",
        lambda: {
            "runner": FakeRunner(),
            "app": object(),
            "mcp_server": object(),
        },
    )

    def fake_mkdtemp(prefix: str, *, dir: str | None = None) -> str:
        target = tmp_path / "temp-smoke-markdown"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)

    monkeypatch.setattr(module, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_reliability_smoke.py",
            "--mode",
            "temp_db_mutation",
            "--no-output",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert recorded_details["command"].endswith("--graph --timeline --format markdown")
    assert recorded_details["payload"] == {
        "has_timeline_section": True,
        "has_readable_timeline_row": True,
        "has_speculative_graph_framing": True,
    }


def test_run_reliability_smoke_memory_audit_step_keeps_command_contract(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = load_module(
        "scripts/run_reliability_smoke.py",
        "run_reliability_smoke_memory_audit_step_test",
    )
    recorded_details: dict[str, object] = {}

    class FakeRunner:
        def invoke(self, app, args):
            if args[:2] != ["recall", "person"]:
                return type(
                    "Result",
                    (),
                    {"exit_code": 0, "stdout": "ok", "output": "ok", "exception": None},
                )()
            if "--graph" in args and "--show-memory-audit" in args:
                return type(
                    "Result",
                    (),
                    {
                        "exit_code": 2,
                        "stdout": "",
                        "output": (
                            "Error: Invalid value: --show-memory-audit is currently only "
                            "supported without --graph"
                        ),
                        "exception": None,
                    },
                )()
            payload = {
                "person_key": "person:john",
                "claims": [
                    {
                        "id": "claim-memory-audit",
                        "access_count": 5,
                        "memory_audit": {
                            "eligible_actions": ["promote", "demote"],
                            "actions": {
                                "promote": {
                                    "eligible": True,
                                    "suggested_next_level": "long_term",
                                    "decision_basis": {"access_count": 5},
                                },
                                "demote": {
                                    "eligible": True,
                                    "suggested_next_level": "session",
                                    "decision_basis": {"matched_on": "stale_days"},
                                },
                            },
                        },
                    }
                ],
                "memory_audit": {
                    "scope": "visible_claims_only",
                    "visible_claim_count": 1,
                    "auto_promoted_claim_count": 0,
                },
            }
            return type(
                "Result",
                (),
                {
                    "exit_code": 0,
                    "stdout": json.dumps(payload, ensure_ascii=False),
                    "output": json.dumps(payload, ensure_ascii=False),
                    "exception": None,
                },
            )()

    def fake_run_step(step_id: str, mode: str, func):
        if step_id == "recall-memory-audit-temp":
            details = func()
            recorded_details.update(details)
            return module.StepResult(
                step_id=step_id,
                ok=True,
                duration_ms=1,
                mode=mode,
                details=details,
                command=details.get("command"),
            )
        return module.StepResult(step_id=step_id, ok=True, duration_ms=1, mode=mode)

    class FakeQuery:
        def filter_by(self, **kwargs):
            return self

        def one_or_none(self):
            return None

    class FakeSession:
        def query(self, model):
            return FakeQuery()

        def add(self, row) -> None:
            return None

        def delete(self, row) -> None:
            return None

        def commit(self) -> None:
            return None

        def close(self) -> None:
            return None

    class FakeClaimORM:
        def __init__(self, **kwargs) -> None:
            self.payload = kwargs

    monkeypatch.setattr(module, "load_simple_task", lambda path: {"task_id": "smoke-test"})
    monkeypatch.setattr(module, "load_contracts", lambda task, contract_path: [])
    monkeypatch.setattr(module, "run_step", fake_run_step)
    monkeypatch.setattr(
        module,
        "load_runtime",
        lambda: {
            "runner": FakeRunner(),
            "app": object(),
            "mcp_server": object(),
            "open_session": lambda _path, readonly=False: FakeSession(),
            "ClaimORM": FakeClaimORM,
        },
    )

    def fake_mkdtemp(prefix: str, *, dir: str | None = None) -> str:
        target = tmp_path / "temp-smoke-memory-audit"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)

    monkeypatch.setattr(module, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_reliability_smoke.py",
            "--mode",
            "temp_db_mutation",
            "--no-output",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert recorded_details["command"].endswith("--show-memory-audit --no-track-access")
    assert recorded_details["payload"] == {
        "person_key": "person:john",
        "visible_claim_count": 1,
        "eligible_actions": ["promote", "demote"],
        "promote_next_level": "long_term",
        "demote_next_level": "session",
        "auto_promoted_claim_count": 0,
    }
    assert recorded_details["graph_boundary_rejected"] is True


def test_run_reliability_smoke_real_db_mode_reports_audit_semantics(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = load_module(
        "scripts/run_reliability_smoke.py",
        "run_reliability_smoke_real_db_semantics_test",
    )
    out = tmp_path / "real-db-report.json"
    canonical_path = "D:/projects/OpenEternal/.openeternal/db/openeternal.db"

    def fake_load_simple_task(path: Path) -> dict[str, str]:
        return {"task_id": "smoke-test"}

    def fake_load_contracts(task, contract_path: Path) -> list[dict[str, str]]:
        return []

    def fake_invoke_cli(args: list[str]) -> tuple[dict[str, object], str]:
        if args == ["db", "status"]:
            payload = {
                "resolved_db_path": canonical_path,
                "canonical_db_path": canonical_path,
                "db_exists": False,
                "warnings": ["resolved database does not exist yet"],
            }
            return payload, json.dumps(payload)
        if args == ["db", "doctor"]:
            payload = {
                "db_exists": False,
                "warnings": ["resolved database does not exist yet"],
                "ok": False,
            }
            return payload, json.dumps(payload)
        raise AssertionError(f"unexpected args: {args}")

    monkeypatch.setattr(module, "load_simple_task", fake_load_simple_task)
    monkeypatch.setattr(module, "load_contracts", fake_load_contracts)
    monkeypatch.setattr(module, "invoke_cli", fake_invoke_cli)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_reliability_smoke.py",
            "--mode",
            "read_only_real_db",
            "--output",
            str(out),
        ],
    )

    rc = module.main()

    assert rc == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert "audit visibility" in report["ok_semantics"]
    doctor_step = next(step for step in report["steps"] if step["step_id"] == "db-doctor-real")
    assert doctor_step["ok"] is True
    assert doctor_step["details"]["verdict_scope"] == "audit_visibility"
    assert doctor_step["details"]["reported_payload_ok"] is False
    assert doctor_step["details"]["reported_db_exists"] is False


def test_run_reliability_smoke_real_task_metadata_is_reported(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = load_module(
        "scripts/run_reliability_smoke.py",
        "run_reliability_smoke_real_task_metadata_test",
    )
    out = tmp_path / "repo-validation-report.json"

    def fake_run_step(step_id: str, mode: str, func):
        details = func()
        return module.StepResult(
            step_id=step_id,
            ok=True,
            duration_ms=1,
            mode=mode,
            details=details,
            command=details.get("command"),
        )

    monkeypatch.setattr(module, "run_step", fake_run_step)
    monkeypatch.setattr(
        module,
        "run_python_script",
        lambda relative_path: {"script": relative_path, "stdout": "ok"},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_reliability_smoke.py",
            "--mode",
            "repo_validation",
            "--output",
            str(out),
        ],
    )

    rc = module.main()

    assert rc == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["selected_modes"] == ["repo_validation"]
    assert "mcp-server-tool-error" in report["task"]["tracks"]
    contract_paths = {Path(contract["path"]).as_posix() for contract in report["contracts"]}
    assert any(
        path.endswith("/evals/contracts/mcp-server-tool-error.md") for path in contract_paths
    )
    assert (
        "Current same-process MCP server tool failures stay structured and machine-assertable."
        in report["task"]["acceptance"]
    )
    assert report["steps"][0]["step_id"] == "doc-governance-repo"


def test_run_openrouter_embedder_direct_invocation_soft_skips_when_manual_mode_disabled() -> None:
    env = os.environ.copy()
    env.pop("OPENETERNAL_RUN_MANUAL_TESTS", None)

    result = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "manual" / "run_openrouter_embedder.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["skipped"] is True
    assert payload["reason"] == "manual_tests_disabled"


def test_run_openrouter_embedder_soft_skips_missing_keys_when_enabled() -> None:
    env = os.environ.copy()
    env["OPENETERNAL_RUN_MANUAL_TESTS"] = "1"
    env["OPENETERNAL_MEM0_EMBEDDER_PROVIDER"] = "openrouter"
    for key in [
        "OPENETERNAL_MEM0_EMBEDDER_API_KEY",
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
        "OPENETERNAL_OPENROUTER_API_KEY",
    ]:
        env[key] = ""

    result = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "manual" / "run_openrouter_embedder.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["skipped"] is True
    assert payload["reason"] == "missing_api_key"


def test_run_miniset_console_output_stays_ascii_safe() -> None:
    source = (ROOT / "tests" / "manual" / "run_miniset.py").read_text(encoding="utf-8")

    for marker in ("✓", "⚠", "📊", "📁", "📈", "🔍", "📄"):
        assert marker not in source


def test_ci_workflow_builds_web_then_runs_governance_and_gitleaks() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "uv sync --locked --all-extras" in workflow
    assert "uv run --locked python scripts/run_governance_checks.py" in workflow
    assert re.search(r"uses: gitleaks/gitleaks-action@[0-9a-f]{40}(?:\s|$)", workflow)
    # Frontend must be built before the Python package (pyproject force-includes web/dist).
    assert "npm run build" in workflow
    assert "needs: frontend" in workflow


def test_stop_review_hook_warns_on_large_scope_and_keyword_stack(
    monkeypatch,
    capsys,
) -> None:
    module = load_module("scripts/hooks/review_stop_scope.py", "review_stop_scope_test")
    status_lines = [
        " M README.md",
        " M RULES.md",
        " M docs/README.md",
        " M docs/phase1-product-definition.md",
        " M plans/README.md",
        " M plans/MASTER-ROADMAP.md",
        " M scripts/check_doc_sync.py",
        " M scripts/check_plan_links.py",
        " M scripts/run_governance_checks.py",
        " M tests/unit/test_governance_scripts.py",
        " M .claude/settings.example.json",
        " M .claude/hooks/README.md",
        " M scripts/hooks/review_stop_scope.py",
    ]
    outputs = {
        ("status", "--porcelain"): "\n".join(status_lines) + "\n",
        ("diff", "--unified=0", "--no-color"): "\n".join(
            [
                "+++ b/example.py",
                "+legacy shim",
                "+fallback path",
                "+compat layer",
                "+workaround branch",
            ]
        ),
    }

    def fake_run(command, **kwargs):
        args = tuple(command[1:])
        return subprocess.CompletedProcess(command, 0, outputs[args], "")

    monkeypatch.setattr(module.subprocess, "run", fake_run)

    rc = module.main()

    assert rc == 0
    captured = capsys.readouterr().out
    assert "advisory only" in captured
    assert "changed paths 13 exceed advisory threshold 12" in captured
    assert "compat=1" in captured
    assert "fallback=1" in captured
    assert "legacy=1" in captured
    assert "workaround=1" in captured


def test_stop_review_hook_stays_non_blocking_when_git_lookup_fails(
    monkeypatch,
    capsys,
) -> None:
    module = load_module(
        "scripts/hooks/review_stop_scope.py",
        "review_stop_scope_git_failure_test",
    )

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "fatal")

    monkeypatch.setattr(module.subprocess, "run", fake_run)

    rc = module.main()

    assert rc == 0
    assert "advisory skipped" in capsys.readouterr().out


def test_stop_review_hook_ignores_non_code_keyword_noise() -> None:
    module = load_module(
        "scripts/hooks/review_stop_scope.py",
        "review_stop_scope_excluded_paths_test",
    )
    diff_text = "\n".join(
        [
            "+++ b/docs/README.md",
            "+legacy fallback compat workaround",
            "+++ b/plans/active/example.md",
            "+legacy fallback compat workaround",
            "+++ b/tests/unit/test_example.py",
            "+legacy fallback compat workaround",
            "+++ b/.claude/hooks/README.md",
            "+legacy fallback compat workaround",
        ]
    )

    hits = module.collect_keyword_hits(diff_text)

    assert hits == {}


def test_web_server_readme_tracks_plans_truth_source() -> None:
    readme = (ROOT / "web" / "server" / "README.md").read_text(encoding="utf-8")

    assert ".codex/plans/PLAN-MVP.md" not in readme


def test_check_db_path_sync_passes_on_clean_repo(monkeypatch: object) -> None:
    # Ensure clean environment — previous tests may have set OPENETERNAL_DB_PATH
    # via os.environ without cleanup.  Use monkeypatch so the reset is automatic.
    import pytest as _pytest

    monkeypatch = _pytest.MonkeyPatch()
    monkeypatch.delenv("OPENETERNAL_DB_PATH", raising=False)
    monkeypatch.delenv("OPENETERNAL_DATA_DIR", raising=False)
    try:
        module = load_module("scripts/check_db_path_sync.py", "check_db_path_sync_test")
        result = module.main()
        assert result == 0
    finally:
        monkeypatch.undo()


def test_check_secret_leaks_passes_on_clean_tree() -> None:
    module = load_module("scripts/check_secret_leaks.py", "check_secret_leaks_test")

    result = module.main()

    assert result == 0


def test_check_secret_leaks_pattern_matching() -> None:
    """Test the regex patterns directly without creating actual leak files."""
    import re

    # OpenAI key pattern
    pattern = re.compile(r"sk-[a-zA-Z0-9]{20,}")
    assert pattern.search("sk-" + "a" * 24)
    assert not pattern.search("sk-short")
    assert not pattern.search("not-a-key")

    # Anthropic key pattern
    pattern = re.compile(r"sk-ant-[a-zA-Z0-9]{20,}")
    assert pattern.search("sk-ant-" + "b" * 24)
    assert not pattern.search("sk-ant-short")

    # GitHub token pattern
    pattern = re.compile(r"(ghp_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9]{22,})")
    assert pattern.search("ghp_" + "c" * 36)
    assert pattern.search("github_pat_" + "d" * 24)
    assert not pattern.search("ghp_short")


def test_doc_locales_reports_missing_companion(tmp_path: Path) -> None:
    module = load_module("scripts/check_doc_locales.py", "check_doc_locales_test")
    path = tmp_path / "docs/i18n/translation-map.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps({
            "pairs": [{
                "en": "README.md",
                "zh_CN": "docs/i18n/README.zh-CN.md",
                "canonical": "en",
                "kind": "entry",
            }],
            "additional_entry_points": {},
        }),
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# OpenEternal\n", encoding="utf-8")
    errors = module.check_doc_locales(tmp_path)
    assert any("missing or invalid translation path" in error for error in errors)

    (path.parent / "README.zh-CN.md").write_text("# OpenEternal\n", encoding="utf-8")
    errors = module.check_doc_locales(tmp_path)
    assert any("missing canonical-language link" in error for error in errors)
    assert any("missing companion-language link" in error for error in errors)
