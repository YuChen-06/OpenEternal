import { useMemo } from "react";
import type { ChatMessage } from "@/lib/types";

interface ToolResultEntry {
  name: string;
  arguments: Record<string, unknown>;
  result: string;
}

interface ProcessedMessage {
  message: ChatMessage;
  conversationId: string | undefined;
  toolCallResults: ToolResultEntry[] | undefined;
}

/**
 * Processes raw chat messages by filtering out tool-role messages
 * and attaching tool call results to their parent assistant messages.
 */
export function useChatMessages(messages: ChatMessage[], conversationId?: string): ProcessedMessage[] {
  return useMemo(() => {
    const toolResultMap = new Map<string, string>();
    for (const msg of messages) {
      if (msg.role === "tool" && msg.tool_call_id) {
        toolResultMap.set(msg.tool_call_id, msg.content);
      }
    }

    return messages
      .filter((m) => m.role !== "tool")
      .map((msg) => {
        const rawToolResults = msg.tool_calls
          ?.map((tc) => {
            const result = toolResultMap.get(tc.id);
            if (!result) return null;
            let parsedArgs: Record<string, unknown> = {};
            try {
              parsedArgs = JSON.parse(tc.function.arguments);
            } catch {
              parsedArgs = { _raw: tc.function.arguments };
            }
            return { name: tc.function.name, arguments: parsedArgs, result } satisfies ToolResultEntry;
          });
        const toolCallResults = rawToolResults?.filter((r): r is ToolResultEntry => r !== null);

        return { message: msg, conversationId, toolCallResults };
      });
  }, [messages, conversationId]);
}
