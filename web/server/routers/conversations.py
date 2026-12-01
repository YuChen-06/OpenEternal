"""Conversations API routes — CRUD + chat message sending."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from starlette.responses import StreamingResponse

from openeternal.core.chat.chat_service import ChatSettingsOverride
from openeternal.infrastructure.config import get_config
from openeternal.infrastructure.db.conversation_store import ConversationStore
from web.server.deps import ChatSvc, ReadOnlyCtx, ServiceCtx, ok, require_entity
from web.server.routers.db import require_admin
from web.server.rate_limit import limiter
from web.server.schemas import (
    CreateConversationRequest,
    SendMessageRequest,
    UpdateConversationRequest,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

# Load configurable rate limits and pagination
_config = get_config()
_chat_limit = _config.rate_limits.chat if _config and _config.rate_limits else "10/minute"
_pagination = _config.pagination if _config else None


def _field(obj: dict[str, Any] | object, key: str) -> Any:
    """Read a field from either a dict or an ORM object."""
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


_CONV_FIELDS = ("id", "title", "person_key", "memory_mode", "is_pinned", "created_at", "updated_at")


def _conv_dict(conv: Any, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    d = {f: _field(conv, f) for f in _CONV_FIELDS}
    if stats is not None:
        d["message_count"] = stats.get("message_count", 0)
        d["last_message_preview"] = stats.get("last_message_preview", "")
    elif isinstance(conv, dict):
        d["message_count"] = conv.get("message_count", 0)
        d["last_message_preview"] = conv.get("last_message_preview", "")
    return d


def _build_settings_override(req: SendMessageRequest) -> ChatSettingsOverride | None:
    """Build settings override from request if provided."""
    if req.settings is None:
        return None
    return ChatSettingsOverride(
        model=req.settings.model,
        system_prompt=req.settings.system_prompt,
        temperature=req.settings.temperature,
        max_tokens=req.settings.max_tokens,
    )


def _msg_dict(msg: Any) -> dict[str, Any]:
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "role": msg.role,
        "content": msg.content,
        "tool_calls": msg.tool_calls_list() if msg.tool_calls else None,
        "tool_call_id": msg.tool_call_id,
        "files": msg.files_list() if msg.files_json else None,
        "metadata": msg.metadata_dict(),
        "created_at": msg.created_at,
    }


@router.get("")
def list_conversations(
    ctx: ReadOnlyCtx,
    person_key: str | None = Query(default=None),
    limit: int = Query(
        default=50, ge=1,
        le=_pagination.conversations_max if _pagination else 200,
    ),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    convs = store.list_conversations_with_stats(person_key=person_key, limit=limit, offset=offset)
    return ok(conversations=[_conv_dict(c) for c in convs])


@router.post("", dependencies=[Depends(require_admin)])
def create_conversation(ctx: ServiceCtx, req: CreateConversationRequest) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    conv = store.create_conversation(
        title=req.title,
        person_key=req.person_key,
        memory_mode=req.memory_mode,
    )
    return ok(conversation=_conv_dict(conv))


@router.get("/{conversation_id}")
def get_conversation(
    ctx: ReadOnlyCtx,
    conversation_id: str,
    limit: int = Query(
        default=50, ge=1,
        le=_pagination.messages_max if _pagination else 500,
        description="Max recent messages to return (use /messages endpoint for full pagination)",
    ),
) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    conv = require_entity(store.get_conversation(conversation_id), "Conversation")
    messages = store.get_recent_messages(conversation_id, limit=limit)
    return ok(
        conversation=_conv_dict(conv),
        messages=[_msg_dict(m) for m in messages],
    )


@router.delete("/{conversation_id}", dependencies=[Depends(require_admin)])
def delete_conversation(ctx: ServiceCtx, conversation_id: str) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    if not store.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ok()


@router.patch("/{conversation_id}", dependencies=[Depends(require_admin)])
def update_conversation(
    ctx: ServiceCtx,
    conversation_id: str,
    req: UpdateConversationRequest,
) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    conv = store.update_conversation(
        conversation_id,
        title=req.title,
        memory_mode=req.memory_mode,
        is_pinned=req.is_pinned,
    )
    require_entity(conv, "Conversation")
    return ok(conversation=_conv_dict(conv))


@router.post("/{conversation_id}/messages")
@limiter.limit(lambda: _chat_limit)
async def send_message(
    request: Request,
    service: ChatSvc,
    conversation_id: str,
    req: SendMessageRequest,
) -> dict[str, Any]:
    settings_override = _build_settings_override(req)
    try:
        result = await service.send_message(
            conversation_id, req.content, settings=settings_override, files=req.files
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except Exception as exc:
        logger.exception("send_message failed for conversation {}", conversation_id)
        raise HTTPException(status_code=502, detail="LLM service error") from exc
    return ok(
        message_id=result.message_id,
        content=result.content,
        tool_calls_made=result.tool_calls_made,
    )


@router.post("/{conversation_id}/stream")
@limiter.limit(lambda: _chat_limit)
async def stream_message(
    request: Request,
    service: ChatSvc,
    conversation_id: str,
    req: SendMessageRequest,
) -> StreamingResponse:
    """SSE streaming chat endpoint.

    Returns text/event-stream with data: {json}\n\n events.
    Event types: text_delta, tool_call_start, tool_result,
    message_complete, error.
    """

    settings_override = _build_settings_override(req)

    async def event_generator() -> AsyncGenerator[str, None]:
        event_queue: asyncio.Queue = asyncio.Queue()

        async def drain_stream() -> None:
            try:
                async for event in service.send_message_stream(
                    conversation_id, req.content, settings=settings_override, files=req.files
                ):
                    await event_queue.put(event)
            except ValueError as exc:
                await event_queue.put(("error", str(exc)))
            except Exception:
                logger.exception("stream failed for conversation {}", conversation_id)
                await event_queue.put(("error", "LLM service error"))
            finally:
                await event_queue.put(None)  # sentinel: stream done

        task = asyncio.create_task(drain_stream())
        try:
            while True:
                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if event is None:
                    break
                if isinstance(event, tuple) and event[0] == "error":
                    yield f'data: {json.dumps({"type": "error", "content": event[1]})}\n\n'
                    break
                payload = json.dumps(
                    {
                        "type": event.type,
                        "content": event.content,
                        "tool_name": event.tool_name,
                        "tool_call_id": event.tool_call_id,
                        "tool_result": event.tool_result,
                        "message_id": event.message_id,
                    },
                    ensure_ascii=False,
                )
                yield f"data: {payload}\n\n"
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{conversation_id}/messages")
def get_messages(
    ctx: ReadOnlyCtx,
    conversation_id: str,
    limit: int = Query(
        default=100, ge=1,
        le=_pagination.messages_max if _pagination else 500,
    ),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    store = ConversationStore(ctx.session)
    # Verify conversation exists
    require_entity(store.get_conversation(conversation_id), "Conversation")
    messages = store.get_messages(conversation_id, limit=limit, offset=offset)
    return ok(messages=[_msg_dict(m) for m in messages])
