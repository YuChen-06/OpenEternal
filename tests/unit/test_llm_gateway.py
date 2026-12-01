"""Tests for the LLM gateway types and factory."""

from __future__ import annotations

import pytest

from openeternal.infrastructure.llm.gateway import (
    ChatChunk,
    ChatResponse,
    LLMProvider,
    LLMResponse,
    ToolCall,
    ToolCallDelta,
    create_gateway,
)


class TestLLMProvider:
    def test_provider_values(self) -> None:
        assert LLMProvider.OLLAMA == "ollama"
        assert LLMProvider.OPENAI_COMPATIBLE == "openai_compatible"
        assert LLMProvider.OPENROUTER == "openrouter"
        assert LLMProvider.DEEPSEEK == "deepseek"
        assert LLMProvider.ANTHROPIC == "anthropic"

    def test_provider_from_string(self) -> None:
        assert LLMProvider("ollama") == LLMProvider.OLLAMA
        assert LLMProvider("anthropic") == LLMProvider.ANTHROPIC


class TestDataClasses:
    def test_llm_response_frozen(self) -> None:
        r = LLMResponse(content="hello", raw={"model": "test"})
        assert r.content == "hello"
        with pytest.raises(AttributeError):
            r.content = "changed"  # type: ignore[misc]

    def test_chat_response_with_tool_calls(self) -> None:
        tc = ToolCall(id="tc1", name="get_weather", arguments='{"loc":"SF"}')
        r = ChatResponse(content="", tool_calls=(tc,), raw={})
        assert len(r.tool_calls) == 1
        assert r.tool_calls[0].name == "get_weather"

    def test_chat_chunk_frozen(self) -> None:
        c = ChatChunk(delta_text="hi", tool_call_delta=None, finish_reason=None, raw={})
        assert c.delta_text == "hi"
        with pytest.raises(AttributeError):
            c.delta_text = "changed"  # type: ignore[misc]


class TestCreateGateway:
    def test_creates_litellm_gateway(self) -> None:
        gw = create_gateway(
            "ollama",
            base_url="http://localhost:11434",
            model="llama3",
        )
        # LiteLLMGateway should have the standard interface
        assert hasattr(gw, "generate")
        assert hasattr(gw, "generate_chat")
        assert hasattr(gw, "generate_chat_stream")
        assert hasattr(gw, "close")

    def test_accepts_enum_provider(self) -> None:
        gw = create_gateway(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="http://localhost:8080",
            api_key="test-key",
            model="gpt-4",
        )
        assert hasattr(gw, "generate")
