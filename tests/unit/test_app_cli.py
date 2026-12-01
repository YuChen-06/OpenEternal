from __future__ import annotations

from typer.testing import CliRunner

from openeternal.cli.app import app

runner = CliRunner()


def test_top_level_help_lists_command_group_descriptions() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "Current query guide:" in output
    assert "A find something -> evidence search/show" in output
    assert "B review a time period -> evidence list/search" in output
    assert "--since/--until" in output
    assert "C inspect a person or topic -> recall person, tag, claim," in output
    assert "graph" in output
    assert "D get an evidence-backed summary/timeline -> recall person /" in output
    assert "recall person" in output
    assert "--graph" in output
    assert "ingest" in output
    assert "Ingest data into OpenEternal evidence store." in output
    assert "evidence" in output
    assert "List, inspect, search, export, and softly delete raw" in output
    assert "db" in output
    assert "Inspect, migrate, back up, and restore the SQLite store." in output
    assert "extract" in output
    assert "Extract claims from evidence and optionally infer relations." in output
    assert "claim" in output
    assert "Inspect stored claims and their supporting evidence links." in output
    assert "tag" in output
    assert "Bind evidence records to person keys." in output
    assert "memory" in output
    assert "Inspect and manage multi-level memory state." in output
    assert "recall" in output
    assert "Build evidence-backed person recall views, with partial support" in output
    assert "for topic/time-period review, person-centric summary, timeline" in output
    assert "organization, and read-only category suggestions." in output
    assert "graph" in output
    assert "Claim graph operations" in output
    assert "identity" in output
    assert "Manage self identity, aliases, and WeChat sender resolution." in output


def test_recall_help_exposes_current_query_boundaries() -> None:
    result = runner.invoke(app, ["recall", "person", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "Current query coverage:" in output
    assert "C find a person/topic: first-class via person-centric" in output
    assert "recall" in output
    assert "D get a summary/timeline/category suggestion: supported for a" in output
    assert "person-centric recall" in output
    assert "card" in output
    assert "B review a time period: partial, via returned" in output
    assert "evidence timestamps" in output
    assert "provenance" in output
    assert "--suggest-cate" in output
    assert "--no-suggest-c" in output


def test_recall_overview_help_exposes_coverage() -> None:
    result = runner.invoke(app, ["recall", "overview", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "cross-person" in output
    assert "--since" in output
    assert "--until" in output
    assert "--limit-claims" in output
    assert "--format" in output


def test_recall_topic_help_exposes_coverage() -> None:
    result = runner.invoke(app, ["recall", "topic", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "topic" in output
    assert "--topic" in output
    assert "--limit-claims" in output
    assert "--format" in output


def test_verbose_flag_with_subcommand() -> None:
    """--verbose flag should not crash when used with a subcommand."""
    result = runner.invoke(app, ["--verbose", "db", "status"])
    assert result.exit_code == 0


def test_log_level_flag_with_subcommand() -> None:
    """--log-level flag should not crash when used with a subcommand."""
    result = runner.invoke(app, ["--log-level", "ERROR", "db", "status"])
    assert result.exit_code == 0


def test_no_subcommand_shows_help() -> None:
    """Invoking without subcommand should display help text."""
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "CLI-first personal memory tool" in result.stdout
