"""LiteLLM-based LLM gateway.

Replaces hand-rolled per-provider HTTP handling with a single unified
interface backed by ``litellm.acompletion()``.  The public API mirrors
:class:`LLMGateway` so callers can swap implementations transparently.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any

import litellm

from openeternal.infrastructure.llm.gateway import (
    ChatChunk,
    ChatResponse,
    LLMProvider,
    LLMResponse,
    ToolCall,
    ToolCallDelta,
)

# Disable litellm's own retry -- we handle retries at the caller level.
litellm.num_retries = 0


class LiteLLMGateway:
    """Unified LLM gateway backed by LiteLLM.

    Maps each :class:`LLMProvider` to the ``provider/model`` format that
    LiteLLM expects and delegates all HTTP / SSE plumbing to
    ``litellm.acompletion()``.
    """

    def __init__(
        self,
        provider: LLMProvider,
        *,
        base_url: str,
        api_key: str | None = None,
        model: str,
        timeout_s: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._provider = provider
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_s = (
            min(timeout_s, 300.0)
            if timeout_s is not None
            else min(float(os.getenv("OPENETERNAL_LLM_TIMEOUT", "60.0")), 300.0)
        )
        self._max_retries = (
            min(max_retries, 10)
            if max_retries is not None
            else min(int(os.getenv("OPENETERNAL_LLM_MAX_RETRIES", "3")), 10)
        )

    async def close(self) -> None:
        """No-op -- LiteLLM manages its own HTTP lifecycle."""

    # ------------------------------------------------------------------
    # Public interface (mirrors LLMGateway)
    # ------------------------------------------------------------------

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Simple text generation (single prompt)."""
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        response = await self.generate_chat(
            messages,
            temperature=temperature,
            extra_body=extra_body,
        )
        return LLMResponse(content=response.content, raw=response.raw)

    def _build_kwargs(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_body: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> dict[str, Any]:
        """Build shared litellm.acompletion() kwargs."""
        kwargs: dict[str, Any] = {
            "model": self._litellm_model_name(),
            "messages": messages,
            "api_key": self._api_key,
            "timeout": self._timeout_s,
        }
        if stream:
            kwargs["stream"] = True

        api_base = self._litellm_api_base()
        if api_base is not None:
            kwargs["api_base"] = api_base

        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        elif self._provider == LLMProvider.ANTHROPIC:
            kwargs["max_tokens"] = 4096
        if tools:
            kwargs["tools"] = tools
        if extra_body:
            kwargs["extra_body"] = extra_body
        return kwargs

    async def generate_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> ChatResponse:
        """Multi-turn chat with optional tool calling."""
        kwargs = self._build_kwargs(
            messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            extra_body=extra_body,
        )

        response = await litellm.acompletion(**kwargs)

        choice = response.choices[0]
        message = choice.message

        content = message.content or ""
        tool_calls: list[ToolCall] = []
        if message.tool_calls:
            for tc in message.tool_calls:
                tool_calls.append(
                    ToolCall(
                        id=tc.id or "",
                        name=tc.function.name or "",
                        arguments=tc.function.arguments or "{}",
                    )
                )

        raw = response.model_dump() if hasattr(response, "model_dump") else {}

        return ChatResponse(
            content=content,
            tool_calls=tuple(tool_calls),
            raw=raw,
        )

    async def generate_chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[ChatChunk, None]:
        """SSE streaming chat with optional tool calling."""
        kwargs = self._build_kwargs(
            messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )

        stream = await litellm.acompletion(**kwargs)

        async for chunk in stream:
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            finish_reason = choice.finish_reason

            # Tool call deltas
            if delta and delta.tool_calls:
                for tc in delta.tool_calls:
                    yield ChatChunk(
                        delta_text="",
                        tool_call_delta=ToolCallDelta(
                            index=tc.index or 0,
                            id=tc.id,
                            name=tc.function.name if tc.function else None,
                            arguments_delta=(tc.function.arguments if tc.function else ""),
                        ),
                        finish_reason=None,
                        raw=chunk.model_dump() if hasattr(chunk, "model_dump") else {},
                    )
            else:
                text = delta.content if delta and delta.content else ""
                yield ChatChunk(
                    delta_text=text,
                    tool_call_delta=None,
                    finish_reason=None,
                    raw=chunk.model_dump() if hasattr(chunk, "model_dump") else {},
                )

            if finish_reason is not None:
                yield ChatChunk(
                    delta_text="",
                    tool_call_delta=None,
                    finish_reason=finish_reason,
                    raw=chunk.model_dump() if hasattr(chunk, "model_dump") else {},
                )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _litellm_model_name(self) -> str:
        """Return the ``provider/model`` string LiteLLM expects."""
        prefix = _PROVIDER_TO_PREFIX.get(self._provider, "")
        if prefix:
            return f"{prefix}/{self._model}"
        return self._model

    def _litellm_api_base(self) -> str | None:
        """Return a custom ``api_base`` when the provider needs one.

        For OLLAMA the base URL is always required.  For other providers
        we only set it when the user has configured a non-default URL in
        their ``config.toml``, letting LiteLLM use its built-in defaults
        otherwise.
        """
        if self._provider == LLMProvider.OLLAMA:
            return f"{self._base_url}/v1"

        defaults = {
            LLMProvider.OPENROUTER: "https://openrouter.ai/api/v1",
            LLMProvider.DEEPSEEK: "https://api.deepseek.com/v1",
        }
        default_url = defaults.get(self._provider)
        if default_url and self._base_url.rstrip("/") == default_url:
            return None  # let LiteLLM use its own default

        return f"{self._base_url}/v1"


_PROVIDER_TO_PREFIX: dict[LLMProvider, str] = {
    LLMProvider.OLLAMA: "ollama",
    LLMProvider.OPENAI_COMPATIBLE: "openai",
    LLMProvider.OPENROUTER: "openrouter",
    LLMProvider.DEEPSEEK: "deepseek",
    LLMProvider.ANTHROPIC: "anthropic",
    LLMProvider.MIMO: "openai",
}
