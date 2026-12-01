from typer.testing import CliRunner

from openeternal.cli.app import app

runner = CliRunner()


def test_web_serve_command_is_public() -> None:
    result = runner.invoke(app, ["serve", "--help"])
    assert result.exit_code == 0
    assert "--host" in result.output
    assert "--port" in result.output


def test_mcp_stdio_serve_command_is_public() -> None:
    result = runner.invoke(app, ["mcp", "serve", "--help"])
    assert result.exit_code == 0
    assert "STDIO" in result.output
