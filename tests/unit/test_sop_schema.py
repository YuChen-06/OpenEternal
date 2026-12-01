"""Tests for SOP schema validator (scripts/check_sop_schema.py)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_validator():
    module_path = ROOT / "scripts" / "check_sop_schema.py"
    spec = importlib.util.spec_from_file_location("check_sop_schema", module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_sop_schema"] = module
    spec.loader.exec_module(module)
    return module


validator = _load_validator()


class TestParseFrontmatter:
    def test_valid_frontmatter(self, tmp_path: Path) -> None:
        text = "---\nsop_id: test\nversion: 1\ntitle: Test\n---\n# Body\n"
        result = validator.parse_frontmatter(text)
        assert result is not None
        assert result["sop_id"] == "test"
        assert result["version"] == 1

    def test_no_frontmatter_returns_none(self) -> None:
        assert validator.parse_frontmatter("# No frontmatter\n") is None

    def test_empty_frontmatter(self) -> None:
        result = validator.parse_frontmatter("---\n---\n# Body\n")
        assert result is not None
        assert result == {}

    def test_list_of_strings(self) -> None:
        text = "---\nitems:\n  - one\n  - two\n---\n"
        result = validator.parse_frontmatter(text)
        assert result is not None
        assert result["items"] == ["one", "two"]

    def test_list_of_dicts(self) -> None:
        text = "---\nsteps:\n  - name: a\n    command: echo\n    description: test\n---\n"
        result = validator.parse_frontmatter(text)
        assert result is not None
        steps = result["steps"]
        assert isinstance(steps, list)
        assert isinstance(steps[0], dict)
        assert steps[0]["name"] == "a"

    def test_quoted_string_value(self) -> None:
        text = '---\ntitle: "Quoted Value"\n---\n'
        result = validator.parse_frontmatter(text)
        assert result is not None
        assert result["title"] == "Quoted Value"

    def test_boolean_value(self) -> None:
        text = "---\nenabled: true\n---\n"
        result = validator.parse_frontmatter(text)
        assert result is not None
        assert result["enabled"] is True


class TestValidateSop:
    def test_valid_sop_passes(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "test-sop.md"
        sop_file.write_text(
            "---\n"
            "sop_id: test-sop\n"
            "version: 1\n"
            'title: "Test SOP"\n'
            'description: "A test SOP"\n'
            "applicable_when:\n"
            '  - "test scenario"\n'
            "preconditions:\n"
            '  - "test precondition"\n'
            "steps:\n"
            "  - name: step1\n"
            "    command: echo hello\n"
            '    description: "run echo"\n'
            "---\n"
            "# Test SOP\n",
            encoding="utf-8",
        )
        problems = validator.validate_sop(sop_file)
        assert problems == []

    def test_missing_frontmatter(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "test.md"
        sop_file.write_text("# No frontmatter\n", encoding="utf-8")
        problems = validator.validate_sop(sop_file)
        assert any("missing YAML frontmatter" in p for p in problems)

    def test_missing_required_field(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "test-sop.md"
        sop_file.write_text(
            "---\nsop_id: test-sop\nversion: 1\n---\n# Body\n",
            encoding="utf-8",
        )
        problems = validator.validate_sop(sop_file)
        assert any("missing required field 'title'" in p for p in problems)

    def test_sop_id_mismatch_filename(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "wrong-name.md"
        sop_file.write_text(
            "---\nsop_id: correct-name\nversion: 1\ntitle: T\ndescription: D\n"
            "applicable_when:\n  - x\npreconditions:\n  - x\n"
            "steps:\n  - name: s\n    command: c\n    description: d\n---\n",
            encoding="utf-8",
        )
        problems = validator.validate_sop(sop_file)
        assert any("does not match filename" in p for p in problems)

    def test_step_missing_name(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "test-sop.md"
        sop_file.write_text(
            "---\nsop_id: test-sop\nversion: 1\ntitle: T\ndescription: D\n"
            "applicable_when:\n  - x\npreconditions:\n  - x\n"
            "steps:\n  - command: c\n    description: d\n---\n",
            encoding="utf-8",
        )
        problems = validator.validate_sop(sop_file)
        assert any("step 0 missing required field 'name'" in p for p in problems)

    def test_documentation_ref_not_exist(self, tmp_path: Path) -> None:
        sop_file = tmp_path / "test-sop.md"
        sop_file.write_text(
            "---\nsop_id: test-sop\nversion: 1\ntitle: T\ndescription: D\n"
            "applicable_when:\n  - x\npreconditions:\n  - x\n"
            "steps:\n  - name: s\n    command: c\n    description: d\n"
            'documentation_ref: "docs/nonexistent.md"\n---\n',
            encoding="utf-8",
        )
        problems = validator.validate_sop(sop_file)
        assert any("does not exist" in p for p in problems)


class TestCheckSopSchema:
    @pytest.mark.skipif(
        not (ROOT / "docs" / "sops").exists(),
        reason="docs/sops/ is a local dev surface, absent in a clean clone",
    )
    def test_pilot_sop_passes(self) -> None:
        """The WeChat daily sync SOP should pass validation."""
        problems = validator.check_sop_schema()
        assert problems == [], f"SOP validation failed: {problems}"


class TestGovernanceIntegration:
    def test_sop_schema_in_build_checks(self) -> None:
        """build_checks() should include sop-schema check."""
        source = (ROOT / "scripts" / "run_governance_checks.py").read_text(encoding="utf-8")
        assert "sop-schema" in source
        assert "check_sop_schema.py" in source
