from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import typer
from typer.testing import CliRunner

from openeternal.cli.commands.llm import llm_app
from openeternal.infrastructure.config import LLMConfig, invalidate_config
from openeternal.infrastructure.llm.gateway import LLMResponse

runner = CliRunner()


def test_llm_generate_help_shows_command_description() -> None:
    result = runner.invoke(llm_app, ["generate", "--help"])

    assert result.exit_code == 0
    assert "prompt" in result.stdout.lower()


def test_llm_app_shows_generate_subcommand() -> None:
    result = runner.invoke(llm_app, ["--help"])

    assert result.exit_code == 0
    assert "generate" in result.stdout


def test_llm_generate_empty_prompt_still_works(capsys: Any) -> None:
    """generate with empty prompt should not crash."""
    from openeternal.cli.commands.llm import generate

    fake_response = LLMResponse(content="I need more context", raw={})

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=_FAKE_CONFIG),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=fake_response,
        ) as mock_gen,
    ):
        generate("")

    mock_gen.assert_called_once_with(
        "",
        temperature=0.7,
        extra_body=None,
    )


def test_llm_config_openrouter_with_reasoning(tmp_path: Path) -> None:
    """load_llm_config openrouter should include reasoning in extra_body."""
    from openeternal.infrastructure.config import load_config, load_llm_config

    invalidate_config()

    toml_path = tmp_path / "config.toml"
    toml_path.write_text(
        '[llm]\ndefault_provider = "openrouter"\n\n'
        "[llm.providers.openrouter]\n"
        'base_url = "https://openrouter.ai/api"\n'
        'model = "stepfun/step-3.5-flash:free"\n'
        'api_key = "sk-test"\n'
        'extra_body = {reasoning = {enabled = true}}\n',
        encoding="utf-8",
    )

    with patch(
        "openeternal.infrastructure.config.load_config",
        lambda path=None: load_config(toml_path),
    ):
        config = load_llm_config()

    assert config.provider == "openrouter"
    assert config.extra_body == {"reasoning": {"enabled": True}}
    assert config.api_key == "sk-test"


def test_llm_config_openrouter_temperature_override(tmp_path: Path) -> None:
    """load_llm_config openrouter should parse temperature from config."""
    from openeternal.infrastructure.config import load_config, load_llm_config

    invalidate_config()

    toml_path = tmp_path / "config.toml"
    toml_path.write_text(
        '[llm]\ndefault_provider = "openrouter"\n\n'
        "[llm.providers.openrouter]\n"
        'base_url = "https://openrouter.ai/api"\n'
        'model = "stepfun/step-3.5-flash:free"\n'
        'api_key = "sk-test"\n'
        "temperature = 0.3\n",
        encoding="utf-8",
    )

    with patch(
        "openeternal.infrastructure.config.load_config",
        lambda path=None: load_config(toml_path),
    ):
        config = load_llm_config()

    assert config.temperature == 0.3


_FAKE_CONFIG = LLMConfig(
    provider="ollama",
    base_url="http://localhost:11434",
    model="test-model",
    api_key=None,
    temperature=0.7,
    extra_body=None,
)


def test_llm_generate_calls_gateway_with_prompt(capsys: Any) -> None:
    """generate should load config, create gateway, and echo the response."""
    from openeternal.cli.commands.llm import generate

    fake_response = LLMResponse(content="Hello from LLM", raw={"model": "test-model"})

    with (
        patch(
            "openeternal.cli.commands.llm.load_llm_config", return_value=_FAKE_CONFIG
        ) as mock_cfg,
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=fake_response,
        ) as mock_gen,
    ):
        generate("Say hello")

    mock_cfg.assert_called_once()
    mock_gen.assert_called_once_with(
        "Say hello",
        temperature=0.7,
        extra_body=None,
    )
    captured = capsys.readouterr()
    assert "Hello from LLM" in captured.out


def test_llm_generate_with_openrouter_config(capsys: Any) -> None:
    """generate should pass temperature and extra_body from openrouter config."""
    from openeternal.cli.commands.llm import generate

    or_config = LLMConfig(
        provider="openrouter",
        base_url="https://openrouter.ai/api",
        model="stepfun/step-3.5-flash:free",
        api_key="sk-test",
        temperature=0.3,
        extra_body={"reasoning": {"enabled": True}},
    )
    fake_response = LLMResponse(content="OR response", raw={})

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=or_config),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=fake_response,
        ) as mock_gen,
    ):
        generate("test prompt")

    mock_gen.assert_called_once_with(
        "test prompt",
        temperature=0.3,
        extra_body={"reasoning": {"enabled": True}},
    )
    captured = capsys.readouterr()
    assert "OR response" in captured.out


def test_llm_generate_propagates_gateway_error() -> None:
    """generate should convert gateway errors to typer.Exit."""
    from openeternal.cli.commands.llm import generate

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=_FAKE_CONFIG),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            side_effect=RuntimeError("LLM unavailable"),
        ),
        pytest.raises(typer.Exit),
    ):
        generate("will fail")


def test_llm_generate_with_deepseek_config(capsys: Any) -> None:
    """generate should work with deepseek provider config."""
    from openeternal.cli.commands.llm import generate

    deepseek_config = LLMConfig(
        provider="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        api_key="sk-test-deepseek",
        temperature=0.5,
    )
    fake_response = LLMResponse(content="DeepSeek response", raw={})

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=deepseek_config),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=fake_response,
        ) as mock_gen,
    ):
        generate("test deepseek")

    mock_gen.assert_called_once_with(
        "test deepseek",
        temperature=0.5,
        extra_body=None,
    )
    captured = capsys.readouterr()
    assert "DeepSeek response" in captured.out


def test_llm_generate_with_temperature_override(capsys: Any) -> None:
    """generate should pass temperature from config."""
    from openeternal.cli.commands.llm import generate

    config_with_temp = LLMConfig(
        provider="ollama",
        base_url="http://localhost:11434",
        model="llama3",
        api_key=None,
        temperature=0.9,
    )
    fake_response = LLMResponse(content="temp response", raw={})

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=config_with_temp),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=fake_response,
        ) as mock_gen,
    ):
        generate("test temp")

    mock_gen.assert_called_once_with(
        "test temp",
        temperature=0.9,
        extra_body=None,
    )


def test_llm_generate_empty_response(capsys: Any) -> None:
    """generate should handle empty LLM response gracefully."""
    from openeternal.cli.commands.llm import generate

    empty_response = LLMResponse(content="", raw={})

    with (
        patch("openeternal.cli.commands.llm.load_llm_config", return_value=_FAKE_CONFIG),
        patch(
            "openeternal.cli.commands.llm.LLMGateway.generate",
            new_callable=AsyncMock,
            return_value=empty_response,
        ),
    ):
        generate("empty test")

    captured = capsys.readouterr()
    # Should not crash, just echo empty
    assert captured.out.strip() == "" or captured.out == "\n"


def test_llm_config_missing_config_raises() -> None:
    """load_llm_config should raise ValueError when no config.toml exists."""
    from openeternal.infrastructure.config import load_llm_config

    invalidate_config()

    with (
        patch("openeternal.infrastructure.config.load_config", return_value=None),
        pytest.raises(ValueError, match="No config.toml"),
    ):
        load_llm_config()
