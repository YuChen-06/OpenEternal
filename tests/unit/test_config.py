"""Tests for openeternal.infrastructure.config"""

from __future__ import annotations

from pathlib import Path

import pytest

from openeternal.infrastructure.config import (
    AppConfig,
    DreamConfig,
    LLMConfig,
    ProviderConfig,
    invalidate_config,
    load_config,
    load_llm_config,
    mask_api_key,
    save_config,
)


class TestLLMConfigDataclass:
    """Tests for the LLMConfig dataclass itself."""

    def test_create_minimal_fields(self) -> None:
        cfg = LLMConfig(
            provider="ollama", base_url="http://localhost:11434", model="llama3", api_key=None
        )
        assert cfg.provider == "ollama"
        assert cfg.base_url == "http://localhost:11434"
        assert cfg.model == "llama3"
        assert cfg.api_key is None

    def test_optional_fields_default(self) -> None:
        cfg = LLMConfig(provider="ollama", base_url="http://x", model="m", api_key=None)
        assert cfg.temperature is None
        assert cfg.extra_body is None

    def test_frozen_enforcement(self) -> None:
        cfg = LLMConfig(provider="ollama", base_url="http://x", model="m", api_key=None)
        with pytest.raises(AttributeError):
            cfg.provider = "changed"  # type: ignore[misc]

    def test_create_with_all_fields(self) -> None:
        cfg = LLMConfig(
            provider="openrouter",
            base_url="https://openrouter.ai/api",
            model="stepfun/step-3.5-flash:free",
            api_key="sk-test",
            temperature=0.7,
            extra_body={"reasoning": {"enabled": True}},
        )
        assert cfg.temperature == 0.7
        assert cfg.extra_body == {"reasoning": {"enabled": True}}


# ---------------------------------------------------------------------------
# config.toml tests
# ---------------------------------------------------------------------------


class TestLoadConfig:
    """Tests for load_config() reading config.toml."""

    def test_returns_none_when_file_missing(self, tmp_path: Path) -> None:
        result = load_config(tmp_path / "missing.toml")
        assert result is None

    def test_reads_full_config(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "config.toml"
        toml_path.write_text(
            '[llm]\ndefault_provider = "deepseek"\n\n'
            '[llm.providers.deepseek]\n'
            'base_url = "https://api.deepseek.com"\n'
            'model = "deepseek-chat"\n'
            'api_key = "sk-test"\n'
            "temperature = 0.5\n\n"
            "[dream]\n"
            'trigger_mode = "idle"\n'
            "idle_minutes = 15\n"
            'cron = "0 4 * * *"\n'
            "halflife_days = 90\n"
            "outdated_threshold = 0.25\n",
            encoding="utf-8",
        )

        config = load_config(toml_path)
        assert config is not None
        assert config.default_provider == "deepseek"
        assert "deepseek" in config.llm_providers
        ds = config.llm_providers["deepseek"]
        assert ds.base_url == "https://api.deepseek.com"
        assert ds.model == "deepseek-chat"
        assert ds.api_key == "sk-test"
        assert ds.temperature == 0.5
        assert config.dream.trigger_mode == "idle"
        assert config.dream.idle_minutes == 15
        assert config.dream.halflife_days == 90
        assert config.dream.outdated_threshold == 0.25

    def test_reads_minimal_config(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "config.toml"
        toml_path.write_text(
            '[llm]\ndefault_provider = "ollama"\n\n'
            "[llm.providers.ollama]\n"
            'base_url = "http://localhost:11434"\n'
            'model = "llama3"\n',
            encoding="utf-8",
        )

        config = load_config(toml_path)
        assert config is not None
        assert config.default_provider == "ollama"
        assert config.llm_providers["ollama"].api_key is None
        assert config.dream.trigger_mode == "manual"
        assert config.dream.outdated_threshold == 0.3


class TestSaveConfig:
    """Tests for save_config() writing config.toml."""

    def test_roundtrip(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "config.toml"
        original = AppConfig(
            default_provider="deepseek",
            llm_providers={
                "deepseek": ProviderConfig(
                    base_url="https://api.deepseek.com",
                    model="deepseek-chat",
                    api_key="sk-secret",
                    temperature=0.7,
                ),
                "ollama": ProviderConfig(
                    base_url="http://localhost:11434",
                    model="llama3",
                ),
            },
            dream=DreamConfig(trigger_mode="idle", idle_minutes=20, outdated_threshold=0.25),
        )

        save_config(original, toml_path)
        assert toml_path.exists()

        loaded = load_config(toml_path)
        assert loaded is not None
        assert loaded.default_provider == "deepseek"
        assert loaded.llm_providers["deepseek"].api_key == "sk-secret"
        assert loaded.llm_providers["deepseek"].temperature == 0.7
        assert loaded.llm_providers["ollama"].api_key is None
        assert loaded.dream.trigger_mode == "idle"
        assert loaded.dream.idle_minutes == 20
        assert loaded.dream.outdated_threshold == 0.25

    def test_creates_parent_dirs(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "sub" / "dir" / "config.toml"
        config = AppConfig(default_provider="ollama")
        save_config(config, toml_path)
        assert toml_path.exists()

    def test_extra_body_roundtrip(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "config.toml"
        original = AppConfig(
            default_provider="openrouter",
            llm_providers={
                "openrouter": ProviderConfig(
                    base_url="https://openrouter.ai/api",
                    model="stepfun/step-3.5-flash:free",
                    api_key="or-key",
                    extra_body={"reasoning": {"enabled": True}},
                ),
            },
        )
        save_config(original, toml_path)
        loaded = load_config(toml_path)
        assert loaded is not None
        assert loaded.llm_providers["openrouter"].extra_body == {"reasoning": {"enabled": True}}


class TestLoadLLMConfigFromToml:
    """Tests for load_llm_config() reading from config.toml."""

    def test_reads_from_toml(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        invalidate_config()
        toml_path = tmp_path / "config.toml"
        toml_path.write_text(
            '[llm]\ndefault_provider = "deepseek"\n\n'
            "[llm.providers.deepseek]\n"
            'base_url = "https://api.deepseek.com"\n'
            'model = "deepseek-chat"\n'
            'api_key = "sk-test"\n'
            "temperature = 0.5\n",
            encoding="utf-8",
        )

        monkeypatch.setattr(
            "openeternal.infrastructure.config.get_config",
            lambda: load_config(toml_path),
        )

        cfg = load_llm_config()
        assert cfg.provider == "deepseek"
        assert cfg.api_key == "sk-test"
        assert cfg.temperature == 0.5

    def test_raises_when_no_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        invalidate_config()
        monkeypatch.setattr(
            "openeternal.infrastructure.config.get_config",
            lambda: None,
        )

        with pytest.raises(ValueError, match="No config.toml"):
            load_llm_config()


class TestMaskApiKey:
    """Tests for mask_api_key()."""

    def test_none_returns_none(self) -> None:
        assert mask_api_key(None) is None

    def test_empty_returns_none(self) -> None:
        assert mask_api_key("") is None

    def test_short_key_returns_stars(self) -> None:
        assert mask_api_key("abc") == "***"

    def test_normal_key_masked(self) -> None:
        result = mask_api_key("sk-abcdefghij")
        assert result.startswith("sk-")
        assert result.endswith("hij")
        assert "***" in result
