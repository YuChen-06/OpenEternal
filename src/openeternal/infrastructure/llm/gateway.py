"""LLM gateway types and factory.

Re-exports data classes used across the codebase and provides a factory
function that creates the appropriate LiteLLM-backed gateway.

The hand-rolled per-provider HTTP implementation has been removed.
All providers (OpenAI, Anthropic, Ollama, DeepSeek, OpenRouter, etc.)
are now handled by LiteLLM via litellm_gateway.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class LLMProvider(str, Enum):
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    OPENROUTER = "openrouter"
    DEEPSEEK = "deepseek"
    ANTHROPIC = "anthropic"
    MIMO = "mimo"


@dataclass(frozen=True)
class LLMResponse:
    content: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ChatResponse:
    content: str
    tool_calls: tuple[ToolCall, ...]
    raw: dict[str, Any]


@dataclass(frozen=True)
class ToolCallDelta:
    index: int
    id: str | None
    name: str | None
    arguments_delta: str


@dataclass(frozen=True)
class ChatChunk:
    delta_text: str
    tool_call_delta: ToolCallDelta | None
    finish_reason: str | None
    raw: dict[str, Any]


# LLMGateway is a type alias — the concrete class is LiteLLMGateway.
from openeternal.infrastructure.llm.litellm_gateway import LiteLLMGateway  # noqa: E402

LLMGateway = LiteLLMGateway


def create_gateway(
    provider: str | LLMProvider,
    *,
    base_url: str,
    api_key: str | None = None,
    model: str,
    timeout_s: float | None = None,
    max_retries: int | None = None,
) -> Any:
    """Factory that creates a LiteLLM-backed gateway for *provider*.

    Returns a :class:`LiteLLMGateway` instance. The provider is mapped to
    LiteLLM's ``provider/model`` format automatically.
    """
    if isinstance(provider, str):
        provider = LLMProvider(provider)

    from openeternal.infrastructure.llm.litellm_gateway import LiteLLMGateway

    return LiteLLMGateway(
        provider,
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_s=timeout_s,
        max_retries=max_retries,
    )
