import { useState, useRef, useCallback, useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { sendMessageStream, api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { StreamEvent } from "@/lib/types";

// ---------------------------------------------------------------------------
// useChatStream — owns the SSE streaming lifecycle for a conversation
// ---------------------------------------------------------------------------

export interface StreamingToolCall {
  id: string;
  name: string;
  status: "executing" | "complete";
  result?: string;
}

interface UseChatStreamOptions {
  conversationId: string | undefined;
  conversation: { title: string } | undefined;
  messageCount: number;
  toApiPayload: () => Record<string, unknown>;
}

export interface StreamError {
  message: string;
  code: "rate_limit" | "timeout" | "network" | "auth" | "unknown";
  retryable: boolean;
  retryAfter?: number;
}

interface UseChatStreamReturn {
  streamingContent: string;
  isStreaming: boolean;
  streamPhase: "idle" | "connecting" | "generating" | "complete";
  streamError: StreamError | null;
  streamingToolCalls: StreamingToolCall[];
  sendMessage: (content: string, fileUrls?: string[]) => Promise<void>;
  abortStream: () => void;
  clearError: () => void;
  retryLastMessage: () => void;
}

export function useChatStream({
  conversationId,
  conversation,
  messageCount,
  toApiPayload,
}: UseChatStreamOptions): UseChatStreamReturn {
  const t = useT();
  const queryClient = useQueryClient();

  const [streamingContent, setStreamingContent] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamPhase, setStreamPhase] = useState<"idle" | "connecting" | "generating" | "complete">("idle");
  const [streamError, setStreamError] = useState<StreamError | null>(null);
  const [streamingToolCalls, setStreamingToolCalls] = useState<StreamingToolCall[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const completeTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const heartbeatTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryCountRef = useRef(0);
  const isFirstMessageRef = useRef(false);
  const messageCountRef = useRef(0);
  const lastMessageRef = useRef<{ content: string; fileUrls?: string[] } | null>(null);
  const autoRetryRef = useRef<((content: string, fileUrls?: string[]) => void) | null>(null);
  useEffect(() => { messageCountRef.current = messageCount; }, [messageCount]);

  const HEARTBEAT_TIMEOUT_MS = 30_000;
  const MAX_AUTO_RETRIES = 3;

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      if (completeTimeoutRef.current) clearTimeout(completeTimeoutRef.current);
      if (heartbeatTimerRef.current) clearTimeout(heartbeatTimerRef.current);
    };
  }, []);

  const abortStream = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const clearError = useCallback(() => {
    setStreamError(null);
  }, []);

  // Parse error into structured StreamError
  const tRef = useRef(t);
  tRef.current = t;

  const parseError = useCallback((err: unknown): StreamError => {
    const msg = err instanceof Error ? err.message : String(err);
    const lower = msg.toLowerCase();

    if (lower.includes("429") || lower.includes("rate limit") || lower.includes("too many requests")) {
      const retryMatch = msg.match(/retry(?:\s+after)?\s+(\d+)/i);
      return {
        message: tRef.current("chat.error.rate_limit"),
        code: "rate_limit",
        retryable: true,
        retryAfter: retryMatch ? parseInt(retryMatch[1]) : 30,
      };
    }
    if (lower.includes("timeout") || lower.includes("timed out")) {
      return { message: tRef.current("chat.error.timeout"), code: "timeout", retryable: true };
    }
    if (lower.includes("network") || lower.includes("fetch") || lower.includes("econnrefused")) {
      return { message: tRef.current("chat.error.network"), code: "network", retryable: true };
    }
    if (lower.includes("401") || lower.includes("403") || lower.includes("unauthorized")) {
      return { message: tRef.current("chat.error.auth"), code: "auth", retryable: false };
    }
    return { message: msg || tRef.current("chat.error.unknown"), code: "unknown", retryable: true };
  }, []);

  // Heartbeat timer helpers
  const resetHeartbeatTimer = useCallback(() => {
    if (heartbeatTimerRef.current) clearTimeout(heartbeatTimerRef.current);
    heartbeatTimerRef.current = setTimeout(() => {
      abortRef.current?.abort();
    }, HEARTBEAT_TIMEOUT_MS);
  }, []);

  const clearHeartbeatTimer = useCallback(() => {
    if (heartbeatTimerRef.current) {
      clearTimeout(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
  }, []);

  // Internal: initiate a single SSE stream attempt
  const startStream = useCallback(
    (content: string, fileUrls?: string[]) => {
      if (!conversationId) return;

      const controller = new AbortController();
      abortRef.current = controller;

      setStreamPhase("connecting");
      resetHeartbeatTimer();

      sendMessageStream(
        conversationId,
        content,
        (event: StreamEvent) => {
          resetHeartbeatTimer();

          if (event.type === "text_delta" && event.content) {
            setStreamPhase("generating");
            setStreamingContent((prev) => prev + event.content);
          } else if (event.type === "tool_call_start") {
            setStreamingToolCalls((prev) => [
              ...prev,
              {
                id: event.tool_call_id || `tc-${Date.now()}`,
                name: event.tool_name || "unknown",
                status: "executing" as const,
              },
            ]);
          } else if (event.type === "tool_result") {
            setStreamingToolCalls((prev) =>
              prev.map((tc) =>
                tc.status === "executing"
                  ? { ...tc, status: "complete" as const, result: event.tool_result }
                  : tc,
              ),
            );
          } else if (event.type === "message_complete") {
            clearHeartbeatTimer();
            setStreamPhase("complete");

            // Auto-title: if this was the first message and title is still default
            if (isFirstMessageRef.current && conversation?.title === t("chat.new_dialog.title")) {
              const autoTitle = content.slice(0, 50).trim() || t("chat.new_dialog.title");
              api
                .updateConversation(conversationId, { title: autoTitle })
                .then(() => {
                  queryClient.invalidateQueries({ queryKey: ["conversations"] });
                })
                .catch(() => {
                  /* ignore */
                });
            }
            isFirstMessageRef.current = false;

            completeTimeoutRef.current = setTimeout(() => {
              setStreamingContent("");
              setStreamingToolCalls([]);
              setIsStreaming(false);
              setStreamPhase("idle");
              completeTimeoutRef.current = null;
            }, 600);
            queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
            queryClient.invalidateQueries({ queryKey: ["conversations"] });
          } else if (event.type === "error") {
            clearHeartbeatTimer();
            setStreamError(parseError(event.content ?? t("chat.error.unknown")));
            setIsStreaming(false);
            setStreamPhase("idle");
          }
        },
        controller.signal,
        fileUrls?.length ? fileUrls : undefined,
        toApiPayload(),
      ).catch((err: Error) => {
        clearHeartbeatTimer();

        // AbortError means we intentionally cancelled (e.g. heartbeat timeout for retry)
        if (err.name === "AbortError") return;

        // Auto-retry on retryable errors
        if (retryCountRef.current < MAX_AUTO_RETRIES) {
          autoRetryRef.current?.(content, fileUrls);
          return;
        }

        setStreamError(parseError(err));
        setIsStreaming(false);
        setStreamPhase("idle");
      });
    },
    [conversationId, queryClient, t, conversation, toApiPayload, resetHeartbeatTimer, clearHeartbeatTimer],
  );

  // Public sendMessage — resets retry counter and clears previous state
  const sendMessage = useCallback(
    async (content: string, fileUrls?: string[]) => {
      if (!conversationId) return;

      // Clear any pending complete timeout from previous message
      if (completeTimeoutRef.current) {
        clearTimeout(completeTimeoutRef.current);
        completeTimeoutRef.current = null;
      }

      // Reset retry state for a new user message
      retryCountRef.current = 0;
      clearHeartbeatTimer();

      // Detect first message for auto-title
      isFirstMessageRef.current = messageCountRef.current === 0;

      // Store for retry
      lastMessageRef.current = { content, fileUrls };

      // Reset UI state
      setIsStreaming(true);
      setStreamingContent("");
      setStreamPhase("connecting");
      setStreamError(null);
      setStreamingToolCalls([]);

      startStream(content, fileUrls);
    },
    [conversationId, startStream, clearHeartbeatTimer],
  );

  // Auto-retry with exponential backoff — preserves streamingContent
  autoRetryRef.current = (content: string, fileUrls?: string[]) => {
    retryCountRef.current += 1;
    const delay = Math.pow(2, retryCountRef.current - 1) * 1000; // 1s, 2s, 4s

    setStreamPhase("connecting");

    setTimeout(() => {
      // Abort any lingering connection from the previous attempt
      abortRef.current?.abort();
      startStream(content, fileUrls);
    }, delay);
  };

  // Retry last message (must be after sendMessage definition)
  const retryLastMessage = useCallback(() => {
    if (lastMessageRef.current) {
      const { content, fileUrls } = lastMessageRef.current;
      sendMessage(content, fileUrls);
    }
  }, [sendMessage]);

  return {
    streamingContent,
    isStreaming,
    streamPhase,
    streamError,
    streamingToolCalls,
    sendMessage,
    abortStream,
    clearError,
    retryLastMessage,
  };
}
